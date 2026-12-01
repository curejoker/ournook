# PLAN.md

The living roadmap for Hearth. This document answers **what we are building and in what
order**. It is designed to be edited continuously as features are added, deferred, or
shipped, while keeping a stable structure so diffs stay clean.

- **Plan version:** 1.0
- **Last updated:** 2026-12-01
- **App version targeted by current phase:** all six phases have shipped (`0.6.0`).
  Remaining work is the planned backlog (F-024, F-025, F-086, F-087, F-094, F-107,
  F-109) and whatever comes next; see [`CHANGELOG.md`](./CHANGELOG.md).
- **Companion docs:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) (how), [`SECURITY.md`](./SECURITY.md) (guarantees), [`CHANGELOG.md`](./CHANGELOG.md) (what shipped), [`DECISIONS.md`](./DECISIONS.md) (why)

---

## 1. How to use this document

This section defines the conventions that keep the plan consistent. **Do not change the
structure ad hoc**: change Section 1 first, then apply it everywhere.

### 1.1 Feature IDs

Every feature gets a permanent ID: `F-NNN` (zero-padded, never reused, never renumbered).
IDs are assigned in order of creation, **not** priority or phase. When you add a feature,
take the next free number. Decisions get `ADR-NNN` and live in [`DECISIONS.md`](./DECISIONS.md).

### 1.2 Status lifecycle

A feature moves through exactly these states:

| Status | Meaning |
| --- | --- |
| `📋 Planned` | Agreed in scope, not started. |
| `🔨 Building` | Actively in development. |
| `🧪 Testing` | Code complete, under review/verification. |
| `✅ Shipped` | Released. **Must have a matching `CHANGELOG.md` entry and a version.** |
| `❄️ Deferred` | Out of scope for now, kept for later. |
| `🗑️ Cut` | Decided against. Keep the row with a one-line reason for the historical record. |

When a feature reaches `✅ Shipped`, record it in [`CHANGELOG.md`](./CHANGELOG.md) under the
release, set its status here with the version (e.g. `✅ Shipped (0.1.0)`), and leave it in
place. Shipped items older than two minor versions may be moved to Section 7 (Archive).

### 1.3 Priority

`P0` blocker / foundational · `P1` core · `P2` should-have · `P3` nice-to-have.

### 1.4 Phases

Phases are sequential milestones. Each has a single **goal** and explicit **exit criteria**.
A feature belongs to exactly one phase. See Section 3.

### 1.5 Adding a feature

1. Append a row to the relevant area table in Section 4 using the next `F-NNN`.
2. If it needs more than a row of detail, add an expanded entry in Section 5 using the
   template in 1.6.
3. If it introduces a real architectural choice, open an `ADR` in [`DECISIONS.md`](./DECISIONS.md)
   and link it.

### 1.6 Expanded feature template

```
### F-NNN: <short name>
- Status: 📋 Planned
- Priority: P1
- Phase: Phase 2
- Depends on: F-012, ADR-004
- Summary: <one or two sentences on what and why>
- Acceptance criteria:
  - [ ] <observable, testable outcome>
  - [ ] <observable, testable outcome>
- Notes: <risks, open questions, links>
```

---

## 2. Product overview

### 2.1 Vision

A calm, private place for the people who share a home to track what they need, what they own,
and what they share and owe, without a third party (including the host) being able to read it.

### 2.2 Users

- **Primary:** the members of one household (typically a handful: roommates or family),
  phone-first, occasional laptop use.
- Not built for large teams, public sharing, or commercial scale.

### 2.3 In scope

Households of a few people; multiple lists; items with quantity/notes/checked state, plus
per-item comments and member assignment; shared bills, expenses and settle-up, split by
percentage or by assignment; encrypted attachments (receipts, bill PDFs); shared chores
with rotation; household reference notes and contacts; scheduled automations you can also run
on demand; drag-and-drop ordering; shared end-to-end encryption; passkey + magic-link
sign-in; email invites; installable mobile PWA; offline-capable optimistic edits.

### 2.4 Non-goals (see also Section 6)

Real-time collaborative cursors; video and audio attachments (image and PDF attachments
*are* supported, see F-104 and ADR-017); server-side search; native app store apps;
multi-tenant SaaS features; analytics on user content (impossible by design); automatic
bank/transaction import (would expose financial data to the server or a third party,
breaking the privacy model).

---

## 3. Phases & roadmap

| Phase | Goal | Target version | Exit criteria |
| --- | --- | --- | --- |
| **Phase 0: Provision** | Hosting, domain, TLS, mail all working. | n/a | Subdomain live over HTTPS; Python app runs; test email delivered with SPF/DKIM/DMARC passing. |
| **Phase 1: Auth & crypto core** | A single user can register, unlock, and store encrypted lists/items. | `0.1.0` | Register/login with password bootstrap; libsodium key hierarchy; magic-link login; passkey enrol + unlock; encrypted item CRUD round-trips; server stores only ciphertext + references. |
| **Phase 2: Household sharing** | Multiple users share one encrypted household. | `0.2.0` | Email invite flow; household key sealed to each additional member; all members decrypt the same lists; LWW conflict handling. |
| **Phase 3: UX & PWA** | It feels like a native mobile app. | `0.3.0` | Installable PWA (maskable icon, standalone, offline page); drag-and-drop with arrow/reorder-mode fallback + ARIA; swipe actions; optimistic writes with sync badges; offline queue. |
| **Phase 4: Hardening & niceties** | Safe, recoverable, pleasant to live with. | `0.4.0`+ | Recovery key flow; encrypted DB backups via cron; generic notifications; categories/templates/recurring items; settings & device management. |
| **Phase 5: Shared finances & responsibilities** | Roommates split bills and expenses, settle up, and share the household load. | `0.5.0`+ | Record and split shared expenses; net balances ("who owes whom") computed client-side; settle-up; recurring bills with content-free due reminders; shared chores with rotation; reference notes & contacts. |
| **Phase 6: Automation & scheduling** | Routine work happens on its own, or on demand. | `0.6.0`+ | Define scheduled automations (recurring items/chores/bills, reminders) with a household timezone; the server fires content-free triggers on schedule while a client materializes the encrypted content; run any automation manually with "run now"; per-automation run history and pause. |

Phase 0 has no app version because it provisions infrastructure, not application code.

> **Phase 1 is complete.** `0.1.0` delivered the password-bootstrap E2EE core; `0.1.1` added
> magic-link login and passkey/WebAuthn-PRF sign-in and unlock, verified on a real
> PRF-capable device on 2026-06-12. Current work targets Phase 2 (household sharing).

---

## 4. Feature backlog

The working list, grouped by area. Quick index only; expand notable items in Section 5.

### 4.1 Auth & identity

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-001 | Password-bootstrap registration (Argon2id KDF, salt, params) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-002 | Derived auth hash separate from encryption key | P0 | 1 | ✅ Shipped (0.1.0) |
| F-003 | Session management (signed cookies, CSRF protection) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-004 | Magic-link login (single-use, short TTL, browser-bound, hashed at rest) | P1 | 1 | ✅ Shipped (0.1.1) |
| F-005 | Passkey enrolment (WebAuthn create, PRF-capable) | P1 | 1 | ✅ Shipped (0.1.1) |
| F-006 | Passkey unlock (one assertion = login + key unwrap via PRF) | P1 | 1 | ✅ Shipped (0.1.1) |
| F-007 | Per-device trust opt-in ("trust this device") | P2 | 1 | ✅ Shipped (0.1.1) |
| F-008 | Rate limiting on auth + invite endpoints | P1 | 1 | ✅ Shipped (0.1.0) |
| F-009 | Device/session management screen (list, label, revoke) | P2 | 4 | ✅ Shipped (0.4.0) |

### 4.2 Encryption & key management

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-010 | Per-user X25519 keypair; private key wrapped under master key | P0 | 1 | ✅ Shipped (0.1.0) |
| F-011 | Multi-wrap master key (`wrapped_keys`: password / prf / recovery) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-012 | Random household key; data encrypted with secretbox + per-item nonce | P0 | 1 | ✅ Shipped (0.1.0) |
| F-013 | Household key sealed to member public keys (`crypto_box_seal`) | P0 | 2 | ✅ Shipped (0.2.0) |
| F-014 | PRF-wrapped key bundle stored server-side (synced-passkey multi-device) | P1 | 1 | ✅ Shipped (0.1.1) |
| F-015 | Recovery key generation + recovery-wrapped master key | P1 | 4 | ✅ Shipped (0.4.0) |
| F-016 | Key-rotation path (re-wrap on password/recovery change) | P2 | 4 | ✅ Shipped (0.4.0) |

### 4.3 Household & sharing

> A household holds **multiple members**, not just two (see
> [ADR-013](./DECISIONS.md)); the household key is sealed once per member, and any existing
> member can admit a new one.

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-020 | Create household (owner generates household key) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-021 | Email invite (token link via SMTP), repeatable for more members | P1 | 2 | ✅ Shipped (0.2.0) |
| F-022 | Accept invite → upload public key → an existing member seals household key | P1 | 2 | ✅ Shipped (0.2.0) |
| F-023 | Member roles (owner/member) as non-sensitive metadata | P2 | 2 | ✅ Shipped (0.2.0) |
| F-024 | Encrypted member display names | P3 | 2 | 📋 Planned |
| F-025 | Remove member / revoke access (rotate key, re-seal to remaining members) | P2 | 4 | 📋 Planned |
| F-026 | Household roster: view members, roles, and pending invites | P2 | 2 | ✅ Shipped (0.2.0) |

### 4.4 Lists & items

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-030 | Multiple lists per household (encrypted meta: name/color/icon) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-031 | Item CRUD (encrypted payload: name, qty, notes, checked) | P0 | 1 | ✅ Shipped (0.1.0) |
| F-032 | Drag-and-drop reordering (position integers, server-side sortable) | P1 | 3 | ✅ Shipped (0.3.0) |
| F-033 | Arrow / reorder-mode fallback for DnD + ARIA announcements | P1 | 3 | ✅ Shipped (0.3.0) |
| F-034 | Swipe-to-check / swipe-to-delete on items | P2 | 3 | ✅ Shipped (0.3.0) |
| F-035 | Quick-add input (persistent, bottom-anchored) | P1 | 3 | ✅ Shipped (0.1.0) |
| F-036 | Collapsible category groups within a list | P2 | 4 | ✅ Shipped (0.4.0) |
| F-037 | Item history / add-from-history | P3 | 4 | ✅ Shipped (0.4.0) |
| F-038 | Templates & recurring items | P3 | 6 | ✅ Shipped (0.6.0) |
| F-039 | Client-side search/filter (over decrypted data) | P2 | 3 | ✅ Shipped (0.3.0) |
| F-095 | Item detail with an editable multi-line note | P2 | 4 | ✅ Shipped (0.4.0) |
| F-096 | Item comments (encrypted, attributed, timestamped thread) | P2 | 4 | ✅ Shipped (0.4.0) |
| F-097 | Assign an item to one or more members (encrypted assignee) | P2 | 4 | ✅ Shipped (0.4.0) |

### 4.5 Sync & offline

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-040 | Delta sync on `updated_at` (pull changes since last sync) | P1 | 2 | ✅ Shipped (0.1.0) |
| F-041 | Optimistic local writes with UUID assignment | P1 | 3 | ✅ Shipped (0.1.0) |
| F-042 | Last-write-wins conflict resolution | P1 | 2 | ✅ Shipped (0.2.0) |
| F-043 | Offline write queue + exponential backoff retry | P2 | 3 | ✅ Shipped (0.3.0) |
| F-044 | Sync-state indicators (online/offline, per-item "pending") | P1 | 3 | ✅ Shipped (0.1.0) |
| F-045 | Encrypted local cache (IndexedDB holds ciphertext, not plaintext) | P1 | 3 | ✅ Shipped (0.3.0) |

### 4.6 UI/UX & PWA

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-050 | Web app manifest (standalone, maskable icons, safe-area aware) | P1 | 3 | ✅ Shipped (0.1.0) |
| F-051 | Service worker + custom offline page | P1 | 3 | ✅ Shipped (0.1.0) |
| F-052 | Bottom-anchored navigation & primary actions (thumb zone) | P1 | 3 | ✅ Shipped (0.1.0) |
| F-053 | iOS "Add to Home Screen" hint | P3 | 3 | ✅ Shipped (0.3.0) |
| F-054 | Dark mode (first-class, not an afterthought) | P2 | 3 | ✅ Shipped (0.1.0) |
| F-055 | Design-token system (see `STYLE.md`) | P1 | 3 | ✅ Shipped (0.1.0) |
| F-056 | Accessibility pass (targets, contrast, keyboard, screen reader) | P1 | 3 | ✅ Shipped (0.3.0) |
| F-110 | Stocking-first onboarding tour (six steps, progress bar, skip/back/swipe; replay from More) | P2 | 3 | 🧪 Testing |
| F-111 | List sections show item counts and an open/closed chevron | P3 | 3 | 🧪 Testing |
| F-112 | Virtual shelves: home screen of shelves with plenty/low/out stock; low or out adds to the shopping list, buying restocks | P1 | 3 | 🧪 Testing |
| F-113 | Dev-only demo button: one tap signs in to a seeded demo household (never in production) | P3 | 3 | 🧪 Testing |
| F-114 | Click-through demo on GitHub Pages: the real client against an in-browser stand-in server, sample data only | P3 | 3 | 🧪 Testing |

### 4.7 Email & notifications

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-060 | SMTP send via subdomain mailbox (authenticated submission) | P1 | 0 | 📋 Planned |
| F-061 | SPF / DKIM / DMARC configured for deliverability | P1 | 0 | 📋 Planned |
| F-062 | Generic (content-free) notification emails | P3 | 6 | ✅ Shipped (0.6.0) |

### 4.8 Deployment & ops

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-070 | `passenger_wsgi.py` entry point + cPanel Python app config | P0 | 0 | ✅ Shipped (0.1.0) |
| F-071 | SQLite outside web root, WAL mode, correct permissions | P0 | 0 | ✅ Shipped (0.1.0) |
| F-072 | AutoSSL / Let's Encrypt on the subdomain (HTTPS mandatory) | P0 | 0 | 📋 Planned |
| F-073 | `.wasm` MIME type served correctly | P1 | 0 | ❄️ Deferred |
| F-074 | Secrets via environment variables (no secrets in repo) | P0 | 0 | ✅ Shipped (0.1.0) |
| F-075 | Cron: nightly encrypted DB backup + WAL checkpoint | P1 | 4 | ✅ Shipped (0.4.0) |
| F-076 | Cron: purge expired invites/magic tokens | P2 | 4 | ✅ Shipped (0.4.0) |
| F-077 | Content-Security-Policy + Subresource Integrity on app JS | P1 | 3 | ✅ Shipped (0.1.0) |

> **F-073 deferred:** the vendored libsodium sumo build embeds its WASM as base64 inside the
> JS bundle, so v0.1.0 serves no standalone `.wasm` file. The CSP allows `'wasm-unsafe-eval'`
> to compile it. Revisit only if a separate `.wasm` asset is reintroduced.

### 4.9 Bills & expenses

> Amounts and balances are **encrypted content**; the server cannot do money math. Splitting,
> "who owes whom," and summaries are computed **client-side** over decrypted records (see
> [ADR-015](./DECISIONS.md)). Who-paid / who-owes are member references (non-secret), the
> values are not.

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-078 | Shared expense entry (encrypted: amount, payer, date, description, category) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-079 | Expense splitting among selected members (equal / exact / percentage / by assignment) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-080 | Balances & "who owes whom" (net per member, computed client-side) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-081 | Settle up: record a payment that clears a balance; settlement history | P2 | 5 | ✅ Shipped (0.5.0) |
| F-082 | Recurring bills (rent/utilities/internet): amount, cadence, due day, responsible payer | P2 | 5 | ✅ Shipped (0.5.0) |
| F-083 | Bill instance status (per due date: unpaid/paid; per-member share paid) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-084 | Bill due reminders (content-free notification/email; builds on F-062) | P3 | 6 | ✅ Shipped (0.6.0) |
| F-085 | Expense categories (encrypted labels; client-side grouping) | P3 | 5 | ✅ Shipped (0.5.0) |
| F-086 | Spending summary per person & category for a period (client-side) | P3 | 5 | 📋 Planned |
| F-087 | Household currency setting (single currency for all amounts) | P3 | 5 | 📋 Planned |
| F-088 | Export expenses / settlement report (client-side CSV over decrypted data) | P3 | 5 | ✅ Shipped (0.5.0) |
| F-109 | Itemized split: assign a bill's line items to members (pairs with a receipt attachment) | P3 | 5 | 📋 Planned |

### 4.10 Chores & responsibilities

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-089 | Shared chores (encrypted title/notes) with optional assignee | P3 | 5 | ✅ Shipped (0.5.0) |
| F-090 | Recurring chores + rotation (whose turn; round-robin among members) | P3 | 5 | ✅ Shipped (0.5.0) |
| F-091 | Chore completion log / history | P3 | 5 | ✅ Shipped (0.5.0) |

### 4.11 Shared reference

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-092 | House notes / rules (shared encrypted notes) | P3 | 5 | ✅ Shipped (0.5.0) |
| F-093 | Shared contacts (landlord, utilities, services; encrypted) | P3 | 5 | ✅ Shipped (0.5.0) |
| F-094 | Shared calendar / events (rent due, guests, quiet hours; encrypted) | P3 | 5 | 📋 Planned |

### 4.12 Tasks, automation & scheduling

> The server's scheduler is **content-free**: it fires generic triggers and reminders on
> schedule (ADR-009, [ADR-016](./DECISIONS.md)) but cannot read an automation or create
> encrypted content. The actual content (this week's recurring items, chores, or a bill
> instance) is materialized by a client when it next comes online; "run now" is a client action.

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-098 | Automation rules engine (encrypted rule: what to do, on what schedule) | P2 | 6 | ✅ Shipped (0.6.0) |
| F-099 | Schedule definitions (daily/weekly/monthly cadence, time of day, household timezone) | P2 | 6 | ✅ Shipped (0.6.0) |
| F-100 | Server scheduler (cron) fires content-free triggers/reminders on schedule | P2 | 6 | ✅ Shipped (0.6.0) |
| F-101 | Client-side materialization of due automations (idempotent per occurrence) | P2 | 6 | ✅ Shipped (0.6.0) |
| F-102 | Manual trigger: run any automation now | P2 | 6 | ✅ Shipped (0.6.0) |
| F-103 | Automation run history (last/next run) + enable/pause | P3 | 6 | ✅ Shipped (0.6.0) |

### 4.13 Attachments

> Files are encrypted **on the device** before upload; the server stores ciphertext blobs
> outside the web root plus references, and never sees a filename, type, or pixel
> ([ADR-017](./DECISIONS.md)). Images and PDFs only; video and audio are out of scope (§6).

| ID | Feature | Pri | Phase | Status |
| --- | --- | --- | --- | --- |
| F-104 | Encrypted attachments (client-side streaming encryption; ciphertext stored outside web root) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-105 | Attach a receipt or bill PDF to an expense/bill (and files to items) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-106 | View / download an attachment (server streams ciphertext; client decrypts and renders) | P2 | 5 | ✅ Shipped (0.5.0) |
| F-107 | Encrypted image thumbnails + camera capture for receipts (PWA) | P3 | 5 | 📋 Planned |
| F-108 | Per-attachment size limit + per-household storage quota | P2 | 5 | ✅ Shipped (0.5.0) |

---

## 5. Expanded feature specs

Detailed entries for features that need more than a backlog row. Add new ones using the
template in Section 1.6.

### F-006: Passkey unlock (one ceremony = login + decrypt)
- Status: 📋 Planned
- Priority: P1
- Phase: Phase 1
- Depends on: F-005, F-011, F-014, ADR-005
- Summary: A single user-verifying WebAuthn assertion both authenticates the user to the
  server and returns the PRF secret that unwraps the master key, so trusted devices need
  neither a password nor a magic link day-to-day.
- Acceptance criteria:
  - [ ] `get()` assertion with `userVerification: "required"` and `prf.eval` returns a stable secret.
  - [ ] PRF secret → HKDF → AES-GCM key unwraps the server-stored key bundle.
  - [ ] Server verifies the assertion (py_webauthn) and issues a session.
  - [ ] Fresh/untrusted device with no synced passkey falls back to password (F-001).
- Notes: Verify PRF support on the actual phones. Never persist the PRF secret; derive and
  discard. See ADR-005.

### F-013: Household key sharing
- Status: ✅ Shipped (0.2.0)
- Priority: P0
- Phase: Phase 2
- Depends on: F-010, F-012, F-022
- Summary: Share the symmetric household key with a new member by sealing it to their X25519
  public key, so the server stores a wrapped copy it cannot open.
- Acceptance criteria:
  - [ ] An existing member's client seals the household key to the invitee's public key after they register.
  - [ ] Invitee unseals with their private key and decrypts existing household data.
  - [ ] Server only ever holds sealed (ciphertext) copies, one per member.
- Notes: Requires an existing member (not necessarily the owner) to be online once after the
  invitee registers. Households can grow beyond two members; see ADR-013. Document the
  "a member must be online to admit you" step in the invite UI.

### F-079: Expense splitting
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 5
- Depends on: F-078, ADR-015
- Summary: When recording a shared expense, divide it among the members it covers, so each
  person's share is captured alongside who actually paid.
- Acceptance criteria:
  - [ ] Split modes: equal (default), exact amounts, **percentage**, and **manual assignment**
        (set each member's portion directly); see also itemized split (F-109).
  - [ ] Equal and percentage splits handle rounding so the parts always sum to the total
        (no lost cents); percentages must total 100.
  - [ ] The split, payer, and amount live in the encrypted payload; only member references
        (who is involved) are stored as plaintext foreign keys.
  - [ ] Choosing which members an expense covers defaults to the whole household.
- Notes: Keep the data model simple: one expense row with an encrypted payload that includes
  the per-member breakdown, rather than a separate row per share.

### F-080: Balances ("who owes whom")
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 5
- Depends on: F-078, F-079, F-081, ADR-015
- Summary: Show each member their net position with every other member, computed in the
  browser from decrypted expenses and settlements. The server never sees an amount.
- Acceptance criteria:
  - [ ] Net balance per member pair = (their shares of what you paid) − (your shares of what
        they paid) − settlements, computed client-side.
  - [ ] Balances reconcile to zero across the household after a full settle-up.
  - [ ] A clear "you owe / you are owed" summary on the home screen.
  - [ ] Deleted/edited expenses recompute balances correctly (LWW per row, ADR-008).
- Notes: At household scale the full expense set is small enough to decrypt and sum on each
  view. No server-side aggregation is possible or attempted (ADR-015).

### F-082: Recurring bills
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 5
- Depends on: F-078, F-083
- Summary: Define the household's recurring bills (rent, hydro, water, internet, shared
  subscriptions) once, with an amount, cadence, due day, and which member fronts the payment,
  and generate a due instance each period that can be split and marked paid.
- Acceptance criteria:
  - [ ] Cadences: monthly (default), weekly, and custom interval; a due day of the month.
  - [ ] Each period produces a bill instance (F-083) that can be split (F-079) and settled.
  - [ ] The bill definition (name, amount, payee) is encrypted; the schedule fields needed to
        compute the next due date may be plaintext references if they reveal no content.
  - [ ] A content-free reminder can fire before the due date (F-084, ADR-009): "a bill is
        due," never the amount or name.
- Notes: Instance generation can run client-side on open, or via the existing cron for
  reminders. Keep amounts out of any server-sent message.

### F-096: Item comments
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 4
- Depends on: F-031, ADR-016
- Summary: A short, threaded discussion on any item ("get the unsalted kind", "I'll grab
  these on the way home"), so members can coordinate without a separate chat app.
- Acceptance criteria:
  - [ ] Each comment is its own encrypted row (text in the payload), attributed to a member
        and timestamped, so comments sync and merge independently (LWW per row).
  - [ ] The author is a member reference stored *inside* the encrypted payload; the server
        never learns who commented on which item (ADR-016).
  - [ ] Comments render newest-last with author name and relative time after decryption.
  - [ ] Deleting an item soft-deletes its comments.
- Notes: Lightweight, text only (no rich media; §6). A small "last activity" hint on the item
  row is a good follow-up.

### F-097: Assign an item to members
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 4
- Depends on: F-031, ADR-016
- Summary: Put a name (or a few) on an item so it is clear who is handling it, and filter to
  "assigned to me".
- Acceptance criteria:
  - [ ] One or more assignees stored *inside* the item's encrypted payload, so the server
        sees no item↔member link (ADR-016).
  - [ ] The item row shows assignee avatars; an "assigned to me" filter runs client-side over
        decrypted data.
  - [ ] Assignments survive edits and sync like any other content change (LWW).
- Notes: Shares the assignee model with chores (F-089). A content-free "you've been assigned
  something" reminder can ride on the automation engine (F-100).

### F-098: Automation rules engine
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 6
- Depends on: F-038, F-082, F-090, F-075, ADR-009, ADR-016
- Summary: One place to define routine actions that happen on a schedule (add the weekly
  staples to Groceries, create this week's chores, raise the rent bill on the 1st, remind us
  the bins go out tonight), with the option to run any of them on demand.
- Acceptance criteria:
  - [ ] An automation is an encrypted definition: what to do (template / items / chore / bill
        / reminder) and its schedule (F-099); the server stores only ciphertext plus a
        non-secret next-run timestamp.
  - [ ] The server scheduler (cron, F-100) fires on next-run with a content-free
        trigger/reminder and advances next-run; it never reads the definition or creates content.
  - [ ] When a client is online it materializes any due occurrences (F-101) **idempotently**:
        a stable per-occurrence UUID means a retried or missed run never double-creates.
  - [ ] **Run now** (F-102) executes an automation immediately from a client, independent of
        the schedule.
  - [ ] Automations can be paused/resumed and show last-run / next-run (F-103).
- Notes: Generalizes recurring items/templates (F-038), recurring bills (F-082), and recurring
  chores (F-090): each becomes an automation. Materializing content needs a client online at
  some point; acceptable at household scale and documented in ADR-016.

### F-104: Encrypted attachments
- Status: 📋 Planned
- Priority: P2
- Phase: Phase 5
- Depends on: F-012, ADR-004, ADR-017
- Summary: Attach a receipt photo or a bill PDF to an expense, bill, or item. The file is
  encrypted on the device before it ever leaves; the server stores only ciphertext and
  references and can read nothing about it.
- Acceptance criteria:
  - [ ] Files are encrypted client-side with libsodium `secretstream` (XChaCha20-Poly1305,
        chunked) under a per-file random key wrapped with the household key (ADR-017).
  - [ ] The server stores the ciphertext blob **outside the web root** plus a reference row
        (id, owner refs, encrypted filename + content-type, byte size, created_at); it never
        decrypts and serves only ciphertext (F-106).
  - [ ] Only images (JPEG/PNG/WebP/HEIC) and PDFs are accepted; size-limited per file and
        bounded by a per-household quota (F-108).
  - [ ] Crypto round-trips (encrypt/decrypt, key wrap/unwrap) are unit tested before ship
        (a crypto change, so SECURITY.md is updated and ADR-017 governs it).
  - [ ] Removing the parent (expense/item) soft-deletes its attachments; the ciphertext blob
        is purged on a later sweep.
- Notes: Stream rather than buffer whole files in memory on mobile. Encrypted thumbnails
  (F-107) keep list views cheap. Video and audio are out of scope (§6, size on shared hosting).

---

## 6. Out of scope / explicitly deferred

| Item | Decision | Status |
| --- | --- | --- |
| Server-side full-text search | Impossible under E2EE; search stays client-side (F-039). | 🗑️ Cut |
| CRDT-based merge | Overkill at household scale; LWW is sufficient (F-042). | ❄️ Deferred |
| Real-time presence/cursors | Not needed for a household tracker. | ❄️ Deferred |
| Native app-store apps | PWA covers the use case. | 🗑️ Cut |
| Storing email as plaintext-free blind index | Breaks invite deliverability; accept email as the one stored identifier (see ADR-007). | 🗑️ Cut |
| Automatic bank / transaction import (Plaid etc.) | Would expose financial data to the server or a third party, breaking E2EE. Expenses are entered by hand. | 🗑️ Cut |
| Server-side spending analytics / reporting | Impossible under E2EE; summaries are computed client-side (F-086, ADR-015). | 🗑️ Cut |
| Server-side automation that creates content | Impossible under E2EE; the server schedules and reminds, but encrypted content is materialized by a client (F-101, ADR-016). | 🗑️ Cut |
| Video / audio attachments | Out of scope: large media is a poor fit for shared hosting and E2EE streaming. Attachments are images and PDFs (F-104, ADR-017). | 🗑️ Cut |

---

## 7. Archive (shipped, older than two minor versions)

_Nothing shipped yet._

---

## 8. Plan revision history

| Date | Plan ver. | Change |
| --- | --- | --- |
| 2026-06-12 | 1.0 | Initial plan: conventions, phases 0–4, seeded backlog F-001…F-077. |
| 2026-06-12 | 1.0 | Generalize household from two members to many (ADR-013); add F-026 roster; reword Phase 2, F-013, F-021, F-022, F-025. |
| 2026-06-12 | 1.0 | Ship `0.1.0` password-bootstrap core: mark F-001..F-003, F-008, F-010..F-012, F-020, F-030, F-031, F-040, F-041, F-044, F-050..F-052, F-054, F-055, F-070, F-071, F-074, F-077 shipped; defer F-073 (ADR-014). |
| 2026-06-12 | 1.0 | Add Phase 5 (shared finances & responsibilities) and F-078..F-094 (bills, expenses, settle-up, chores, reference); add ADR-015; expand vision/scope. |
| 2026-06-12 | 1.0 | `0.1.1`: ship magic-link login (F-004); add passkey/WebAuthn-PRF (F-005, F-006, F-007, F-014) in 🧪 Testing pending real-device verification. |
| 2026-06-12 | 1.0 | Add item detail/note, comments and assignment (F-095–F-097); add Phase 6 automation & scheduling with manual run-now (F-098–F-103); add ADR-016. |
| 2026-06-12 | 1.0 | Add encrypted attachments (F-104–F-108, area 4.13) and itemized split (F-109); extend F-079 with percentage + by-assignment; add ADR-017 (reverses the no-attachments non-goal). |
| 2026-06-12 | 1.0 | Phase 1 complete: passkeys verified on a real device; F-005, F-006, F-007, F-014 marked ✅ Shipped (0.1.1). |
| 2026-06-12 | 1.0 | `0.2.0` ships Phase 2 household sharing: F-013, F-021, F-022, F-023, F-026, F-042 shipped. F-024 stays planned. |
| 2026-06-12 | 1.0 | `0.3.0` ships Phase 3 UX & PWA: F-032, F-033, F-034, F-039, F-043, F-045, F-053, F-056 shipped (F-035 was already live in 0.1.0); ADR-018. |
| 2026-06-12 | 1.0 | `0.4.0` ships Phase 4: F-009, F-015, F-016, F-036, F-037, F-075, F-076, F-095, F-096, F-097 shipped. F-038 and F-062 move to Phase 6 (the automation engine generalizes them); F-024 and F-025 remain planned. |
| 2026-06-12 | 1.0 | `0.5.0` ships Phase 5 with the mockup-parity UI (tab bar, heroes, brand faces): F-078–F-083, F-085, F-088–F-093, F-104–F-106, F-108 shipped. F-084 moves to Phase 6; F-086, F-087, F-094, F-107, F-109 remain planned. |
| 2026-06-12 | 1.0 | `0.6.0` ships Phase 6: F-038, F-062, F-084, F-098–F-103 shipped. All six phases complete; open backlog: F-024, F-025, F-086, F-087, F-094, F-107, F-109. |
| 2026-12-01 | 1.0 | Add F-110 (stocking-first onboarding tour) and F-111 (section counts) in 🧪 Testing. Interaction patterns only; the brand and tokens are unchanged. |
| 2026-12-01 | 1.0 | Add F-112 (virtual shelves, now the home screen and the product's main focus) and F-113 (dev-only demo household button) in 🧪 Testing. No schema or server-visible changes for shelves. |
| 2026-12-01 | 1.0 | Add F-114 (GitHub Pages click-through demo) in 🧪 Testing. The real app and server are unchanged; the demo lives in a generated root `index.html`. |
