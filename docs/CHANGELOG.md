# Changelog

All notable changes to Hearth are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Conventions

- **One entry per user-visible change**, written for a human reading later, not a commit log.
- Group entries under: `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, `Security`.
- Reference the plan feature ID where relevant, e.g. `(F-031)`.
- When a [`PLAN.md`](./PLAN.md) feature ships, add it here **and** mark it `✅ Shipped (x.y.z)` in the plan.
- Pre-1.0: minor version bumps may include breaking changes; call them out under `Changed`.
- Keep `[Unreleased]` at the top; on release, rename it to the version with a date and start a fresh `[Unreleased]`.

---

## [Unreleased]

### Added
- A click-through demo for GitHub Pages: open the site, take the tour, tap Get started and
  land in a stocked demo household with no sign-in. It runs the real app against a stand-in
  server inside the browser, keeps changes in that browser only, and has a "Reset the demo"
  option on More. Email sign-in links and passkeys are off in the demo (F-114).
- Virtual shelves, now the home screen: keep track of what's in the pantry, fridge, freezer,
  bathroom and anywhere else, with a Plenty, Low or Out level on every item. Marking an
  item low or out adds it to the shopping list, grouped by shelf; ticking it off there puts
  it back to Plenty. New households get one-tap starter shelves (F-112).
- A dev-only "Open the demo household" button on the welcome, sign-in and unlock screens.
  One tap signs in to a demo account full of stocked shelves. It needs both a non-production
  app and `DEV_DEMO_BUTTON` (set by `run_dev.py`), so it never appears on the live site
  (F-113).
- A six-step onboarding tour for first-time visitors that leads with keeping the home
  stocked (shelves, low items going straight onto the list, shopping together, recurring
  staples), then splitting costs, then privacy. It has a progress bar, back, skip and swipe, ends on sign-up or sign-in, and can
  be replayed any time from More → Take the tour (F-110).
- List sections show how many items they hold, e.g. "Produce (4)", with a chevron that
  shows whether the section is open (F-111).

### Changed
- The sign-in tagline now leads with stocking: "Keep your home stocked, together." The empty
  list message follows the brand voice: "Nothing here yet. Add the first thing you need."

### Fixed
- On the More tab, menu cards no longer overflow the right edge on phones.
- Item comments put the author and date on their own line instead of running into the
  comment text.
- Automations keep their name at full width; Run now, Pause and Delete sit on a row below.
- Chores: the Done button no longer stretches across the row and squeezes the chore name
  into a single letter's width (the same fix applies to Record payment). Your-turn cards
  read "Weekly" instead of "Every weekly".
- The iOS install hint no longer covers the sign-in buttons; it sits at the bottom of the
  screen until you are in the app.
- Toasts float above the quick-add bar instead of covering it.
- Two inline `style` attributes were blocked by the Content Security Policy (and logged
  errors); they are now stylesheet classes.
- Text links are cobalt, as the brand guidelines specify; persimmon link text on chalk was
  below WCAG AA contrast (2.84:1).
- The service worker cache is bumped so installed copies pick up the new shell.

---

## [0.6.2] — 2026-06-12

### Added
- `scripts/send_test_email.py`: a deployment smoke test that sends one content-free test
  message with the app's SMTP settings and reports the exact failure when something is
  wrong (F-060).

### Fixed
- Email sending is hardened for real servers: a 10-second socket timeout means a wedged
  SMTP server can no longer hang the magic-link or invite request handlers, and AUTH is
  only attempted when `SMTP_USERNAME` is set (no-auth relays work; empty AUTH no longer
  fails). Applies to the app sender and the cron scheduler alike.
- `DEPLOYMENT.md` email section was stale ("not used yet"); it now documents the real
  setup, deliverability steps, and the test script. Delivery paths (magic link over SMTPS,
  invite over STARTTLS, cron nudges, failure resilience, content-free bodies) are covered
  by a dedicated test suite against a captured transport.

---

## [0.6.1] — 2026-06-12

### Changed
- **Relative sizing throughout** for mobile (tested at iPhone 14's 390pt and down to
  320pt): spacing, type, radius, and control tokens moved from px to rem so the whole UI
  scales with the user's text-size setting; titles and page gutters are fluid (`clamp()`);
  breakpoints are em-based; full-height views use dynamic viewport units (`100dvh`). Only
  hairlines, shadows, and blur stay px by design (STYLE.md §8.2–8.3).

### Fixed
- Horizontal overflow on narrow phones at large text sizes: flex inputs and tab-bar items
  can now shrink below their intrinsic width.

---

## [0.6.0] — 2026-06-12

Routine work happens on its own, or on demand.

### Added
- **Automations** (F-098, F-099): define a rule once ("add these items to this list",
  "remind us by email") on a daily/weekly/fortnightly/monthly cadence. The rule itself is
  ciphertext; the server sees only the cadence and the next-run watermark (ADR-016).
- **Cron scheduler** (F-100): `scripts/cron_scheduler.py` fires due automations,
  optionally emailing every member a **content-free** nudge (F-062, F-084; ADR-009:
  "something on your household's schedule is due", never what), then advances `next_run`
  by whole intervals so an outage cannot cause a reminder burst.
- **Client-side materialization** (F-101): due occurrences are created by whichever
  member's device opens first, under deterministic per-occurrence ids, so the work happens
  exactly once no matter how many devices sync. Recurring item templates (F-038) ride this.
- **Run now** (F-102): any automation can be triggered manually, independent of its
  schedule.
- **Run history and pause** (F-103): last/next run shown per automation; pause and resume
  without deleting.
- **Liquid-glass UI refresh**: app surfaces became a translucent glass material (backdrop
  blur, hairline borders, specular top highlights) over an ambient brand tint, with a
  redesigned Lists tab: grouped glass cards, arch category headers, capsule search and
  quick-add, springy checks, and a quiet dismiss control. Honours
  `prefers-reduced-transparency` (solid fallback) and `prefers-reduced-motion`.

### Security
- The server can schedule but never create: automation payloads are opaque, reminder
  emails are content-free, and materialization happens only on unlocked member devices.

---

## [0.5.0] — 2026-06-12

The shared-responsibility release: money, chores, house knowledge, and receipts, in the
app the mockup promised.

### Added
- **The mockup-parity shell**: a floating four-tab bar (Lists, Money, Chores, More),
  arch-top gradient heroes, member avatars and the household label in the app bar, eyebrow
  section markers with the arch, category squares, chips, and the brand faces (Bricolage
  Grotesque and Hanken Grotesk, self-hosted under the first-party CSP).
- **Shared expenses** (F-078): amount, payer, participants, category, and date, encrypted
  client-side; integer-cents math throughout.
- **Splitting** (F-079): equally, exact amounts, or percentages, with rounding that always
  sums to the total; per-member inputs appear as you pick participants.
- **Balances and settle-up** (F-080, F-081): pairwise "who owes whom" computed in the
  browser (the server cannot add two amounts, ADR-015), a balance hero, and recorded
  settlement payments.
- **Recurring bills** (F-082, F-083): amount, due day, who fronts it; each month's
  instance materializes client-side with a deterministic id so every member's app agrees,
  and "mark paid" splits it with the household as a real expense.
- **Chores with rotation** (F-089, F-090, F-091): round-robin turns, a "your turn" hero,
  and a recently-done log.
- **House notes & contacts** (F-092, F-093): shared encrypted notes and a contact list.
- **Encrypted attachments** (F-104, F-105, F-106, F-108; ADR-017): attach a receipt or
  bill PDF to an expense. Files encrypt on-device with `crypto_secretstream` in 64 KiB
  chunks under a per-file key wrapped by the household key; the server stores ciphertext
  blobs outside the web root, enforces a 10 MB per-file cap and a per-household quota, and
  never sees a filename, type, or pixel.
- **CSV export** (F-088): expenses and settlements, generated client-side.

### Security
- Attachment decryption fails closed: a tampered ciphertext chunk aborts the download
  (libsodium's secretstream reports tampering by return value, which the client now treats
  as fatal; covered by a dedicated round-trip + tamper test).
- The money/chores/reference tables store payloads whose *type* is itself inside the
  ciphertext: the server cannot tell an expense from a note (stricter than ADR-015 required).

---

## [0.4.0] — 2026-06-12

Safe, recoverable, and better at the details: recovery keys, item collaboration, crons.

### Added
- **Recovery key** (F-015): generate a high-entropy recovery key, shown once and never
  stored; it wraps the same master key, so losing the password no longer means losing data.
  Unlock with it from the lock screen, then set a new password.
- **Change password** (F-016): re-wraps the master key under the new password and swaps the
  auth verifier; no content is re-encrypted and passkeys keep working (ADR-006).
- **Passkey management** (F-009): list enrolled passkeys with labels and last-used dates,
  and revoke any of them, in a new Security screen. (Sessions are stateless signed cookies,
  so credential management is the device-management surface.)
- **Item detail** (F-095): every item opens into a detail screen with a multi-line note.
- **Comments** (F-096): an encrypted, attributed, timestamped thread per item; the author
  reference lives inside the ciphertext, so the server never learns who wrote where (ADR-016).
- **Assignment** (F-097): assign an item to one or more members (kept inside the encrypted
  payload); assignees show on the list row.
- **Collapsible categories** (F-036) and **add-from-history** suggestions (F-037).
- **Cron scripts** (F-075, F-076): `scripts/backup_db.py` (WAL checkpoint + dated encrypted
  backup + retention pruning) and `scripts/purge_expired.py` (dead magic tokens and
  invites); cron lines documented in `DEPLOYMENT.md`.

### Changed
- Templates/recurring items (F-038) and generic notification emails (F-062) move to
  Phase 6, where the automation engine generalizes them.

### Security
- Recovery enrolment and password change are pure key-wrap operations: the master key,
  household key, and every content row are untouched, and the recovery key never leaves
  the device (the server stores only its wrapped copy).

---

## [0.3.0] — 2026-06-12

It feels like a native app now: reorder by touch, work offline, search instantly.

### Added
- **Drag-and-drop reordering** (F-032): drag items by the six-dot handle (SortableJS,
  vendored and SRI-pinned; ADR-018). Position changes persist via new reorder endpoints.
- **Reorder mode** (F-033): an explicit mode with arrow buttons, full keyboard support, and
  ARIA live announcements, so reordering never requires drag.
- **Swipe actions** (F-034): swipe right to check, swipe left to delete (with confirm);
  vertical scrolling always wins.
- **Client-side search** (F-039): filter the current list over decrypted data.
- **Offline queue** (F-043): writes made offline are queued (ciphertext only) in IndexedDB
  and replayed with exponential backoff when the connection returns; permanently rejected
  writes are dropped so the queue cannot wedge.
- **Encrypted local cache** (F-045): the app renders instantly from cached ciphertext rows
  after unlock, then delta-syncs; the cache is cleared on sign-out.
- **iOS install hint** (F-053) and an accessibility pass (F-056): labelled icon controls,
  44px+ targets, screen-reader announcements for state changes.

### Changed
- Sync indicator now also reflects queued offline changes, not just connectivity.

### Security
- The offline cache and queue hold ciphertext and references only, never plaintext or key
  material; everything still decrypts in memory after unlock (BEST_PRACTICES §3).

---

## [0.2.0] — 2026-06-12

Household sharing: the household is no longer a party of one.

### Added
- **Email invites** (F-021): any member can invite someone by email; the link is single-use,
  expiring, and content-free. Open invites are listed and can be revoked.
- **Join via invite** (F-022): the invitee registers through the invite link and joins as a
  *pending* member with their public key. No household key exists for them yet.
- **Admission** (F-013, F-022): a current member taps "Let them in"; their device seals the
  household key to the newcomer's public key (`crypto_box_seal`) and the server stores only
  that sealed copy. The pending member's app completes unlock the moment admission lands.
- **Household roster** (F-026): members with roles (owner/member, F-023), pending members
  awaiting admission, and open invites, in a new Household screen.
- **Migration runner**: schema migrations now apply automatically in order and are tracked
  in `schema_migrations`; existing 0.1.x databases upgrade in place.

### Changed
- Registration with an invite token joins the existing household instead of founding a new
  one; the unlock bundle now carries the membership status.
- Last-write-wins conflict handling (F-042) is confirmed as the row-level merge rule.

### Security
- The server brokers membership but never holds the household key in the clear; pending
  members hold only their own keypair until an existing member admits them from a trusted
  device (ADR-013).

---

## [0.1.1] — 2026-06-12

Two more ways to sign in, both preserving zero-knowledge.

### Added
- **Magic-link login** (F-004): request a single-use, short-lived, browser-bound sign-in
  link by email. It establishes a session only; you still unlock with your password or
  passkey, so the link never grants the ability to decrypt. The email is content-free (ADR-009).
- **Passkey sign-in and unlock** (F-005, F-006, F-007, F-014): enrol a passkey on a trusted
  device; one WebAuthn assertion both signs you in and releases the PRF secret that unwraps
  your keys, so no password is typed day to day. The master key is wrapped under each
  passkey's PRF-derived key and stored as ciphertext. _Experimental: verify on a real device
  with a PRF-capable authenticator before relying on it (BEST_PRACTICES §7)._

### Changed
- The unlock bundle now carries every wrap a user has (password plus one per passkey), so a
  device can offer whichever unlock method it holds.

### Security
- Magic-link tokens are single-use, short-lived, hashed at rest, and bound to the requesting
  browser; a leaked link is useless elsewhere and grants no decryption.
- The passkey PRF secret is produced by the authenticator and never reaches the server; only
  public credential data and a non-secret per-credential salt are stored.

### Fixed
- Pin the vendored libsodium build as binary (`.gitattributes`) so line-ending normalization
  can no longer change its bytes and break its Subresource Integrity hash.

---

## [0.1.0] — 2026-06-12

The first usable release: a private, end-to-end-encrypted household tracker you can register
for, unlock with a password, and use to keep encrypted lists and items. The server stores
only ciphertext and references.

### Added
- Password-bootstrap registration and login: Argon2id runs in the browser; the server only
  ever sees a derived auth verifier, never the password or any decryption key (F-001, F-002).
- Client key hierarchy: random master key wraps the user's X25519 private key; a random
  household key (sealed to the member's public key) encrypts all content with per-item nonces
  (F-010, F-011, F-012).
- Create a household on registration; create and rename multiple lists; add, check, edit and
  delete items, all encrypted client-side (F-020, F-030, F-031).
- Delta sync on `updated_at` with optimistic local writes (client-assigned UUIDs) and
  online/offline plus per-item "pending" indicators (F-040, F-041, F-044).
- Installable PWA: web manifest with a maskable icon, a service worker with a custom offline
  page, bottom-anchored quick-add, first-class dark mode, and the design-token system
  (F-050, F-051, F-052, F-054, F-055).
- Deployment entry point (`passenger_wsgi.py`), SQLite in WAL mode outside the web root, a
  local dev server (`run_dev.py`), and configuration entirely from environment variables
  (F-070, F-071, F-074).

### Security
- The server stores only ciphertext and internal references; verified by tests and manual DB
  inspection (no plaintext content; email is the one stored identifier, per ADR-007).
- CSRF protection (double-submit cookie), secure/HttpOnly/SameSite session cookies, a strict
  Content-Security-Policy, HSTS in production, and Subresource Integrity on the vendored
  libsodium build (F-003, F-077).
- Basic in-memory rate limiting on auth endpoints (F-008).
- Fail-closed unlock: a wrong password cannot decrypt and never falls back to plaintext.

### Notes
- v0.1.0 ships framework-free vanilla JS; Alpine.js and SortableJS arrive with Phase 3
  drag-and-drop (see ADR-014). Passkeys and magic links are deferred to a 0.1.x follow-up.

---

## [0.0.0] — 2026-06-12

### Added
- Project documentation set: `README`, `PLAN`, `CHANGELOG`, `ARCHITECTURE`, `SECURITY`,
  `BEST_PRACTICES`, `STYLE`, `DECISIONS`, `CONTRIBUTING`, `.env.example`, `.gitignore`.

[Unreleased]: https://github.com/patrick-mikk/nook/compare/v0.6.2...HEAD
[0.6.2]: https://github.com/patrick-mikk/nook/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/patrick-mikk/nook/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/patrick-mikk/nook/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/patrick-mikk/nook/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/patrick-mikk/nook/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/patrick-mikk/nook/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/patrick-mikk/nook/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/patrick-mikk/nook/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/patrick-mikk/nook/compare/v0.0.0...v0.1.0
[0.0.0]: https://github.com/patrick-mikk/nook/releases/tag/v0.0.0
