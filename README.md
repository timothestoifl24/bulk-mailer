<p align="center">
  <a href="https://bulkmailer.timothestoifl24.dev">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="assets/logo-wordmark-dark.svg">
      <img src="assets/logo-wordmark.svg" alt="Bulk Mailer" height="72">
    </picture>
  </a>
  <br><br>
  <strong>Send one message to many recipients, from LDAP, CSV or a list, from one container.</strong>
  <br><br>
  <a href="https://github.com/timothestoifl24/bulk-mailer/releases/latest"><img src="https://img.shields.io/github/v/release/timothestoifl24/bulk-mailer?sort=semver&display_name=tag&style=for-the-badge&label=version&color=4F46E5&logo=github&logoColor=white" alt="Latest release"></a>
  <a href="https://hub.docker.com/r/timothestoifl24/bulk-mailer"><img src="https://img.shields.io/docker/pulls/timothestoifl24/bulk-mailer?style=for-the-badge&color=4338CA&logo=docker&logoColor=white" alt="Docker pulls"></a>
  <img src="https://img.shields.io/badge/arch-amd64%20%7C%20arm64-0F172A?style=for-the-badge" alt="Architectures: amd64 | arm64">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/timothestoifl24/bulk-mailer?style=for-the-badge&color=0F172A" alt="License"></a>
  <br><br>
  <a href="https://bulkmailer.timothestoifl24.dev/setup/"><strong>Set it up</strong></a> &nbsp;·&nbsp;
  <a href="https://bulkmailer.timothestoifl24.dev/guide">Guide</a> &nbsp;·&nbsp;
  <a href="https://bulkmailer.timothestoifl24.dev/screenshots">Screenshots</a> &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a> &nbsp;·&nbsp;
  <a href="https://bulkmailer.timothestoifl24.dev/dev/">Development docs</a>
</p>

Bulk Mailer sends one message to many recipients: typed in, pasted, uploaded as CSV, or pulled straight
from LDAP / Active Directory. It comes as one container image on SQLite or PostgreSQL, renders every page
on the server, and runs fully offline on an isolated network.

<p align="center">
  <img src="screenshots/02-dashboard.png" alt="Bulk Mailer dashboard" width="820">
</p>

<a href="https://ko-fi.com/Z4F028KJ68"><img src="https://img.shields.io/badge/Buy_me_a_coffee-4F46E5?style=for-the-badge&logo=ko-fi&logoColor=white" alt="Buy me a coffee on Ko-fi"></a>

## <img src="assets/icons/star.svg" alt="" height="20" align="top"> Features

- Recipients typed in, pasted, uploaded as CSV or imported from LDAP / Active Directory, with a review before anything is written
- Lists that stay in sync with the directory search or group that filled them
- Templates with per-recipient placeholders, rendered in a sandbox, and a live preview on real data
- A dry run that renders and checks every message without delivering anything
- Throttled sending with live progress, pause, resume, cancel and retry-only-the-failures
- One-click unsubscribe and `List-Unsubscribe` headers, honoured by every later campaign
- Admin interface based on [Tabler](https://tabler.io), with sign-in through local accounts, LDAP or OpenID Connect

<a id="quick-setup"></a>

## <img src="assets/icons/rocket.svg" alt="" height="20" align="top"> Quick Setup

1. [Install Docker](https://docs.docker.com/get-docker/) with the Compose plugin, or Podman with
   `podman compose`. On Windows, run the commands below in [WSL](https://learn.microsoft.com/windows/wsl/install).
2. Create a folder, get the Compose file, generate the secrets and start the stack:

```bash
mkdir -p bulk-mailer && cd bulk-mailer
cat > compose.yaml <<'EOF'
services:
  app:
    image: docker.io/timothestoifl24/bulk-mailer:latest
    restart: unless-stopped
    ports:
      - "8000:8000"
    environment:
      SECRET_KEY: "${MAILER_SECRET_KEY:?set MAILER_SECRET_KEY in .env}"
    volumes:
      - mailer-data:/data
volumes:
  mailer-data:
EOF
# Generates the secret once; running this again keeps the existing one.
grep -qs '^MAILER_SECRET_KEY=' .env || echo "MAILER_SECRET_KEY=$(openssl rand -hex 32)" >> .env
docker compose up -d
```

3. Open [http://localhost:8000](http://localhost:8000) and create the first administrator.

To update later, run `docker compose pull && docker compose up -d` in the same folder.

This is the bare minimum, on SQLite. See the [documentation](https://bulkmailer.timothestoifl24.dev/setup/) for
PostgreSQL, Kubernetes, HTTPS and the [configuration reference](https://bulkmailer.timothestoifl24.dev/advanced-config).

<a id="development"></a>

## <img src="assets/icons/code.svg" alt="" height="20" align="top"> Development

```bash
# Run the app from this checkout, on SQLite, with auto-reload.
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # set SECRET_KEY at minimum
python run.py --reload          # http://127.0.0.1:8000

# The tests (SQLite by default; TEST_DATABASE_URL runs them against PostgreSQL).
python -m pytest -q

# Or the whole stack in containers: app, PostgreSQL and a throwaway SMTP sink.
grep -qs '^MAILER_SECRET_KEY=' .env || echo "MAILER_SECRET_KEY=$(openssl rand -base64 36)" >> .env
docker compose --profile dev up -d --build     # or: podman compose
```

| Path | What it is |
| --- | --- |
| `app/` | The FastAPI app: `routers/` for the pages, `services/` for sending, rendering, LDAP and sign-in, `templates/` and `static/` for the UI |
| `tools/` | The healthcheck, the development SMTP sink, the screenshot and release scripts |
| `tests/` | The test suite (pytest) |
| `Dockerfile`, `compose.yaml` | The image, and the full stack with PostgreSQL and the SMTP sink |
| `deploy/kubernetes/` | Kubernetes manifests |
| `assets/`, `screenshots/` | Logo, README icons and the screenshots |
| `docs/` | The documentation site (VitePress), published to bulkmailer.timothestoifl24.dev |

CI runs the tests on SQLite and PostgreSQL for every pull request and builds an amd64 and arm64 image.
Running against PostgreSQL, rebuilding the image and the rest of the workflow are in
[CONTRIBUTING.md](CONTRIBUTING.md).

## <img src="assets/icons/sitemap.svg" alt="" height="20" align="top"> Architecture

```mermaid
flowchart TB
  browser(["browser :8000"])
  subgraph box["bulk-mailer — one container, amd64 + arm64"]
    web["FastAPI app<br/>server-rendered pages, Tabler UI"]
    sender["Send worker<br/>throttle, pause, resume, leases"]
    sync["LDAP sync worker<br/>keeps synced lists current"]
  end
  db[("SQLite in /data<br/>or PostgreSQL")]
  ldap[("LDAP / Active Directory")]
  oidc(["OpenID Connect provider"])
  smtp(["your SMTP server"])
  browser --> web
  web --> db
  sender --> db
  sync --> db
  web -->|"import, sign-in"| ldap
  sync -->|"re-run stored searches"| ldap
  web -->|"sign-in"| oidc
  sender -->|"SMTP"| smtp
```

| Image | Runs |
| --- | --- |
| [`timothestoifl24/bulk-mailer`](https://hub.docker.com/r/timothestoifl24/bulk-mailer) (`linux/amd64`, `linux/arm64`) | The web app with its send and LDAP sync workers, on SQLite in `/data` or an external PostgreSQL |

Campaign progress lives in the database, so a restart resumes where it left off. Several instances can
share one PostgreSQL database: the worker that claims a campaign holds a lease on it, and another
instance only takes over once that lease lapses. Attachments and the SQLite file live in `/data`, the
only path the unprivileged container user can write to.

## <img src="assets/icons/code-pull-request.svg" alt="" height="20" align="top"> Contributing

Pull requests are welcome against the `develop` branch; official releases are made from `main`.
Please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

Documentation for `develop` is available for preview at
[bulkmailer.timothestoifl24.dev/dev](https://bulkmailer.timothestoifl24.dev/dev/).

## <img src="assets/icons/life-ring.svg" alt="" height="20" align="top"> Getting Support

1. [Found a bug?](https://github.com/timothestoifl24/bulk-mailer/issues)
2. [Have a question?](https://github.com/timothestoifl24/bulk-mailer/discussions)
3. [Found a vulnerability?](https://github.com/timothestoifl24/bulk-mailer/security/advisories/new) See [SECURITY.md](SECURITY.md).

## <img src="assets/icons/scale-balanced.svg" alt="" height="20" align="top"> License

Bulk Mailer is released under the [MIT License](LICENSE).
