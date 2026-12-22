"""Public endpoints that recipients (not operators) reach: unsubscribe."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Recipient
from ..security import verify_unsubscribe_token
from ..services.importer import get_recipient, normalise_email
from ..web import render

router = APIRouter(tags=["public"])


@router.get("/unsubscribe")
def unsubscribe_form(request: Request, e: str = "", t: str = ""):
    valid = bool(e) and verify_unsubscribe_token(e, t)
    return render(
        request,
        "unsubscribe.html",
        {"email": e, "token": t, "valid": valid, "done": False},
    )


@router.post("/unsubscribe")
def unsubscribe(
    request: Request,
    email: str = Form(""),
    token: str = Form(""),
    e: str = "",
    t: str = "",
    db: Session = Depends(get_db),
):
    """The page's button, or a mail provider's one-click unsubscribe (RFC 8058).

    One-click POSTs `List-Unsubscribe=One-Click` to the List-Unsubscribe URL
    itself, so the address and token come from its query string. It carries no
    Origin, Referer or cookie, which is why this path skips the CSRF guard: the
    HMAC token is what authorises it.
    """
    email = email or e
    token = token or t
    valid = bool(email) and verify_unsubscribe_token(email, token)
    if valid:
        address = normalise_email(email)
        recipient = get_recipient(db, address)
        if recipient is None:
            # Pasted into a campaign, or deleted since: remember the opt-out anyway.
            recipient = Recipient(email=address, source="manual")
            db.add(recipient)
        if not recipient.is_suppressed:
            recipient.is_suppressed = True
            recipient.suppressed_reason = "Unsubscribed via link"
            db.commit()
    return render(
        request,
        "unsubscribe.html",
        {"email": email, "token": token, "valid": valid, "done": True},
    )
