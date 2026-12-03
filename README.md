# Masala Markt – WhatsApp Customer Registration

A small web app for **Masala Markt, Ollenhauerstraße 138, 13403 Berlin**. Customers scan a QR code
in the shop, enter their name and WhatsApp number, and give consent. The shop admin then adds them
to the WhatsApp offers group **by hand**. Nobody is ever added automatically.

**Stack:** Python 3.12+ · FastAPI · SQLite + SQLAlchemy · Jinja2 · Tailwind CSS (pre-compiled) ·
vanilla JS · Uvicorn · `qrcode` · Docker. No paid APIs, no Redis, no external CDNs.

| Page | URL |
|---|---|
| Customer registration | `/register` |
| Success page | `/success` |
| Privacy policy | `/privacy` |
| Admin login | `/admin/login` |
| Admin dashboard | `/admin/dashboard` |
| QR code & poster | `/admin/qr`, `/admin/qr.png`, `/admin/poster` |

API: `POST /api/register` (public) · `GET /api/admin/customers` ·
`PATCH /api/admin/customers/{id}/status` · `PATCH /api/admin/customers/{id}/notes` ·
`DELETE /api/admin/customers/{id}` · `GET /api/admin/export/csv` (all admin endpoints need login;
changes also need the CSRF header). Errors always look like
`{"error": {"code": "...", "message": "...", "fields": {...}}}`.

---

## ⚠️ Before going live (GDPR)

1. **Complete the privacy policy** in `app/templates/privacy.html`. Fill in every `[bracketed]`
   field (owner name, contact email, hosting provider, retention period), get it checked by a
   data-protection advisor, then remove the red template notice.
2. **Decide your retention procedure.** For example: delete entries that were never added after X
   months, and handle "STOP" or removal requests with the 🗑 button on the dashboard.
3. **Mind the group type.** In a normal WhatsApp group every member can see every other member's
   phone number. An announcement-only WhatsApp **Community** or a **Channel** exposes members less.
   Check WhatsApp's current behaviour and describe it in the privacy policy.
4. Only add people who registered with consent, and use the list only for offers.

---

## Project structure

```
app/
  main.py            app factory, security headers, error handling
  config.py          settings from environment / .env
  database.py        SQLite engine, auto-creates tables on startup
  models.py          Customer, Admin (timestamps stored in UTC)
  schemas.py         Pydantic validation
  auth.py            bcrypt, session cookies, CSRF
  phone.py           phone validation + E.164 normalisation (DE/PK/international)
  services.py        registration, search/filter/pagination, stats, CSV
  qr.py              QR PNG generation
  ratelimit.py       in-memory rate limiter
  timeutil.py        UTC ⇄ Europe/Berlin
  routes/customer.py public pages + POST /api/register
  routes/admin.py    login, dashboard, QR/poster, admin API
  templates/         register, success, privacy, admin_login, admin_dashboard, admin_qr, poster, error
  static/css/        app.css (compiled Tailwind) + input.css (source)
  static/js/         register.js, admin.js, poster.js
scripts/
  create_admin.py    create admin / change password
  generate_qr.py     write the QR code PNG
  backup_db.py       safe online SQLite backup
tests/               pytest suite (57 tests)
deploy/              Caddyfile, nginx example
Dockerfile, docker-compose.yml, requirements.txt, .env.example
```

---

## Run locally (Windows / macOS / Linux)

```powershell
cd MasalaMarkt
py -3.12 -m venv .venv            # any Python 3.12+ works
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # then edit: APP_ENV=development, SESSION_COOKIE_SECURE=false,
                                  # PUBLIC_BASE_URL=http://localhost:8000, DATABASE_URL=sqlite:///./data/masala_markt.db
python scripts/create_admin.py --username owner
uvicorn app.main:app --reload
```

Open <http://localhost:8000/register> and <http://localhost:8000/admin/login>.

Run the tests with `pytest`. To also check that the QR code decodes, install
`opencv-python-headless` (dev only); otherwise that one test is skipped.

The stylesheet is already compiled. You only need Node if you change Tailwind classes:
`npm install && npm run build:css`.

---

## Admin accounts

Passwords are hashed with bcrypt and must be at least 12 characters. None are hardcoded.

* **Create the first admin:** `python scripts/create_admin.py --username owner`
  (Docker: `docker compose exec app python scripts/create_admin.py --username owner`).
  Alternatively set `ADMIN_USERNAME` and `ADMIN_PASSWORD` in `.env` for the first start only.
  The admin is created when no admin exists yet. Remove `ADMIN_PASSWORD` afterwards.
* **Change a password:** `python scripts/create_admin.py --username owner --reset`
  (Docker: `docker compose exec app python scripts/create_admin.py --username owner --reset`).
  This also logs out every open session of that admin.

---

## Deploy on a cheap VPS (Hetzner, Netcup, IONOS, … ~4–6 €/month)

Any small Linux VPS (1 vCPU, 1–2 GB RAM, Ubuntu 24.04) is plenty. An EU / German location makes GDPR easier.

1. **Point your domain at the server.** At your domain registrar, create an `A` record such as
   `register.your-domain.com → <server IPv4>` (and `AAAA` for IPv6 if you have it).
2. **Install Docker** on the server:
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker $USER   # log out and in again
   ```
3. **Copy the project** to the server (`git clone …` or `scp -r MasalaMarkt user@server:~`).
4. **Configure it:**
   ```bash
   cd MasalaMarkt
   cp .env.example .env
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as SECRET_KEY
   nano .env      # SECRET_KEY, PUBLIC_BASE_URL=https://register.your-domain.com,
                  # APP_ENV=production, SESSION_COOKIE_SECURE=true
   echo "DOMAIN=register.your-domain.com" >> .env
   ```
5. **Start the app with automatic HTTPS (Caddy):**
   ```bash
   docker compose --profile https up -d --build
   docker compose exec app python scripts/create_admin.py --username owner
   ```
   Caddy fetches and renews a free Let's Encrypt certificate automatically. Ports 80 and 443 must be
   open (`sudo ufw allow 80,443/tcp`, and keep SSH open: `sudo ufw allow OpenSSH`).
6. Open `https://register.your-domain.com/admin/login`, go to **QR & Poster**, print the poster
   with *Background graphics* enabled, and test it with an iPhone and an Android phone.

**Using Nginx instead of Caddy:** run `docker compose up -d --build` (without the profile) and
follow `deploy/nginx.conf.example` plus `certbot --nginx`.

**Updates:** `git pull && docker compose --profile https up -d --build`. The data stays on the volume.

### Useful commands

```bash
docker compose ps                     # status (healthcheck: /healthz)
docker compose logs -f app            # logs
docker compose restart app            # restart
docker compose down                   # stop (data is kept in the masala_data volume)
```

---

## Data persistence & backups

The SQLite database is `/app/data/masala_markt.db` inside the named Docker volume `masala_data`.
It survives restarts, rebuilds and `docker compose down`. Only `docker compose down -v` deletes it,
so never use `-v`.

**Back up** (safe while running; uses SQLite's online backup API):

```bash
docker compose exec app python scripts/backup_db.py --out-dir /app/data/backups --keep 14
docker compose cp app:/app/data/backups ./backups      # copy to the host
```

Nightly cron on the host (`crontab -e`):

```
30 3 * * * cd /home/USER/MasalaMarkt && docker compose exec -T app python scripts/backup_db.py --out-dir /app/data/backups --keep 14
```

(On Windows in Git Bash, run these with `MSYS_NO_PATHCONV=1` in front, otherwise Git Bash rewrites
`/app/...` into a Windows path. PowerShell and Linux need nothing extra.)

Also copy backups off the server from time to time (they contain personal data, so store them
securely). **Restore:** stop the app, then
`docker compose cp ./backups/masala_markt-YYYYMMDD-HHMMSS.db app:/app/data/masala_markt.db`, then
`docker compose start app`.

---

## Changing the domain → new QR code

The QR code always encodes `PUBLIC_BASE_URL + /register`.

1. Update `PUBLIC_BASE_URL` (and `DOMAIN`) in `.env`, then run `docker compose --profile https up -d`.
2. Download the new code from **Admin → QR & Poster**, or run
   `python scripts/generate_qr.py` (or `--url https://new-domain/register --out qr/new.png`).
3. Reprint the poster and replace the old one in the shop.

---

## Security summary

* bcrypt password hashes; admin session in a signed, `HttpOnly`, `SameSite=Lax` cookie (`Secure` in
  production), expires after 8 h, and is invalidated when the password changes
* CSRF tokens on login/logout forms and an `X-CSRF-Token` header on all admin changes
* Rate limits: registration 10 / 10 min per IP; login 10 failures / 15 min per IP
* Strict Content-Security-Policy (no inline scripts, no third-party resources), `X-Frame-Options`,
  `nosniff`, `no-store` and `noindex` on admin pages; `/docs` disabled in production
* SQLAlchemy ORM only (parameterised queries); LIKE wildcards escaped in search
* No customer data in public responses; CSV export protected against formula injection
* Customers get no cookies; secrets only via environment variables; container runs as non-root
