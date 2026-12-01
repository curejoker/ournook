# Decision Log (ADRs)

Architecture Decision Records for Hearth. Each captures a meaningful choice, the context,
and its consequences, so future-us remembers *why*. Append new ADRs; never rewrite history:
supersede instead.

- **Last updated:** 2026-06-12 (ADR-018 added: vanilla JS stays; SortableJS for drag)

**Status values:** `Accepted` · `Superseded by ADR-NNN` · `Proposed` · `Open`
**Template:**

```
## ADR-NNN: <title>
- Status: Accepted (2026-06-12)
- Context: <forces and constraints>
- Decision: <what we chose>
- Consequences: <results, trade-offs, follow-ups>
```

---

## ADR-001: Flask on Passenger (WSGI)
- Status: Accepted (2026-06-12)
- Context: WHC shared cPanel hosting runs Phusion Passenger, which is WSGI-first. Need a
  lightweight, well-supported framework.
- Decision: Use Flask with a `passenger_wsgi.py` entry point.
- Consequences: Avoid ASGI frameworks (FastAPI) which are unreliable on shared cPanel.
  Background work goes through cron, not long-running processes.

## ADR-002: SQLite (WAL) over MySQL
- Status: Accepted (2026-06-12)
- Context: Two users, low concurrency, want simplicity and easy encrypted backups.
- Decision: SQLite in WAL mode, file outside the web root.
- Consequences: No DB server to manage; file-level backups. Acceptable for this scale; revisit
  only if usage grows well beyond a household.

## ADR-003: Client-rendered frontend (Alpine.js + SortableJS)
- Status: Accepted (2026-06-12)
- Context: The server cannot read content, so it cannot template it. Need drag-and-drop that
  works on touch, with no heavy build pipeline on shared hosting.
- Decision: Lightweight client-rendered UI; Alpine.js for reactivity, SortableJS for drag.
- Consequences: All rendering happens after client-side decryption. No SSR. Build step
  optional; assets can be uploaded directly.

## ADR-004: libsodium.js as the crypto core
- Status: Accepted (2026-06-12)
- Context: Need Argon2id, symmetric encryption, and public-key sharing in the browser, ideally
  from one audited library.
- Decision: Use libsodium.js (`crypto_pwhash`, `secretbox`, `crypto_box_seal`); use WebCrypto
  (HKDF/AES-GCM) only for the passkey-PRF wrapping layer.
- Consequences: One WASM dependency to load (serve `.wasm` correctly). Argon2id available
  natively rather than settling for PBKDF2.

## ADR-005: Passkey (WebAuthn PRF) for trusted-device unlock
- Status: Accepted (2026-06-12)
- Context: Want password-free daily unlock on phones without weakening zero-knowledge.
- Decision: Use the WebAuthn PRF extension; one user-verifying assertion both logs in and
  returns a secret that unwraps the master key. Password remains the bootstrap and recovery
  path.
- Consequences: Depends on PRF support on the actual devices (verify). Requires a passphrase
  fallback. `userVerification: "required"` always.

## ADR-006: "One key, many unlocks" (multi-wrap master key)
- Status: Accepted (2026-06-12)
- Context: Need several ways to unlock (password, per-device passkey, recovery) without
  re-encrypting all data each time.
- Decision: Store the master key as multiple wrapped copies in `wrapped_keys`, one per unlock
  secret. Adding a device adds a wrapped copy.
- Consequences: Clean key-rotation and device-management story. The PRF-wrapped copy is stored
  server-side to enable synced-passkey multi-device unlock (still ciphertext to the server).

## ADR-007: Email stored in plaintext
- Status: Accepted (2026-06-12)
- Context: Login identifier and invite delivery both require the email address. A blind-index
  hash would break the ability to send invites.
- Decision: Accept email as the single piece of plaintext PII the server stores.
- Consequences: Documented in `SECURITY.md`. Everything else about a user/household stays
  encrypted or reference-only.

## ADR-008: Last-write-wins conflict resolution
- Status: Accepted (2026-06-12)
- Context: Two users may edit while offline. CRDTs add significant complexity.
- Decision: Row-level last-write-wins by `updated_at`, with soft deletes.
- Consequences: Simple and adequate for two roommates. Rare lost edits are acceptable; revisit
  only if multi-person editing grows.

## ADR-009: Content-free notification emails
- Status: Accepted (2026-06-12)
- Context: The server cannot decrypt content, so it cannot describe what changed.
- Decision: Server-sent emails (invites, notifications) carry tokens and generic text only.
- Consequences: Notifications say "there's an update," never item details. Acceptable.

## ADR-013: Households of more than two members
- Status: Accepted (2026-06-12)
- Context: The product was originally framed around exactly two roommates, but real
  households (roommates, families) are often larger. The crypto and data model already
  generalize: the household key is sealed once per member with `crypto_box_seal` (ADR-004),
  membership is a join table, and sync is row-level last-write-wins (ADR-008). Nothing in the
  key model assumes a count of two.
- Decision: Support a household of **multiple members**, designed for small (single-digit)
  membership rather than teams or SaaS scale. No hard-coded limit of two: membership is a set,
  the household key is sealed per member, and any existing member (not only the owner) can
  admit a new one.
- Consequences:
  - Member removal (F-025) must **rotate** the household key and re-seal it to each remaining
    member, so a removed member's sealed copy is useless going forward.
  - A roster view (F-026) is added so members can see who belongs and which invites are pending.
  - Concurrent-editor pressure on last-write-wins (ADR-008) rises modestly; still acceptable at
    household scale. Revisit only if editing conflicts become common.
  - SQLite/WAL (ADR-002) remains appropriate at this scale; this ADR does not supersede it.
  - No change to the security goals or guarantees in `SECURITY.md`, which are already
    member-plural ("members of a household share encrypted data").

## ADR-014: v0.1.0 ships framework-free; Alpine.js + SortableJS arrive with drag
- Status: Accepted (2026-06-12)
- Context: ADR-003 chose Alpine.js (reactivity) and SortableJS (drag) for the client. The
  v0.1.0 surface (auth, lists, encrypted item CRUD, sync) is small and has no drag-and-drop
  yet (that is F-032, Phase 3). Pulling in two libraries now would add third-party code to
  the served-code trust boundary (SECURITY.md §3) for no present benefit.
- Decision: Ship v0.1.0 in dependency-free vanilla ES modules. The only vendored client
  dependency is libsodium (the crypto core, ADR-004), pinned with Subresource Integrity.
  Adopt Alpine.js and SortableJS when Phase 3 introduces drag-and-drop and richer reactivity.
- Consequences: Smallest possible third-party surface and a strict CSP (no inline script;
  `'wasm-unsafe-eval'` only, for the WASM compile). Does not supersede ADR-003: that stack is
  still the intended end-state. If hand-rolled DOM updates start to strain before Phase 3,
  revisit early. README/ARCHITECTURE/STYLE still describe the eventual Alpine + Sortable UI.

## ADR-015: Encrypted expense amounts; balances computed client-side
- Status: Accepted (2026-06-12)
- Context: Phase 5 adds shared bills and expenses (F-078..F-088): amounts, payers, splits,
  and "who owes whom." Under the E2EE model (CLAUDE.md §3) the server stores only ciphertext,
  so it cannot sum amounts, split a bill, or compute balances. This is the same boundary that
  made search client-side.
- Decision: Store each expense and settlement as an **encrypted payload** (amount, currency,
  per-member split, description, category, date). The members an expense involves (who paid,
  who owes) are stored as **plaintext member references** like any membership structure; the
  monetary values are not. Clients decrypt the household's records and compute net balances,
  summaries, and exports **locally**. The household uses a single currency (an encrypted
  setting, F-087); no foreign-exchange handling.
- Consequences:
  - Balance math, period summaries, and CSV export are client-side, like search. Fine at
    household scale (a few people, modest record counts).
  - Server-sent bill reminders stay content-free (ADR-009): "a bill is due," never an amount.
  - No server-side reporting, analytics, or bank/transaction import is possible or attempted;
    both are cut in PLAN.md §6.
  - Last-write-wins (ADR-008) applies to expense rows like any other; concurrent edits to the
    same expense are rare and acceptable. A deleted or edited expense recomputes balances.
  - `SECURITY.md` §2 lists bill/expense data among protected (encrypted) content.

## ADR-016: Item collaboration and scheduled automation under E2EE
- Status: Accepted (2026-06-12)
- Context: New collaboration features (item comments F-096, item assignment F-097) and a
  scheduling/automation engine with manual run-now (F-098..F-103) all run into the same wall:
  the server stores only ciphertext and cannot read content or create it. We need a consistent
  way to make these private and still useful.
- Decision:
  - **Comments and assignment are encrypted content.** A comment is its own encrypted row
    (text in the payload) and an assignee is stored *inside* the item's encrypted payload. The
    author and assignee are member references kept **inside the ciphertext**, so the server
    never learns who commented on or is assigned to which item (no plaintext item↔member link).
  - **The scheduler is content-free.** An automation is an encrypted definition (what to do +
    schedule) plus a single non-secret `next_run` timestamp. The server's cron (F-100) fires a
    generic trigger/reminder at `next_run` ("a scheduled task is due") and advances `next_run`;
    it never reads the definition and never creates content.
  - **Content is materialized by a client.** When a client is next online it generates any due
    occurrences (recurring items/chores/bill instances) and encrypts them, keyed by a stable
    per-occurrence UUID so a missed or retried run cannot double-create. **Run now** (F-102) is
    the same client action, fired on demand instead of on schedule.
- Consequences:
  - Scheduling that produces content needs a client online at some point; acceptable at
    household scale and made visible (last-run / next-run, F-103). Reminders stay content-free
    (ADR-009), and there is no server-side automation of content (cut in PLAN.md §6).
  - Comments and assignments sync row-by-row with last-write-wins (ADR-008) like other content.
  - Extends, and does not supersede, ADR-015 (encrypt the sensitive values; member references
    only where the server genuinely needs them, which here is nowhere).
  - `SECURITY.md` §2 lists comments, assignments, and automation definitions as protected.

## ADR-017: Encrypted file attachments (reverses the no-attachments non-goal)
- Status: Accepted (2026-06-12)
- Context: PLAN.md originally listed rich-media attachments as a non-goal, to keep the server
  content-free and the footprint small. But attaching a receipt photo or a bill PDF to an
  expense is a core household-finance need (F-104, F-105). We can support file attachments
  without weakening E2EE, so we reverse that non-goal for images and PDFs.
- Decision:
  - Support **encrypted file attachments**, images (JPEG/PNG/WebP/HEIC) and PDFs only. Video
    and audio stay out of scope (size on shared hosting; PLAN.md §6).
  - Files are encrypted **on the device** with libsodium `crypto_secretstream`
    (XChaCha20-Poly1305, chunked) under a **per-file random key**, which is itself wrapped
    with the household key. A file can therefore be shared to the household without
    re-encryption, and the per-file key never reaches the server.
  - The server stores the **ciphertext blob outside the web root** (filesystem, with the DB
    holding a reference row: id, owner refs, encrypted filename + content-type, byte size,
    timestamps). It serves ciphertext on request and never decrypts. The filename and type
    are encrypted; only the byte size is a non-secret reference.
  - Limits: a per-file size cap and a per-household storage quota (F-108); encrypted
    thumbnails for image previews (F-107).
- Consequences:
  - This is a **crypto change**: it adds the `secretstream` primitive, so it ships with
    encrypt/decrypt and key wrap/unwrap round-trip tests and a `SECURITY.md` update (a new
    `MAX_ATTACHMENT_BYTES` / storage-path / quota set lands in `.env.example` at build time).
  - Blob storage and bandwidth are bounded by the quota; encrypted blobs are backed up like
    the database (already ciphertext). Soft-deleting a parent soft-deletes attachments; blobs
    are purged on a later sweep.
  - Supersedes the relevant part of the §2.4 non-goal; extends, and does not supersede,
    ADR-004 (libsodium as the crypto core).
- Builds on: ADR-004 (libsodium); the household key (F-012) wraps the per-file keys, the
  same pattern that protects all other content.

## ADR-018: Vanilla JS stays; SortableJS adopted for drag only
- Status: Accepted (2026-06-12)
- Context: ADR-003 planned Alpine.js + SortableJS; ADR-014 shipped v0.1.0 framework-free and
  said to adopt them when Phase 3 introduced drag and richer reactivity. Phase 3 arrived: the
  hand-rolled rendering is still small, predictable, and CSP-friendly, and the only genuine
  gap was touch drag-and-drop.
- Decision: Adopt **SortableJS** (vendored, SRI-pinned, like libsodium) for drag-and-drop.
  Do **not** adopt Alpine.js; the UI stays vanilla ES modules until hand-rolled DOM updates
  demonstrably strain (partially supersedes ADR-003 on the Alpine point).
- Consequences: One new vendored dependency instead of two; the third-party surface stays
  minimal (SECURITY.md §3). Reorder works without drag too: an explicit reorder mode with
  arrow buttons and ARIA live announcements (F-033), so SortableJS is an enhancement, not a
  requirement.

---

## Open decisions

| ID | Question | Notes |
| --- | --- | --- |
| ADR-010 | License? | Personal project; choose before any public sharing. |
| ADR-011 | Argon2id parameters (memory/ops/parallelism) for mobile devices? | Balance security vs. phone CPU; benchmark on the actual phones. |
| ADR-012 | Push notifications via the service worker, or email only? | Push needs VAPID + content-free payloads; may not be worth it for two users. |
