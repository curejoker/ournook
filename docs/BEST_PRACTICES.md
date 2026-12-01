# Best Practices

The standards we hold ourselves to while building Hearth. These are *principles and rules of
thumb* (what to do and why). Mechanical conventions: formatting, naming, design tokens. These live in [`STYLE.md`](./STYLE.md).

- **Last updated:** 2026-06-12

---

## 1. Security & cryptography

- **Never roll your own crypto.** Use libsodium primitives and WebCrypto as designed; don't
  invent constructions or reuse nonces.
- **Keys are radioactive.** Never log, serialise, transmit, or persist unwrapped key material.
  Derive in memory, use, discard.
- **Separate authentication from encryption.** The server authenticates a derived hash, not
  anything that can decrypt data.
- **Treat all stored blobs as opaque and hostile.** Validate sizes and shapes; never `eval`
  or trust decrypted structure without checking it.
- **Fail closed.** If a key can't be unwrapped or a record can't be decrypted, show a clear
  error; never fall back to plaintext silently.
- **HTTPS or nothing.** All crypto and service-worker features require a secure context.
- **Secrets only in env vars.** Nothing sensitive in the repo, ever.

## 2. Backend & data

- **UUID primary keys.** IDs must leak nothing about content or sequence.
- **Soft-delete for syncable rows** (`deleted_at`) so deletions propagate like other changes.
- **Keep `position` and timestamps in plaintext, content encrypted.** Sort and diff on
  metadata; never require the server to read content.
- **SQLite discipline:** WAL mode, file outside the web root, app-user-only permissions,
  short-lived connections, parameterised queries always.
- **Idempotent writes.** Use client-assigned UUIDs so a retried request can't double-create.

## 3. Sync & offline

- **Local-first.** Write to the local store first, render immediately, sync in the background.
- **Optimistic with controlled rollback.** Assume success for low-risk actions; revert
  cleanly on failure. Do **not** be optimistic about irreversible/critical steps (e.g.
  household key sharing): wait for server confirmation.
- **Delta sync, not full refetch.** Pull only what changed since the last `updated_at`.
- **Queue + backoff.** Failed writes queue and retry with exponential backoff; only surface
  an error to the user after several attempts.
- **Make sync state visible.** Online/offline indicator and a per-item "pending" badge. In
  an encrypted app the other person can't see a change until it lands, so visibility prevents
  "did it save?" anxiety.
- **Cache ciphertext, not plaintext.** IndexedDB holds encrypted blobs; decrypt only in memory.

## 4. Frontend & UX (mobile-first)

These distil current mobile-UX guidance (sources in §8) into project rules.

- **Design for thumbs.** Put primary navigation and frequent actions in the bottom third of
  the screen. Avoid a top-right hamburger as the main nav on tall phones.
- **Touch targets ≥ 44px (aim 48px) with ~8px spacing.** Generous spacing reduces mis-taps.
- **No hover-dependent behaviour.** Everything must work by tap.
- **Destructive actions need friction.** Confirm deletes; place them outside the easiest
  thumb zone.
- **Drag-and-drop is never the only way to reorder.**
  - Use an explicit **drag handle**, not press-and-hold on the whole row.
  - Avoid vertical drag that fights the scroll gesture; consider an explicit "reorder mode."
  - Always provide an **arrow / move fallback**, full **keyboard** support (space to pick up,
    arrows to move, Esc to cancel), and **ARIA live** announcements for every state change.
  - Add a haptic "bump" on grab and a clear drop indicator.
- **Lean on familiar list patterns.** Swipe-to-check / swipe-to-delete, collapsible category
  groups, a persistent quick-add input, and add-from-history for recurring items.
- **Search is client-side** (over decrypted data) ; that is fine for a small dataset.

## 5. PWA

- **Installable means:** a Web App Manifest (name, icons, `start_url`, `display: standalone`),
  a registered service worker, and HTTPS.
- **Maskable icon.** Set `"purpose": "maskable"` and keep key content in the center 80% safe
  zone, or Android launchers letterbox it.
- **Respect safe areas.** Use `env(safe-area-inset-*)` so the bottom bar clears the home
  indicator/notch.
- **Custom offline page**, never the browser's error screen. Prefer full offline operation
  where feasible.
- **Plan for iOS install** (manual Add to Home Screen) with a one-time hint.
- **Support every input method**; use semantic HTML so accessibility comes for free.

## 6. Deployment & ops

- **One-command-ish deploys.** Document every manual cPanel step in `CONTRIBUTING.md` so it's
  reproducible.
- **Restart deliberately** (`touch tmp/restart.txt`) after dependency or code changes.
- **Back up the encrypted DB on a cron** with a WAL checkpoint; verify restores periodically.
- **Configure email deliverability** (SPF/DKIM/DMARC) before relying on invites.
- **Serve `.wasm` with the right MIME type**; ship CSP + SRI headers in production.

## 7. Testing & quality

- **Unit-test the crypto and sync logic first** : round-trip encrypt/decrypt, key wrap/unwrap,
  queue replay, idempotency, and LWW conflict resolution.
- **Test offline paths** with DevTools network throttling/offline.
- **Test on real devices**, especially passkey/PRF support and drag-and-drop feel; emulators
  lie about touch and biometrics.
- **Manually inspect the database** before each release to confirm content is ciphertext.

## 8. Sources / further reading

Mobile & touch UX
- Nielsen Norman Group and Material/Apple HIG on tap-target sizing and thumb zones.
- https://www.uxpin.com/studio/blog/responsive-design-touch-devices-key-considerations/
- https://parachutedesign.ca/blog/thumb-zone-ux/

Drag-and-drop & accessibility
- https://blog.logrocket.com/ux-design/drag-drop-ux-best-practices/
- https://smart-interface-design-patterns.com/articles/drag-and-drop-ux/
- https://subux.pro/guides/article/accessible-drag-and-drop

PWA
- https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Best_practices

Offline-first & optimistic UI
- https://rxdb.info/articles/optimistic-ui.html
- Local-first / sync-later and delta-sync patterns (queue, backoff, LWW).

List UI patterns
- https://www.eleken.co/blog-posts/list-ui-design
