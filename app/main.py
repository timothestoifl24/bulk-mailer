"""Application entry point: wiring, startup tasks and the dashboard."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .config import insecure_cookie_warning, secret_key_is_weak, session_cookie_is_secure, settings
from .db import IS_SQLITE, Base, engine, get_db, session_scope, startup_lock
from .migrations import add_missing_columns, add_missing_indexes
from .models import (
    Campaign,
    CampaignRecipient,
    LdapProfile,
    EmailTemplate,
    Recipient,
    RecipientList,
    User,
)
from .routers import (
    auth,
    setup,
    auth_providers,
    campaigns,
    import_wizard,
    ldap,
    mail_templates,
    public,
    recipients,
    settings_router,
    system,
    users,
)
from .security import origin_is_trusted, require_admin, require_user
from .services import ldap_auth, ldap_sync, settings_store
from .services import setup as first_run
from .services.sender import counts_by_status, start_worker, stop_worker
from .web import redirect, render

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger("mailer")

STATIC_DIR = Path(__file__).resolve().parent / "static"


class InsecureSecretKey(RuntimeError):
    pass


def check_secret_key() -> None:
    """Refuse to start with a SECRET_KEY an attacker could know.

    The key signs the session cookie, which is only signed, not encrypted: with
    a published placeholder anyone can mint `{"user_id": 1}` and sign in as the
    initial administrator, and decrypt every stored SMTP/LDAP/OIDC secret.
    DEBUG or ALLOW_INSECURE_SECRET_KEY lets a throwaway local setup start anyway.
    """
    if not secret_key_is_weak():
        return
    if settings.debug or settings.allow_insecure_secret_key:
        logger.warning(
            "SECRET_KEY is a placeholder or too short. Session cookies can be forged and "
            "stored SMTP/LDAP passwords are not meaningfully protected. Starting anyway "
            "because DEBUG or ALLOW_INSECURE_SECRET_KEY is set."
        )
        return
    raise InsecureSecretKey(
        "SECRET_KEY is empty, a published placeholder, or shorter than 32 characters, so "
        "anyone could forge a session cookie. Generate one with `openssl rand -base64 36` "
        "and set it as SECRET_KEY. (ALLOW_INSECURE_SECRET_KEY=true starts anyway, for "
        "throwaway local setups only.)"
    )


def warn_about_removed_settings() -> None:
    if settings.admin_username or settings.admin_password:
        logger.warning(
            "ADMIN_USERNAME / ADMIN_PASSWORD are no longer used and can be removed: the first "
            "administrator is created on the /setup page. Existing accounts are unaffected."
        )


def warn_about_insecure_cookie() -> None:
    """A session cookie without Secure travels in clear text over plain HTTP."""
    if warning := insecure_cookie_warning():
        logger.warning(warning)


def bootstrap() -> None:
    """Create the schema, adopt an initial admin on upgrade, and reset stale campaigns."""
    check_secret_key()
    warn_about_removed_settings()
    warn_about_insecure_cookie()
    with startup_lock():
        _bootstrap_schema_and_data()


def _bootstrap_schema_and_data() -> None:
    Base.metadata.create_all(bind=engine)
    add_missing_columns(engine)
    add_missing_indexes(engine)
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(User)) == 0:
            # Said at every start until it is done: until then, whoever opens
            # the app first becomes its administrator.
            logger.warning(
                "No account exists yet. Open %s/setup to create the first administrator - %s",
                settings.public_base_url.rstrip("/"),
                "it asks for SETUP_TOKEN."
                if first_run.token_required()
                else "until you do, anyone who can reach this address can. Set SETUP_TOKEN "
                "to require a token for it.",
            )
        elif db.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True))) == 0:
            # Upgraded database: nobody would be able to reach the admin pages.
            first = db.scalar(select(User).order_by(User.id))
            if first is not None:
                first.is_admin = True
                logger.info("Granted admin rights to the existing account '%s'.", first.username)
        # SessionLocal does not autoflush: make a promotion just above visible
        # to the adoption query, or it would find no administrator to adopt.
        db.flush()
        first_run.adopt_existing(db)
        ldap_auth.migrate_legacy_settings(db)
        # A campaign left mid-flight by a crash goes back to the queue. Only on
        # SQLite, which is always a single instance: with several instances
        # sharing PostgreSQL, "sending" may mean another one is sending it right
        # now, and the sender's lease already hands over a crashed instance's
        # campaigns (services/sender.py).
        if IS_SQLITE:
            for campaign in db.scalars(select(Campaign).where(Campaign.status == "sending")):
                campaign.status = "queued"
                logger.info("Requeued campaign %s after restart", campaign.id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()
    start_worker()
    ldap_sync.start_worker()
    yield
    ldap_sync.stop_worker()
    stop_worker()


app = FastAPI(title="Bulk Mailer", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

# Above the 15 MB attachment limit. Forms are parsed before authentication, so
# without this an anonymous client can post unbounded bodies.
MAX_REQUEST_BYTES = 25 * 1024 * 1024
app.add_middleware(RequestBodyLimitMiddleware, max_body_size=MAX_REQUEST_BYTES)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="mailer_session",
    same_site="lax",
    https_only=session_cookie_is_secure(),
    max_age=8 * 60 * 60,
)


# Paths that work before the first account exists.
SETUP_OPEN_PATHS = ("/setup", "/static/", "/healthz", "/favicon")


@app.middleware("http")
async def first_run_setup(request: Request, call_next):
    """Until the first administrator exists, every page leads to /setup."""
    path = request.url.path
    if not path.startswith(SETUP_OPEN_PATHS):
        with session_scope() as db:
            done = first_run.is_done(db)
        if not done:
            return redirect("/setup")
    return await call_next(request)


# Authorised by an HMAC token in the request, never by the session cookie, and
# posted cross-site by mail providers on purpose (RFC 8058 one-click).
CSRF_EXEMPT_PATHS = ("/unsubscribe",)


@app.middleware("http")
async def csrf_guard(request: Request, call_next):
    """Reject cross-site state-changing requests (origin/referer check)."""
    if request.url.path not in CSRF_EXEMPT_PATHS and not origin_is_trusted(request):
        return PlainTextResponse(
            "Cross-site request blocked. Please navigate to the app and try again.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return await call_next(request)


# Only what cannot break a page: the templates still have inline scripts and
# handlers, so script-src is left open until they move into app.js. The email
# preview iframe (srcdoc) inherits this policy, so nothing here may restrict
# the images or styles an email uses.
CONTENT_SECURITY_POLICY = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'"
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # Unsubscribe links carry a token in the URL.
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Registered last, so it is outermost and covers the guards' own responses."""
    response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


@app.exception_handler(Exception)
async def server_error_handler(request: Request, exc: Exception):
    """An unhandled error's 500 is built by Starlette's ServerErrorMiddleware,
    outside every user middleware, so security_headers never sees it."""
    return PlainTextResponse(
        "Internal Server Error", status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, headers=SECURITY_HEADERS
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        if request.url.path.startswith("/api") or "application/json" in request.headers.get(
            "accept", ""
        ):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        # quote() so a path holding "&" or "#" stays one parameter instead of
        # being cut short or spilling into another.
        return redirect(f"/login?next={quote(request.url.path)}")
    if exc.status_code == status.HTTP_404_NOT_FOUND:
        return render(request, "404.html")
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        return render(request, "403.html", {"detail": exc.detail}, status_code=403)
    return PlainTextResponse(str(exc.detail), status_code=exc.status_code)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(setup.router)
app.include_router(auth.router)
app.include_router(public.router)
# Before recipients: /recipients/import would otherwise be read as a recipient id.
app.include_router(import_wizard.router)
app.include_router(recipients.router)
app.include_router(mail_templates.router)
app.include_router(campaigns.router)

# Admin-only: these hold stored credentials, or can lock everyone out.
app.include_router(ldap.router, dependencies=[Depends(require_admin)])
app.include_router(auth_providers.router, dependencies=[Depends(require_admin)])
app.include_router(system.router, dependencies=[Depends(require_admin)])
app.include_router(settings_router.router, dependencies=[Depends(require_admin)])
app.include_router(users.router)


@app.get("/")
def dashboard(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    recent = list(db.scalars(select(Campaign).order_by(Campaign.id.desc()).limit(5)))
    smtp = settings_store.get_smtp_config(db)
    return render(
        request,
        "dashboard.html",
        {
            "user": user,
            "recipient_count": db.scalar(select(func.count()).select_from(Recipient)) or 0,
            "suppressed_count": db.scalar(
                select(func.count()).select_from(Recipient).where(Recipient.is_suppressed.is_(True))
            )
            or 0,
            "list_count": db.scalar(select(func.count()).select_from(RecipientList)) or 0,
            "ldap_count": db.scalar(select(func.count()).select_from(LdapProfile)) or 0,
            "sent_total": db.scalar(
                select(func.count())
                .select_from(CampaignRecipient)
                .where(CampaignRecipient.status == "sent")
            )
            or 0,
            "recent": recent,
            "stats": {campaign.id: counts_by_status(db, campaign.id) for campaign in recent},
            "smtp_ready": bool(smtp.host and smtp.from_email),
            # Setup checklist: each step ticks itself off from what already exists.
            "template_count": db.scalar(select(func.count()).select_from(EmailTemplate)) or 0,
            "has_completed_campaign": db.scalar(
                select(func.count())
                .select_from(Campaign)
                .where(Campaign.status == "completed", Campaign.dry_run.is_(False))
            )
            > 0,
        },
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    # Browsers and feed readers ask for this path on their own, ignoring the
    # <link rel="icon"> tags; point them at the real icon instead of a 404.
    return redirect("/static/brand/favicon-32.png", status_code=301)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok", "version": __version__}
