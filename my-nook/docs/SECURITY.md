# Security

Hearth's security model, what it does and does not protect, and the operational rules that
keep those guarantees true. Read alongside [`ARCHITECTURE.md`](./ARCHITECTURE.md) (the
mechanisms) and [`DECISIONS.md`](./DECISIONS.md) (the trade-offs).

- **Last updated:** 2026-06-12

---

## 1. Security goals

1. The host (and anyone who reads the database or backups at rest) sees **only ciphertext
   and internal references** for personal and household content.
2. Encryption keys are **derived and used in the browser** and never transmitted in a form
   the server can use to decrypt.
3. Members of a household can share encrypted data without the server ever holding the
   household key in the clear.
4. Convenient day-to-day access (passkeys, magic links) does **not** weaken goal 1.

---

## 2. What is and isn't protected

### Protected (stored encrypted, server-blind)
- List names, item names, quantities, notes, checked state.
- Bill and expense details: amounts, descriptions, categories, splits, and the computed
  "who owes whom" balances (the amounts are encrypted; who-paid/who-owes are member
  references, see ADR-015). Chore details and shared reference notes/contacts likewise.
- Item comments and assignments, and automation/schedule definitions. The author of a comment
  and the assignee of an item are member references kept *inside* the ciphertext, so the
  server learns no item↔member link (ADR-016); scheduler triggers and reminders are content-free.
- File attachments (receipt photos, bill PDFs). Each file is encrypted on the device with
  `crypto_secretstream` under a per-file key wrapped by the household key; the server stores
  ciphertext outside the web root plus references, with the filename and content-type also
  encrypted (only the byte size is a non-secret reference). See ADR-017.
- Household metadata and member display names.
- All of the above in database backups (they are encrypted too).

### Stored as references (not secret)
- UUIDs, foreign keys, `position` integers, `created_at` / `updated_at` timestamps,
  encryption metadata (salts, nonces, wrapped keys), WebAuthn public keys and counters,
  attachment byte sizes, and automation schedule mechanics (interval, next/last run,
  enabled): the server may know that "something happens weekly", never what (ADR-016).

### Stored in plaintext (accepted exposure)
- **Email address**: required for login and invite delivery (ADR-007). This is the one
  piece of personal information the server holds in the clear.
- Membership structure (who is in which household, and roles).

### Not protected against
- **A malicious or compromised server serving tampered JavaScript** (see §3).
- A compromised end-user device (if the device is owned by an attacker, its cached/in-memory
  keys are exposed once unlocked).
- A user who loses **all** unlock secrets (see §6) (this is a feature, not a bug).

---

## 3. Threat model

| Threat | Mitigation | Residual risk |
| --- | --- | --- |
| Host reads the database / backups | All content encrypted client-side; backups are ciphertext. | Email + membership structure visible. |
| Network interception | HTTPS everywhere (mandatory); secure-context-only crypto. | None significant if TLS is sound. |
| Stolen magic link (inbox access) | Single-use, short TTL, browser-bound, hashed at rest; link grants a session but **no key** unless the device is already trusted. | Attacker sees ciphertext only. |
| Stolen session cookie | CSRF protection, secure/HttpOnly/SameSite cookies; session ≠ decryption. | Attacker sees ciphertext only. |
| Server serves malicious JS | CSP, Subresource Integrity, minimal third-party code, pinned asset hashes. | **Web-delivered E2EE fundamentally trusts code delivery.** Document this honestly to users. |
| Brute-force on password | Argon2id with strong params; rate limiting; derived auth hash. | Weak user passwords remain weak. |
| Replay / token probing | Hashed tokens, expiry, rate limiting, generic error responses. | Low. |
| Synced-passkey account compromise (iCloud/Google) | Out of our control; documented as part of the trust boundary. | Whoever controls the synced passkey + biometric can unlock. |

> **The honest caveat.** Because the browser receives its crypto code from the server on
> each load, a server that is actively hostile *while you use it* could exfiltrate keys.
> Hearth protects strongly against snooping at rest and casual host inspection; it does not
> make the running server untrusted. Self-hosting on a host you trust (and TLS + SRI) is the
> intended posture.

---

## 4. Key management rules

- **Never log, transmit, or persist** the master key, any unwrapped private key, the
  household key, or a PRF secret. Derive, use in memory, discard.
- The PRF secret is re-derived per unlock via a user-verifying assertion; it is never stored.
- Store the master key only as wrapped copies (`wrapped_keys`), one per unlock method.
- `userVerification: "required"` on all WebAuthn ceremonies, so PRF only releases after the
  biometric/PIN.
- Public keys and WebAuthn credential public keys are the only key material that may be
  stored or transmitted in the clear.

---

## 5. Application security rules

- HTTPS only; no mixed content (it also breaks service-worker registration).
- CSRF tokens on all state-changing requests; cookies `Secure` + `HttpOnly` + `SameSite`.
- Rate-limit auth, magic-link, invite, and WebAuthn endpoints.
- Validate and size-limit all inputs server-side; treat every blob as opaque and untrusted.
- Generic error messages on auth endpoints (don't reveal whether an email exists).
- Content-Security-Policy that forbids inline script except where hashed; Subresource
  Integrity on first-party and any third-party scripts.
- Secrets via environment variables only; never commit `.env`, the SQLite file, or backups.

---

## 6. Recovery

- The **recovery key** is a high-entropy value generated at registration that also wraps the
  master key. It is the escape hatch if a user forgets their password on an untrusted device.
- Losing **every** unlock secret (password, all passkeys, recovery key) means the data is
  unrecoverable; that is the point of zero-knowledge. The UI must make this consequence
  explicit and prompt the user to save the recovery key.
- In a household, a remaining member can re-share the household key to a member who reset
  their account, restoring access to shared content (but not that member's personal-only data).

---

## 7. Pre-release security checklist

- [ ] All content fields confirmed ciphertext in the database (manual DB inspection).
- [ ] No key material in logs, error messages, or network payloads.
- [ ] HTTPS enforced; HSTS set; no mixed content.
- [ ] CSRF, rate limiting, secure cookies in place.
- [ ] CSP + SRI deployed; third-party script surface minimised.
- [ ] WebAuthn ceremonies require user verification.
- [ ] Recovery flow tested end-to-end, including the "lost everything" messaging.
- [ ] Backups verified to be encrypted and restorable.

---

## 8. Reporting

This is a small personal project. If you (a roommate or anyone given access) find a security
issue, raise it directly with the maintainer rather than filing it publicly.
