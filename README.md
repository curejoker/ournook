# Nook

> A private, end-to-end-encrypted household tracker for shared apartments: lists of things
> you need and items around the home, designed to be used primarily on phones and
> occasionally on laptops. Self-hosted on shared cPanel hosting (Web Hosting Canada).

**Status:** `v0.5.0` shipped: the E2EE core (password, passkey, magic-link, recovery key),
household sharing, the offline-first PWA layer, item collaboration (notes, comments,
assignment), and the shared-responsibility suite: expenses with four split modes, balances
and settle-up, recurring bills, chores with rotation, house notes and contacts, and
encrypted receipt/PDF attachments, in the four-tab mockup design.
See [`CHANGELOG.md`](./docs/CHANGELOG.md).

**Try it:** a click-through demo with sample data runs at
<https://curejoker.github.io/ournook/> (nothing you do there leaves your browser).

---

## What this is

The members of a **household** (two or more roommates or family) share it. Inside it they
keep lists (groceries, hardware, "need to buy," chores) and items. Everything personal and
household-related is encrypted
**in the browser** before it reaches the server, so the host stores only ciphertext and
internal references (UUIDs, timestamps, sort positions, wrapped keys): never the plaintext
content of your lists.

It is a Progressive Web App: installable to the home screen, mobile-first, with
drag-and-drop reordering, optimistic offline-capable writes, and passkey unlock.

## Core design choices (one-liners)

- **Backend:** Flask on Phusion Passenger (WSGI), the model cPanel supports.
- **Database:** SQLite (WAL mode), file stored outside the web root.
- **Frontend:** Mobile-first PWA, vanilla/Alpine.js + SortableJS, client-side rendering.
- **Encryption:** libsodium.js (Argon2id KDF, X25519 sealed boxes for sharing, secretbox
  for data); WebCrypto for the passkey-PRF wrapping layer.
- **Identity & unlock:** master key wrapped under multiple secrets (password, per-device
  passkey/WebAuthn-PRF, recovery key); magic links for bootstrap/fallback.
- **Sync:** delta sync on `updated_at`, last-write-wins, optimistic UI with sync badges.
- **Email:** SMTP via the subdomain mailbox for invites and *generic* notifications only
  (the server cannot read content, so it cannot describe it).

See [`ARCHITECTURE.md`](./docs/ARCHITECTURE.md) for how it all fits together and
[`SECURITY.md`](./docs/SECURITY.md) for what is and is not protected.

## Repository layout

```
.                      README.md · CLAUDE.md · .env.example · .gitignore · scaffold
├── docs/              all project documentation (below)
├── app/               Flask app (factory, config, db, auth/, api/, email/)
├── static/            PWA: css/tokens.css, js/, manifest, service-worker, icons
├── templates/         client-rendered app shell
├── migrations/        SQL schema
├── mockups/           static visual mockups of the fully featured app (illustrative only)
└── tests/
```

## Documentation map

The operating manual `CLAUDE.md` and this `README.md` stay at the repo root; everything
else lives in `docs/`.

| Document | Purpose |
| --- | --- |
| [`README.md`](./README.md) | This file: overview and entry point. |
| [`CLAUDE.md`](./CLAUDE.md) | Operating manual for agents/humans, read first every session. |
| [`docs/PLAN.md`](./docs/PLAN.md) | Living roadmap and feature backlog. **The source of truth for what we're building and in what order.** |
| [`docs/CHANGELOG.md`](./docs/CHANGELOG.md) | What has actually shipped, per release. |
| [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | How the system works: components, key hierarchy, data model, sync. |
| [`docs/SECURITY.md`](./docs/SECURITY.md) | Threat model, guarantees, key management, recovery. |
| [`docs/BEST_PRACTICES.md`](./docs/BEST_PRACTICES.md) | Engineering and UX standards we hold ourselves to. |
| [`docs/STYLE.md`](./docs/STYLE.md) | Code style, naming, commits, and the UI design-token system. |
| [`docs/DECISIONS.md`](./docs/DECISIONS.md) | Architecture Decision Records: why we chose what we chose. |
| [`docs/CONTRIBUTING.md`](./docs/CONTRIBUTING.md) | Dev setup, workflow, and how to keep these docs current. |
| [`docs/DEPLOYMENT.md`](./docs/DEPLOYMENT.md) | Step-by-step cPanel + Passenger deployment guide. |
| [`docs/BRAND_GUIDELINES.md`](./docs/BRAND_GUIDELINES.md) | Brand system (+ `BRAND_GUIDELINES.html`, the visual demo). |
| [`.env.example`](./.env.example) | Documented configuration variables (never commit a real `.env`). |

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run_dev.py                                    # http://localhost:5050
```

`localhost` is a secure context, so Web Crypto and the service worker work without a TLS
cert; the SQLite schema is created on first run. Full dev, test, and deploy steps are in
[`CONTRIBUTING.md`](./docs/CONTRIBUTING.md).

## License

Not yet chosen. See [`DECISIONS.md`](./docs/DECISIONS.md) → open decisions.
