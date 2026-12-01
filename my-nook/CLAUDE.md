# CLAUDE.md

Operating manual for anyone (human or AI agent) working in this repository. **Read this
first, every session.** It is binding: the rules here override convenience.

- **Last updated:** 2026-06-12

---

## 1. What this is

**Nook** (working title): a private, **end-to-end-encrypted**, mobile-first household
tracker for the people who share a home (two or more), self-hosted on shared cPanel hosting
(Web Hosting Canada).

**The defining constraint:** the server stores only **ciphertext and internal references**.
It can never read personal or household content. Every change you make must preserve that.

### Project snapshot

| | |
| --- | --- |
| Backend | Flask on Phusion Passenger (WSGI) |
| Database | SQLite (WAL), outside the web root |
| Frontend | Mobile-first PWA, Alpine.js + SortableJS, client-rendered |
| Crypto | libsodium.js (Argon2id, secretbox, sealed boxes) + WebCrypto (passkey-PRF wrap) |
| Identity | Multi-wrap master key (password / passkey / recovery); magic links; WebAuthn PRF |
| Sync | Delta sync on `updated_at`, last-write-wins, optimistic UI |
| Hosting | cPanel + Passenger; HTTPS mandatory; SMTP via subdomain mailbox |

Key decisions are recorded in `DECISIONS.md` (ADR-001…ADR-009). Don't re-litigate them; if one
needs to change, supersede it with a new ADR (see §4.2).

---

## 2. The documentation set

`README.md` (map) · `PLAN.md` (what/when) · `CHANGELOG.md` (shipped) · `ARCHITECTURE.md` (how) ·
`SECURITY.md` (guarantees) · `DECISIONS.md` (why) · `BEST_PRACTICES.md` (principles) ·
`STYLE.md` (mechanics) · `CONTRIBUTING.md` (workflow) · `DEPLOYMENT.md` (cPanel deploy) ·
`BRAND_GUIDELINES.md` + `.html` (identity) · `.env.example` · `.gitignore`.

**Single source of truth: never duplicate, always cross-link:**
PLAN = what/when · ARCHITECTURE = how · SECURITY = guarantees · DECISIONS = why ·
BEST_PRACTICES = principles · STYLE = mechanics. If two docs would say the same thing, one
states it and the other links.

---

## 3. Non-negotiable invariants

Violating any of these is a defect, regardless of what was asked:

1. **Never log, transmit, serialise, or persist** the master key, any unwrapped private key,
   the household key, or a PRF secret. Derive in memory, use, discard.
2. **The server stores only ciphertext + references.** Never add a database column or endpoint
   that stores or returns plaintext personal/household content.
3. **Email is the only plaintext PII** the server holds (ADR-007). Do not introduce more.
4. **HTTPS only.** Crypto and service workers require a secure context; never assume plain HTTP.
5. **Secrets live only in environment variables.** Never commit `.env`, `*.db`, WAL files, or
   backups (`.gitignore` enforces this; don't bypass it).
6. **Don't roll your own crypto** or weaken parameters. Any crypto change requires a new ADR, a
   `SECURITY.md` update, and round-trip tests.
7. **Server-sent emails are content-free** (the server can't read content (ADR-009)).
8. **Fail closed.** If a record can't be decrypted or a key can't be unwrapped, error clearly;
   never fall back to plaintext.

---

## 4. Operating rules

### 4.1 Workflow

- Every unit of work maps to a feature ID from `PLAN.md` (`F-NNN`). If no entry exists, **add
  one to `PLAN.md` first**, then start.
- Branch `feat/F-031-quick-add` (or `fix/…`, `docs/…`). `main` stays deployable.
- Commits use **Conventional Commits** with the feature ref in the footer (`Refs: F-031`).
- Versioning is **SemVer**; pre-1.0 minor bumps may break (call breaks out in `CHANGELOG.md`).
- Write numbers **without thousands separators** (`65536`, `900`) in code, config, and docs.

### 4.2 Doc-update protocol (strict)

Docs are part of the change, not an afterthought. **A task is not done until the docs it
touches are reconciled in the same change.** Use this trigger table; it is exhaustive:

| When you… | You MUST update… |
| --- | --- |
| Add / re-scope / re-order / cut a planned feature | `PLAN.md`: backlog row or expanded spec (correct ID, status, phase, priority) |
| Move a feature's status (Planned → Building → Testing → Shipped) | `PLAN.md` status field |
| Ship a user-visible change | `CHANGELOG.md` `[Unreleased]` (+ ref the `F-NNN`) |
| Cut a release | `CHANGELOG.md` (version + date), mark `✅ Shipped (x.y.z)` in `PLAN.md`, bump version, tag |
| Change **how** a mechanism works | `ARCHITECTURE.md` |
| Make or reverse an architectural choice | New ADR in `DECISIONS.md` (append/supersede, never rewrite), link it from `PLAN.md` |
| Change security posture, threat model, or key handling | `SECURITY.md` (and almost always a new ADR) |
| Add a convention, naming rule, design token, or format | `STYLE.md` |
| Adopt a new engineering or UX principle | `BEST_PRACTICES.md` |
| Add or rename a config/env variable | `.env.example` (documented, no secret value) |
| Change the brand or visual identity | `BRAND_GUIDELINES.md` **and** `.html` together; reconcile app-facing tokens in `STYLE.md` |
| Change dev setup, test, or deploy steps | `CONTRIBUTING.md` |
| Add a build artifact, dependency dir, or secret-bearing path | `.gitignore` |

**Doc invariants (always true):**

- **Bump `**Last updated:**`** on every doc you edit.
- **`PLAN.md` §1 conventions are stable.** To change how the plan works, edit §1 first, then
  apply it everywhere. Feature IDs are **permanent**: never reused, never renumbered.
- **`DECISIONS.md` is append-only.** Never rewrite an accepted ADR; add a superseding one and
  mark the old one `Superseded by ADR-NNN`.
- **`CHANGELOG.md`** keeps one `[Unreleased]` at the top and follows Keep a Changelog + SemVer.
- **Token parity:** `STYLE.md` and `BRAND_GUIDELINES.*` must agree on shared colours/tokens. If
  one changes, reconcile the others in the same change.
- **No silent drift:** if code and a doc disagree, fix the doc in the same change, or stop and
  flag it explicitly.

### 4.3 Writing & voice

These rules apply to **all written output** in this project: docs, code comments, UI copy,
commit messages, and any text generated by an agent.

- **No em-dashes except where genuinely necessary.** An em-dash is a heavy pause that reads
  as American editorial style. Prefer a comma, a colon, a semicolon, or a new sentence instead.
  If an em-dash is truly the clearest option, one per sentence is the ceiling. Never use them
  decoratively or as a default connector.
- **Canadian English spelling.** Use "colour" not "color", "behaviour" not "behavior",
  "centre" not "center", "licence" (noun) / "license" (verb), "cheque" not "check" (finance).
  When in doubt, follow the *Canadian Oxford Dictionary*.
- **Sentence case everywhere.** Headings, buttons, labels, and table entries use sentence case.
  No Title Case.
- **Plain, active voice.** Short sentences. Name things by what users recognise, not by how the
  system is built. No jargon unless the audience is technical and the term earns its place.
- **Consistency within a flow.** A control name stays the same from the button through to the
  confirmation toast.

### 4.4 Definition of done: run before declaring any task complete

- [ ] Acceptance criteria in the feature's `PLAN.md` entry are met.
- [ ] §3 invariants are intact (re-check crypto/privacy paths).
- [ ] Tests pass; crypto round-trips and sync/offline edge paths covered.
- [ ] Every doc named by the §4.2 triggers is updated, with `Last updated` bumped.
- [ ] Cross-references are intact (new ADR linked from `PLAN.md`; shipped feature in **both**
      `PLAN.md` and `CHANGELOG.md`).
- [ ] No secrets, DB files, or key material added to the repo.

---

## 5. Commands

> Placeholders until Phase 1 lands; keep them in sync with `CONTRIBUTING.md` as they solidify.

```bash
python3 -m venv .venv && source .venv/bin/activate   # env
pip install -r requirements.txt                      # deps
cp .env.example .env                                 # config (fill in; never commit)
# init DB schema (script TBD)
# run dev server over HTTPS (Web Crypto needs a secure context; use a local TLS cert)
pytest                                               # tests
ruff check . && black --check . && isort --check .   # lint/format
# deploy: push → install deps → migrate → update env → `touch tmp/restart.txt` → smoke test
```

---

## 6. When unsure

- **Need a decision?** Don't guess. Add a `Proposed`/`Open` ADR in `DECISIONS.md` and ask.
- **Tempted to store something in plaintext for convenience?** Stop and re-read §3.
- **Don't invent** product capabilities, security guarantees, or hosting facts. If it isn't in
  the docs and you can't verify it, say so.
- **Prefer the smallest change** that satisfies the feature's acceptance criteria, plus its docs.
