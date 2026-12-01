# Deployment (cPanel + Passenger)

How to deploy Nook on shared cPanel hosting (Web Hosting Canada). This is the first-time
setup guide; for the day-to-day workflow and the short redeploy checklist see
[`CONTRIBUTING.md`](./CONTRIBUTING.md) §5. For *why* the topology looks like this, see
[`ARCHITECTURE.md`](./ARCHITECTURE.md) §6 and [`DECISIONS.md`](./DECISIONS.md) (ADR-001).

- **Last updated:** 2026-06-12 (v0.6.2: email setup is current, test-email script added)

---

## 1. What you are deploying

```
Browser ──HTTPS──▶ subdomain (app.yourdomain.com)
                        │  Phusion Passenger (WSGI)
                        ▼
                 passenger_wsgi.py ──▶ app factory (Flask)
                        │
                        ▼
                 SQLite (WAL) at ~/appdata/nook.db   ← OUTSIDE the web root
```

Two rules drive every step below (CLAUDE.md §3):

- **The application code lives outside `public_html`.** Passenger runs it; the web root only
  needs to point at it.
- **The database lives outside the web root** so the SQLite file can never be downloaded over
  HTTP. It holds only ciphertext, but defence in depth still applies.

There is **no build step** and **no separate `.wasm` file**: the frontend is plain ES
modules and the vendored libsodium build embeds its WASM (ADR-014, F-073).

---

## 2. Prerequisites

- A cPanel account with **Setup Python App** (Phusion Passenger). WHC includes this.
- A domain you control, to add a **subdomain** for the app.
- Python 3.11 or newer offered by the host (check the Setup Python App version list).
- Optional but recommended: **SSH / Terminal** access for `git` and `pip`. Everything can
  also be done through the cPanel file manager and UI if SSH is unavailable.

---

## 3. Create the subdomain

1. cPanel → **Domains** (or **Subdomains**) → create `app.yourdomain.com`.
2. Note the document root cPanel proposes (e.g. `/home/USER/app.yourdomain.com`). Passenger
   will manage what is served here, so you do not need to put files in it by hand.

---

## 4. Get the code onto the server

Pick whichever you have access to. Place the repository **outside** `public_html`, for
example at `/home/USER/nook`.

**Option A: Git (cPanel Terminal or SSH).**
```bash
cd ~
git clone https://github.com/patrick-mikk/nook.git nook
```

**Option B: cPanel → Git Version Control.** Create a clone of the repository with the
repository path set to `/home/USER/nook`.

**Option C: SFTP / File Manager.** Upload the project to `/home/USER/nook`. Do **not** upload
`.env`, `.venv/`, `appdata/`, `node_modules/`, or any `*.db` file (`.gitignore` already
excludes these from the repo).

---

## 5. Create the Python application

cPanel → **Setup Python App** → **Create Application**:

| Field | Value |
| --- | --- |
| Python version | 3.11+ (the newest offered) |
| Application root | `nook` (i.e. `/home/USER/nook`) |
| Application URL | `app.yourdomain.com` |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |

Create the app. cPanel provisions a virtualenv and shows a command to enter it, like:
```bash
source /home/USER/virtualenv/nook/3.11/bin/activate && cd /home/USER/nook
```
Keep that command; you will use it to install dependencies and run one-off scripts.

---

## 6. Install dependencies

In the activated virtualenv (from §5), or via the **Run Pip Install** action in Setup Python
App pointed at `requirements.txt`:
```bash
pip install -r requirements.txt
```
This installs Flask and python-dotenv. The crypto runs in the browser, so the server needs no
crypto packages (ARCHITECTURE.md §3).

---

## 7. Configure environment variables

Set these in **Setup Python App → Environment variables** (preferred on cPanel, so nothing
sensitive is written to disk). They mirror [`.env.example`](../.env.example); never commit a
real `.env`.

| Variable | Value |
| --- | --- |
| `FLASK_ENV` | `production` |
| `FLASK_SECRET_KEY` | a long random string (see below) |
| `APP_BASE_URL` | `https://app.yourdomain.com` |
| `DATABASE_PATH` | `/home/USER/appdata/nook.db` (outside the web root) |
| `ATTACHMENTS_PATH` | `/home/USER/appdata/attachments` (encrypted blobs, outside the web root) |

Generate the secret with the virtualenv Python:
```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

In production, a missing `FLASK_SECRET_KEY` makes the app refuse to start (by design,
SECURITY.md §5). Also set the `WEBAUTHN_*` variables (passkeys) and the `SMTP_*` variables
(magic links, invites, automation reminders); see §12 for the email setup and test.

---

## 8. Database location and permissions

- `DATABASE_PATH` must point **outside** `public_html`. `~/appdata/nook.db` is a good choice.
- The schema is created **automatically on first run** (`app/db.py:init_db`), and the
  `appdata/` directory is created if missing. No manual migration step is needed for the
  initial release.
- Ensure the directory is writable by the application user (it is, under your home directory).
  WAL mode produces `nook.db-wal` and `nook.db-shm` alongside the database; that is expected.

---

## 9. Enable HTTPS

HTTPS is **mandatory**: Web Crypto and service workers only run in a secure context
(SECURITY.md §5).

1. cPanel → **SSL/TLS Status** (AutoSSL) or **Let's Encrypt** → issue a certificate for
   `app.yourdomain.com`.
2. Force HTTPS: cPanel → **Domains** → toggle **Force HTTPS Redirect** for the subdomain, or
   add a redirect in the subdomain's `.htaccess`. HSTS is sent by the app in production
   (`app/security.py`).

---

## 10. Restart and smoke-test

Restart Passenger after any code, dependency, or environment change:
```bash
touch /home/USER/nook/tmp/restart.txt
```
(or use **Restart** in Setup Python App).

Then verify, over HTTPS:

1. `https://app.yourdomain.com/healthz` returns `{"status": "ok"}`.
2. The app shell loads; create an account, add an item, reload, and unlock with your password.
3. Send a test email (see §12) and request a magic link end to end.
4. **Confirm the server is blind**: inspect the database and check that list/item content is
   ciphertext, not readable text (BEST_PRACTICES.md §7):
   ```bash
   sqlite3 ~/appdata/nook.db "SELECT encrypted_meta FROM lists LIMIT 1;"
   ```
   You should see a base64 blob, never a list name.

---

## 11. Redeploying an update

```bash
cd ~/nook && git pull
source /home/USER/virtualenv/nook/3.11/bin/activate
pip install -r requirements.txt          # only if requirements changed
touch ~/nook/tmp/restart.txt             # restart Passenger
```
Then repeat the §10 smoke test. If `.env.example` gained a variable, set it in the Python App
environment first.

---

## 12. Email

Magic-link sign-in (F-004), household invites (F-021), and automation reminders (F-062,
F-084) all send mail, and every message is content-free (ADR-009). To set it up:

1. Create a mailbox on the subdomain (cPanel → **Email Accounts**), e.g.
   `app@app.yourdomain.com`.
2. Configure **SPF / DKIM / DMARC** for the domain (cPanel → **Email Deliverability**) or
   the links will land in spam.
3. Set the `SMTP_*` variables in the Python App environment (host, port 465/SSL or
   587/STARTTLS, username, password, from address). Leave `SMTP_USERNAME` empty only if
   your relay genuinely needs no auth.
4. **Prove it works** before relying on it:
   ```bash
   source /home/USER/virtualenv/nook/3.11/bin/activate
   SMTP_HOST=mail.yourdomain.com SMTP_FROM=app@app.yourdomain.com      SMTP_USERNAME=app@app.yourdomain.com SMTP_PASSWORD=...      python /home/USER/nook/scripts/send_test_email.py you@example.com
   ```
   The script prints the connection mode and the exact failure if anything is wrong;
   check the inbox **and** the spam folder.

If SMTP is left unconfigured, the app still runs: links are written to the application
log instead of being emailed (useful in development, useless in production).

---

## 13. Backups and cron

Two scripts ship with the app (F-075, F-076); run them nightly via cPanel → **Cron Jobs**,
using the virtualenv Python and the same environment variables as the app:

```bash
# Nightly at 03:10: WAL checkpoint + dated backup + retention pruning (default 14 days)
10 3 * * * DATABASE_PATH=$HOME/appdata/nook.db BACKUP_PATH=$HOME/backups \
  /home/USER/virtualenv/nook/3.11/bin/python /home/USER/nook/scripts/backup_db.py

# Nightly at 03:20: purge used/expired magic-link tokens and invites
20 3 * * * DATABASE_PATH=$HOME/appdata/nook.db \
  /home/USER/virtualenv/nook/3.11/bin/python /home/USER/nook/scripts/purge_expired.py
```

The backup is ciphertext, like the live database. Verify a restore periodically
(`sqlite3 backup.db "SELECT count(*) FROM users;"`). Attachment blobs under
`ATTACHMENTS_PATH` are also ciphertext; include that directory in your backup routine
(e.g. add `cp -r $HOME/appdata/attachments $HOME/backups/` to the same cron).

---

## 14. Troubleshooting

| Symptom | Where to look |
| --- | --- |
| 500 on every page | `~/nook/stderr.log` / `passenger.log`; usually a missing env var or dependency. |
| App starts but won't accept logins | Confirm `FLASK_SECRET_KEY` is set and stable (it must not change between requests). |
| "Could not reach the server" in the UI | HTTPS not enabled, or the Python App is stopped; restart it. |
| Service worker / crypto not working | The page must be served over HTTPS (not plain HTTP). |
| Database errors | Check `DATABASE_PATH` is writable and outside `public_html`. |

After fixing anything, `touch tmp/restart.txt` to reload Passenger.

---

## 15. Pre-launch security checklist

Run through [`SECURITY.md`](./SECURITY.md) §7 before sharing the app: confirm content is
ciphertext at rest, HTTPS is enforced, secure cookies and CSP are present, and no secrets are
in the repo.
