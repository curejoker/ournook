# Contributing

How to work on Nook and keep it healthy. Small project, a few people. The rules are light
but worth following so the docs stay trustworthy and `main` stays deployable.

- **Last updated:** 2026-12-01

---

## 1. Local development

```bash
# Clone and enter the repo
git clone <repo-url> nook && cd nook

# Python environment
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Config (optional for dev: run_dev.py has safe local defaults)
cp .env.example .env        # then fill in real values (never commit .env)

# Run the dev server on http://localhost:5050
python run_dev.py
#   localhost is a secure context, so Web Crypto and service workers work without a TLS
#   cert. The SQLite schema is created automatically on first run (under ./appdata/).
#   For production, Passenger serves the app via passenger_wsgi.py (see ARCHITECTURE.md §6).
```

For quick demos, `run_dev.py` turns on a **Dev: open the demo household** button (F-113) on
the welcome, sign-in and unlock screens. It signs in to `demo@nook.test` through the normal
encrypted flows, creating and seeding the account with stocked shelves on first use. It
never renders in production. To start over, stop the server and delete `./appdata/`.

### GitHub Pages demo (F-114)

The repo root `index.html` is a **generated** page that GitHub Pages serves as a
click-through demo. It loads the real client from `static/` plus `static/js/demo-server.js`,
which answers the app's `/api` and `/auth` requests inside the browser. Rebuild it whenever
you change `templates/index.html`:

```bash
python scripts/build_demo.py
```

`tests/test_demo_build.py` fails if the committed page is stale, and checks the Flask app
never loads the stand-in. Keep asset paths in CSS relative (`url('../fonts/…')`) so they work
under the Pages subpath as well as on the real server.

The browser service worker caches the app shell, so after editing `static/` files do a hard
reload (or clear caches in DevTools → Application) to pick up changes during development.

## 2. Workflow

1. Pick a feature from [`PLAN.md`](./PLAN.md) and note its `F-NNN` ID.
2. Branch: `feat/F-031-quick-add` (or `fix/…`, `docs/…`).
3. Build it, with tests for crypto/sync logic.
4. Open a PR; the other person reviews before merge. Docs-only/trivial changes may self-merge.
5. On merge to a release: update `CHANGELOG.md`, mark the feature `✅ Shipped (x.y.z)` in
   `PLAN.md`, and tag the version.

## 3. Keeping the docs honest

The docs are only useful if they're current. When your change affects them:

| If you change… | Update… |
| --- | --- |
| What we'll build / its order | `PLAN.md` (backlog row or expanded spec) |
| How the system works | `ARCHITECTURE.md` |
| A real architectural choice | add an `ADR` in `DECISIONS.md` (and link it from `PLAN.md`) |
| Security posture / threat model | `SECURITY.md` |
| A shipped, user-visible change | `CHANGELOG.md` |
| Conventions/tokens/formatting | `STYLE.md` |

Bump the `**Last updated:**` line on any doc you edit.

## 4. Tests

```bash
pytest                                  # backend: auth, CSRF, scoping, server-blindness
cd tests && npm install && npm test     # crypto round-trips (encrypt/decrypt, wrap, seal)
```

- Crypto round-trips (encrypt/decrypt, wrap/unwrap, seal/unseal) live in
  `tests/crypto_roundtrip.mjs` and run against the same libsodium the browser uses.
- Backend contract (server stores only ciphertext + references, auth, CSRF, household
  isolation) is covered in `tests/test_smoke.py`.
- Sync logic: queue replay, idempotency, last-write-wins: unit tested as those land.
- Offline behaviour: verify with DevTools offline mode.
- **Passkeys** need a real device (or a configured virtual authenticator): the WebAuthn PRF
  ceremony cannot be exercised headlessly. Server option/verify endpoints and the PRF wrap
  crypto are unit tested; the full enrol/unlock must be checked on a phone or laptop with a
  PRF-capable authenticator (ADR-005). `run_dev.py` sets the RP ID to `localhost` for this.
- Run both suites before opening a PR.

## 5. Deployment (cPanel / WHC)

First-time setup is documented step by step in [`DEPLOYMENT.md`](./DEPLOYMENT.md). The
day-to-day redeploy loop, once the app exists:

1. `git pull` the code on the server (cPanel Git, SSH, or SFTP).
2. Install/upgrade deps in the Passenger virtualenv if `requirements.txt` changed.
3. Update environment variables in the Python App config if `.env.example` changed.
4. Restart: `touch tmp/restart.txt`.
5. Smoke-test over HTTPS: register, unlock, create an encrypted item; confirm the DB holds
   ciphertext.

The schema is created automatically on first run; document any new manual step in
`DEPLOYMENT.md` so deploys stay reproducible.

## 6. Definition of done

- Acceptance criteria in the feature's `PLAN.md` entry are met.
- Tests pass; offline/edge paths checked.
- Relevant docs updated and `Last updated` bumped.
- For releases: `CHANGELOG.md`, `PLAN.md` status, and the version tag are all in sync.
