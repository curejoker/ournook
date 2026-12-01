# Architecture

How Hearth works. For *what* we're building see [`PLAN.md`](./PLAN.md); for the security
rationale see [`SECURITY.md`](./SECURITY.md); for the reasoning behind specific choices see
[`DECISIONS.md`](./DECISIONS.md).

- **Last updated:** 2026-12-01 (virtual shelves ride on lists/items, §4; Pages demo, §6)

---

## 1. System overview

```
┌──────────────────────────────┐         HTTPS          ┌──────────────────────────────┐
│         Browser (PWA)        │  ───────────────────▶  │   Flask app (Passenger/WSGI) │
│                              │                        │                              │
│  • UI: Alpine.js + Sortable  │   ciphertext + refs    │  • Auth / sessions / CSRF    │
│  • Crypto: libsodium.js      │  ◀───────────────────  │  • REST endpoints (JSON)     │
│  • WebCrypto (PRF wrap)      │                        │  • WebAuthn verify (py_webauthn)│
│  • Service worker + IndexedDB│                        │  • SMTP send (invites)       │
│    (encrypted cache)         │                        │                              │
└──────────────────────────────┘                        └──────────────┬───────────────┘
        ▲  decrypt & render locally                                     │
        │                                                               ▼
   user's key material                                      ┌────────────────────────┐
   (never leaves browser)                                   │ SQLite (WAL)           │
                                                            │ outside web root       │
                                                            │ ciphertext + internal  │
                                                            │ references only        │
                                                            └────────────────────────┘
```

The defining property: **the server renders nothing it can read.** It stores and serves
ciphertext blobs plus non-sensitive references; the browser decrypts and renders. This is
why the frontend is client-rendered rather than server-templated.

---

## 2. Components

| Component | Technology | Responsibility |
| --- | --- | --- |
| App server | Flask on Phusion Passenger (WSGI) | HTTP API, auth, sessions, WebAuthn verification, SMTP dispatch. |
| Database | SQLite (WAL mode), outside web root | Persist ciphertext + references. |
| Frontend | Alpine.js (reactivity), SortableJS (drag), libsodium.js + WebCrypto (crypto) | Render UI, perform all encryption/decryption, manage local cache. |
| PWA shell | Web App Manifest + service worker | Installability, offline page, asset caching. |
| Email | cPanel subdomain mailbox over authenticated SMTP | Invites and generic notifications. |

---

## 3. Cryptographic design

### 3.1 Key hierarchy

```
password ──Argon2id(salt)──▶ root key (browser-only, never transmitted)
                                  │
                                  ├─ crypto_kdf "nookwrap" ─▶ wrap key   (wraps the master key)
                                  └─ crypto_kdf "nookauth" ─▶ auth key   (the server's verifier)

master key (random 32 bytes, generated at registration; NOT derived from the password)
   wraps the user X25519 private key
   stored on the server WRAPPED under each unlock secret:
     wrapped_keys[password]  = secretbox(master key, wrap key)
     wrapped_keys[prf:<cred>]= AES-GCM(master key, HKDF(passkey PRF secret))   ← per passkey (F-014)
     wrapped_keys[recovery]  = secretbox(master key, KDF(recovery key))        ← Phase 4

user X25519 keypair
   public key   → stored plaintext (it is public)
   private key  → wrapped under master key, stored as ciphertext

household key (random 32 bytes, symmetric)
   encrypts all list/item payloads:  secretbox(payload, household key, nonce)
   shared by sealing to each member:  crypto_box_seal(household key, member public key)
```

Deriving the master key randomly (rather than from the password) is what makes "one key,
many unlocks" work: adding a passkey or recovery wrap re-wraps the same master key without
re-encrypting any content. The **auth key** is a separate KDF subkey, so the verifier the
server checks (it stores `sha256(auth key)`) can never decrypt anything (§3.3).

The unifying idea is **"one key, many unlocks"**: the master key can be recovered by any of
its wrapped copies (password, a device passkey, or the recovery key). Adding a device adds a
wrapped copy; it never re-encrypts the data itself.

### 3.2 Algorithms

| Purpose | Primitive | Library |
| --- | --- | --- |
| Password KDF | Argon2id | libsodium `crypto_pwhash` |
| Data encryption | XSalsa20-Poly1305 | libsodium `secretbox` |
| Key sharing | X25519 sealed box | libsodium `crypto_box_seal` |
| Passkey-PRF wrap | HKDF → AES-GCM | WebCrypto `SubtleCrypto` |
| Auth verifier | derived hash (HKDF from master key, distinct context) | WebCrypto + server-side hash |

### 3.3 Authentication vs. encryption

These are deliberately separate. The server authenticates a **derived auth hash** (not the
password, not any encryption key). The encryption keys are derived and used entirely in the
browser. A magic link or passkey assertion can therefore establish a session without ever
giving the server anything that can decrypt data.

Sessions use Flask's signed cookie (`Secure` + `HttpOnly` + `SameSite=Lax`). State-changing
requests carry a CSRF token via a double-submit cookie (`nook_csrf`, echoed in the
`X-Nook-CSRF` header). Neither the session nor the CSRF token can decrypt content.

### 3.4 Unlock flows

- **Password bootstrap (any device, first time):** password → master key → unwrap private
  key → (in a household) unseal household key → decrypt.
- **Passkey unlock (trusted device):** one WebAuthn `get()` assertion authenticates *and*
  returns the PRF secret → unwrap server-stored bundle → decrypt. No password typed.
- **Magic link:** establishes a session for bootstrap/fallback; the user still supplies an
  unlock secret (passphrase or passkey) to decrypt.

### 3.4a Recovery and password change

The recovery key (F-015) is generated in the browser, shown once, and never transmitted;
the server stores only `secretbox(master key, KDF(recovery key))` as another `wrapped_keys`
row. Recovery unlock = magic-link session + recovery key → unwrap master → set a new
password. A password change (F-016) replaces only the password wrap and the auth verifier:
the master key never changes, so no content is re-encrypted and passkey wraps stay valid
(ADR-006, "one key, many unlocks").

### 3.5 Joining a household (invite → admission)

1. An active member sends an invite; the server emails a single-use, expiring, content-free
   link and stores only the token's hash (F-021).
2. The invitee registers through the link: a normal account (own keypair, multi-wrap master
   key) but **no household key**; they join as a `pending` member (F-022).
3. Any active member "lets them in": that member's device unseals its own household key and
   re-seals it to the newcomer's public key (`crypto_box_seal`); the server stores the sealed
   copy and flips the membership to `active` (F-013).
4. The pending member's client polls its bundle; when the sealed key appears it unseals with
   the in-memory private key and finishes unlock. The server never saw the household key.

Schema migrations apply automatically at startup, in filename order, tracked in
`schema_migrations` (`app/db.py`).

---

## 4. Data model

All sensitive fields are ciphertext blobs. Everything else is an internal reference.
UUIDs are used for primary keys so IDs leak nothing.

### `users`
`id` · `email` · `auth_hash` · `kdf_salt` · `kdf_params` · `public_key` · `created_at`
> `email` is the one stored identifier (needed for login + invites (see ADR-007)).
> `public_key` is plaintext by definition. `wrapped_private_key` lives in `wrapped_keys`.

### `wrapped_keys`
`id` · `user_id` · `method` (`password`|`prf`|`recovery`) · `credential_id` (nullable) ·
`wrapped_master_key` · `wrapped_private_key` · `wrap_params` (iv/nonce/kdf) · `created_at`

### `webauthn_credentials`
`id` · `user_id` · `credential_id` · `public_key` · `sign_count` · `transports` ·
`prf_salt` · `device_label` · `created_at` · `last_used_at`

### `magic_tokens`
`id` · `user_id` (nullable for invites) · `token_hash` · `browser_binding` · `purpose`
(`login`|`invite`) · `expires_at` · `used_at`

### `households`
`id` · `created_at`
> No plaintext name. Household metadata is encrypted per member or stored as an encrypted blob.

### `household_members`
`household_id` · `user_id` · `role` (`owner`|`member`) · `status` (`active`|`pending`) ·
`wrapped_household_key` (sealed to this member; NULL while pending) ·
`encrypted_display_name` (nullable) · `joined_at`

### `invites`
`id` · `household_id` · `email` (delivery + match target, plaintext PII per ADR-007) ·
`token_hash` (raw token never stored) · `invited_by` · `expires_at` · `used_at` · `created_at`

### `comments`
`id` · `item_id` · `encrypted_payload` (author + text + timestamp ciphertext; the author is
a member reference kept *inside* the ciphertext, ADR-016) · `nonce` · `created_at` ·
`updated_at` · `deleted_at`

### `lists`
`id` · `household_id` · `position` (int) · `encrypted_meta` (name/color/icon) · `nonce` ·
`updated_at` · `deleted_at` (soft delete for sync)

### `items`
`id` · `list_id` · `position` (int) · `encrypted_payload` (name/qty/notes/checked) ·
`nonce` · `created_at` · `updated_at` · `deleted_at`

**Virtual shelves (F-112)** need no new tables. A shelf is a `lists` row whose decrypted
meta has `kind: "shelf"`; a shelf item carries `stock` (`plenty`/`low`/`out`) in its
encrypted payload. When an item goes low or out, the client adds a shopping-list item whose
payload holds `from_shelf` (the shelf item's id) and `category` (the shelf's name); ticking
that item off restocks the shelf. All of this is inside ciphertext, so the server cannot
tell a shelf from a shopping list or see stock levels.

### `money` · `chores` · `reference`
`id` · `household_id` · `encrypted_payload` · `nonce` · `created_at` · `updated_at` ·
`deleted_at`
> One shape, three collections (Phase 5). The row *type* (expense, settlement, bill,
> bill_instance, chore, chore_done, note, contact) lives inside the ciphertext, so the
> server cannot tell an expense from a note. Splits, balances, rotation, and summaries are
> computed client-side (ADR-015, ADR-016). Recurring-bill instances use deterministic ids
> (hash of bill id + period) so every member's client materializes the same row and the
> idempotent create dedupes.

### `automations`
`id` · `household_id` · `encrypted_payload` (the rule: name, action, anchor) · `nonce` ·
`interval_seconds` · `next_run` · `last_run` · `enabled` · `remind` · timestamps
> Schedule mechanics are plaintext references (they reveal that "something happens
> weekly", never what; ADR-016). The cron (`scripts/cron_scheduler.py`) fires content-free
> reminders and advances `next_run`; due occurrences are materialized client-side under
> deterministic per-occurrence ids, so exactly one copy is created household-wide.

### `attachments`
`id` · `household_id` · `parent_type`/`parent_id` (references) · `encrypted_meta`
(filename/type/per-file key/stream header, household-encrypted) · `nonce` · `size_bytes`
(ciphertext size; the one plaintext fact, needed for quotas) · `uploaded` · timestamps
> The ciphertext blob itself lives on disk OUTSIDE the web root (`ATTACHMENTS_PATH`).
> Files are encrypted on-device with `crypto_secretstream` (XChaCha20-Poly1305, 64 KiB
> chunks) under a per-file random key wrapped by the household key (ADR-017). Upload is
> two-step (meta row with declared size → raw blob, size-verified); download streams the
> ciphertext back verbatim and the client decrypts, failing closed on any tampered chunk.

> **Why `position` and `updated_at` are plaintext:** they are not personal information.
> Integers and timestamps let the server sort (for drag-and-drop) and compute deltas (for
> sync) without ever reading content.

---

## 5. Sync model

- **Delta sync:** clients pull rows where `updated_at` > last successful sync. Cheap and
  sufficient at household scale (see [ADR-013](./DECISIONS.md)).
- **Optimistic writes:** the client assigns a UUID, writes locally, renders immediately,
  and queues the change. Server references reconcile on sync.
- **Conflict resolution:** last-write-wins by `updated_at` at row granularity. Soft deletes
  (`deleted_at`) so deletions sync like any other change.
- **Offline:** writes queue in IndexedDB (as ciphertext) and flush on reconnect with
  exponential backoff (1s doubling to a 60s cap; `static/js/store.js`). Replay order is
  FIFO and idempotent via client-assigned UUIDs; a 4xx response drops the entry so a
  permanently rejected write cannot wedge the queue. The UI shows online/offline state and
  per-item "pending" badges.
- **Local cache:** IndexedDB stores **ciphertext** server rows; the app renders from cache
  immediately after unlock, then delta-syncs (`lastSync` watermark). The cache is cleared on
  sign-out; keys exist only in memory after unlock.

---

## 6. Deployment topology

- Subdomain (`app.yourdomain.com`) → cPanel **Setup Python App** (Passenger), app root
  **outside** `public_html`.
- Entry point `passenger_wsgi.py`; dependencies in a Passenger-managed virtualenv.
- SQLite at e.g. `~/appdata/hearth.db` (non-web-accessible), WAL mode, app-user writable.
- **AutoSSL / Let's Encrypt** on the subdomain; HTTPS is mandatory (Web Crypto requires a
  secure context, and service workers require HTTPS).
- Static assets served as first-party files. libsodium (sumo build) is **vendored** at
  `static/js/vendor/sodium.js` and pinned with Subresource Integrity; it embeds its WASM as
  base64, so v0.1.0 serves no standalone `.wasm` file (F-073 deferred). The CSP allows
  `'wasm-unsafe-eval'` for the WASM compile.
- Secrets supplied as **environment variables** (see [`.env.example`](../.env.example)).

**GitHub Pages demo (F-114).** Separately from the real deployment, GitHub Pages serves the
generated root `index.html` as a static click-through demo. It runs the unmodified client,
crypto included, against `static/js/demo-server.js`: a fetch interceptor that mirrors the
`/api` and `/auth` JSON contract and keeps ciphertext rows in the visitor's `localStorage`.
The demo account's password is public, so demo data is not private by design. The Flask app
never loads the stand-in (`tests/test_demo_build.py`), and the client only enters demo mode
when it is present (`globalThis.NOOK_DEMO`).
- Local dev: `python run_dev.py` serves over `http://localhost` (a secure context, so Web
  Crypto and service workers work without a TLS cert); production runs via `passenger_wsgi.py`.
- Cron jobs: nightly encrypted DB backup (with WAL checkpoint) and expired-token purge.
- Email: subdomain mailbox; authenticated SMTP submission (465/SSL or 587/STARTTLS) with
  SPF/DKIM/DMARC configured.

---

## 7. Known architectural limits

- **Web-delivered E2EE trusts code delivery.** A compromised server could serve malicious
  JavaScript. Mitigated with CSP + Subresource Integrity, but not eliminated. See
  [`SECURITY.md`](./SECURITY.md) §3.
- **Email is stored.** It is the single piece of plaintext PII the server holds (ADR-007).
- **No server-side search or content features**: by design; the server cannot read content.
