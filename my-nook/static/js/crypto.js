/* crypto.js: the ONLY module that touches raw key bytes (STYLE.md §3, SECURITY.md §4).
   libsodium.js (sumo): Argon2id (crypto_pwhash), secretbox, crypto_box_seal, crypto_kdf.
   WebCrypto:           HKDF + AES-GCM for the passkey-PRF wrap layer (ADR-005).
   NEVER log, transmit, or persist unwrapped key material. Derive in memory, use, discard.

   Key hierarchy (ARCHITECTURE.md §3.1, validated by tests/crypto_roundtrip.mjs):
     rootKey   = Argon2id(password, salt)
     wrapKey   = KDF(rootKey, 1, "nookwrap")   wraps the master key (password method)
     authKey   = KDF(rootKey, 2, "nookauth")   the server's auth verifier (no decrypt power)
     masterKey = random; wraps the user's X25519 private key (one canonical wrapping)
     household = random secretbox key; sealed to each member's public key; encrypts content
   A passkey adds another wrap of the SAME master key, derived from the authenticator's PRF
   secret (HKDF -> AES-GCM); the private key is never re-wrapped. */

const sodium = window.sodium;
const webcrypto = globalThis.crypto;

const KDF_CONTEXT_WRAP = "nookwrap"; // 8 bytes, required by crypto_kdf
const KDF_CONTEXT_AUTH = "nookauth";
const KDF_CONTEXT_RCVR = "nookrcvr";
const ARGON2_OPS = 3;
const ARGON2_MEM = 67108864; // 64 MiB; see .env.example ARGON2_* and ADR-011
const PRF_INFO = "nook-prf-aes-v1";

// In-memory only. Never serialised, never put in localStorage (STYLE.md §3).
let _session = null; // { masterKey, householdKey, keypair }
let _pendingRoot = null; // rootKey held transiently between deriveAuthKey and unlock

function _b64() {
  return sodium.base64_variants.URLSAFE_NO_PADDING;
}
const enc = (b64) => sodium.from_base64(b64, _b64());
const dec = (bytes) => sodium.to_base64(bytes, _b64());
const utf8 = (s) => sodium.from_string(s);
const fromUtf8 = (b) => sodium.to_string(b);

export async function ready() {
  await sodium.ready;
}

function _deriveRoot(password, saltB64) {
  return sodium.crypto_pwhash(
    32,
    password,
    enc(saltB64),
    ARGON2_OPS,
    ARGON2_MEM,
    sodium.crypto_pwhash_ALG_ARGON2ID13
  );
}

/* Recover the private key (and the household key when one is sealed to us) from the master
   key, and arm the session. Shared by every unlock path (password, passkey). A pending
   member (invited, not yet admitted) has no sealed household key yet; the session is armed
   without it and adoptHousehold() completes the unlock once admission lands. Anything else
   that fails throws (fail closed). */
function _finishUnlock(bundle, masterKey) {
  const pw = bundle.wraps && bundle.wraps.password;
  if (!pw) throw new Error("no_private_key_wrap");
  const privateKey = sodium.crypto_secretbox_open_easy(
    enc(pw.wrapped_private_key),
    enc(pw.pk_nonce),
    masterKey
  );
  const publicKey = enc(bundle.public_key);
  let householdKey = null;
  const sealed = bundle.household && bundle.household.sealed_household_key;
  if (sealed) {
    householdKey = sodium.crypto_box_seal_open(enc(sealed), publicKey, privateKey);
  }
  _session = { masterKey, householdKey, keypair: { publicKey, privateKey } };
}

/* Build everything for a brand-new account. Returns the registration request body (all
   ciphertext / public values) and primes the in-memory session so the user is unlocked.
   With an invite the household key is NOT generated: the invitee joins pending and an
   existing member seals the household key to their public key on admission (F-022). */
export function createAccount(email, password, inviteToken = null) {
  const salt = sodium.randombytes_buf(sodium.crypto_pwhash_SALTBYTES);
  const saltB64 = dec(salt);
  const rootKey = _deriveRoot(password, saltB64);
  const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, KDF_CONTEXT_WRAP, rootKey);
  const authKey = sodium.crypto_kdf_derive_from_key(32, 2, KDF_CONTEXT_AUTH, rootKey);

  const masterKey = sodium.randombytes_buf(32);
  const mkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const wrappedMaster = sodium.crypto_secretbox_easy(masterKey, mkNonce, wrapKey);

  const keypair = sodium.crypto_box_keypair();
  const pkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const wrappedPrivate = sodium.crypto_secretbox_easy(keypair.privateKey, pkNonce, masterKey);

  const body = {
    email,
    kdf_salt: saltB64,
    kdf_params: { alg: "argon2id", ops: ARGON2_OPS, mem: ARGON2_MEM },
    public_key: dec(keypair.publicKey),
    auth_key: dec(authKey),
    wrapped_master_key: dec(wrappedMaster),
    mk_nonce: dec(mkNonce),
    wrapped_private_key: dec(wrappedPrivate),
    pk_nonce: dec(pkNonce),
  };

  let householdKey = null;
  if (inviteToken) {
    body.invite_token = inviteToken;
  } else {
    householdKey = sodium.randombytes_buf(sodium.crypto_secretbox_KEYBYTES);
    body.sealed_household_key = dec(sodium.crypto_box_seal(householdKey, keypair.publicKey));
  }

  _session = { masterKey, householdKey, keypair };
  return body;
}

/* Seal the current household key to another member's public key (F-013, F-022). Run on an
   active member's device to admit a pending member; the server stores the result verbatim. */
export function sealHouseholdKeyFor(publicKeyB64) {
  if (!_session || !_session.householdKey) throw new Error("locked");
  return dec(sodium.crypto_box_seal(_session.householdKey, enc(publicKeyB64)));
}

/* Complete a pending member's unlock once an existing member has admitted them. */
export function adoptHousehold(sealedB64) {
  if (!_session) throw new Error("locked");
  _session.householdKey = sodium.crypto_box_seal_open(
    enc(sealedB64),
    _session.keypair.publicKey,
    _session.keypair.privateKey
  );
  return true;
}

export function hasHousehold() {
  return _session !== null && _session.householdKey !== null;
}

/* Login step 1: derive the auth verifier the server checks. Holds the root key in memory
   so unlock() does not have to repeat the expensive Argon2id derivation. */
export function deriveAuthKey(password, kdfSaltB64) {
  _pendingRoot = _deriveRoot(password, kdfSaltB64);
  const authKey = sodium.crypto_kdf_derive_from_key(32, 2, KDF_CONTEXT_AUTH, _pendingRoot);
  return dec(authKey);
}

/* Unlock with the password wrap. Uses the pending root key if present (login), otherwise
   derives it (reload with a live session). Throws on a wrong password: secretbox_open fails
   authentication, so we fail closed (BEST_PRACTICES.md §1). */
export function unlock(bundle, password) {
  const pw = bundle.wraps && bundle.wraps.password;
  if (!pw) throw new Error("no_password_wrap");
  const rootKey = _pendingRoot || _deriveRoot(password, bundle.kdf_salt);
  try {
    const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, KDF_CONTEXT_WRAP, rootKey);
    const masterKey = sodium.crypto_secretbox_open_easy(
      enc(pw.wrapped_master_key),
      enc(pw.mk_nonce),
      wrapKey
    );
    _finishUnlock(bundle, masterKey);
    return true;
  } finally {
    _pendingRoot = null;
  }
}

/* ---------- recovery key (F-015) and password change (F-016) ---------- */

/* Generate a recovery key (shown once, never sent) and wrap the master key under it.
   The same master key gains another unlock; no content is re-encrypted (ADR-006). */
export function enrolRecovery() {
  if (!_session) throw new Error("locked");
  const recoveryKey = sodium.randombytes_buf(32);
  const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, KDF_CONTEXT_RCVR, recoveryKey);
  const nonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const wrapped = sodium.crypto_secretbox_easy(_session.masterKey, nonce, wrapKey);
  return {
    recoveryCode: dec(recoveryKey),
    body: { wrapped_master_key: dec(wrapped), mk_nonce: dec(nonce) },
  };
}

/* Unlock with the recovery key (after a magic-link session). Throws on a wrong or
   malformed code: fail closed, never plaintext. */
export function unlockWithRecovery(bundle, recoveryCode) {
  const rec = bundle.wraps && bundle.wraps.recovery;
  if (!rec) throw new Error("no_recovery_wrap");
  const recoveryKey = enc(recoveryCode.trim());
  const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, KDF_CONTEXT_RCVR, recoveryKey);
  const masterKey = sodium.crypto_secretbox_open_easy(
    enc(rec.wrapped_master_key),
    enc(rec.mk_nonce),
    wrapKey
  );
  _finishUnlock(bundle, masterKey);
  return true;
}

/* Re-wrap the unchanged master key (and private key) under a new password; the server
   swaps the password wrap and auth verifier only (F-016). */
export function buildPasswordChange(newPassword) {
  if (!_session) throw new Error("locked");
  const salt = sodium.randombytes_buf(sodium.crypto_pwhash_SALTBYTES);
  const saltB64 = dec(salt);
  const rootKey = _deriveRoot(newPassword, saltB64);
  const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, KDF_CONTEXT_WRAP, rootKey);
  const authKey = sodium.crypto_kdf_derive_from_key(32, 2, KDF_CONTEXT_AUTH, rootKey);
  const mkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const pkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  return {
    kdf_salt: saltB64,
    kdf_params: { alg: "argon2id", ops: ARGON2_OPS, mem: ARGON2_MEM },
    auth_key: dec(authKey),
    wrapped_master_key: dec(sodium.crypto_secretbox_easy(_session.masterKey, mkNonce, wrapKey)),
    mk_nonce: dec(mkNonce),
    wrapped_private_key: dec(
      sodium.crypto_secretbox_easy(_session.keypair.privateKey, pkNonce, _session.masterKey)
    ),
    pk_nonce: dec(pkNonce),
  };
}

/* ---------- passkey / PRF wrap layer (WebCrypto) ---------- */

async function _prfAesKey(prfBytes) {
  const base = await webcrypto.subtle.importKey("raw", prfBytes, "HKDF", false, ["deriveKey"]);
  return webcrypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: utf8(PRF_INFO) },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

/* Wrap the current session's master key under a passkey PRF secret. The user must already
   be unlocked (enrolment happens from inside the app). Returns ciphertext + IV. */
export async function wrapMasterKeyWithPrf(prfBytes) {
  if (!_session) throw new Error("locked");
  const key = await _prfAesKey(prfBytes);
  const iv = webcrypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(
    await webcrypto.subtle.encrypt({ name: "AES-GCM", iv }, key, _session.masterKey)
  );
  return { wrapped_master_key: dec(ct), mk_nonce: dec(iv) };
}

/* Unlock from a passkey: recover the master key from its PRF-wrapped copy, then the private
   and household keys. Throws (fails closed) if the PRF secret is wrong. */
export async function unlockWithPrf(bundle, prfWrap, prfBytes) {
  const key = await _prfAesKey(prfBytes);
  const masterKey = new Uint8Array(
    await webcrypto.subtle.decrypt(
      { name: "AES-GCM", iv: enc(prfWrap.mk_nonce) },
      key,
      enc(prfWrap.wrapped_master_key)
    )
  );
  _finishUnlock(bundle, masterKey);
  return true;
}

/* ---------- session + content ---------- */

export function isUnlocked() {
  return _session !== null;
}

export function lock() {
  _session = null;
  _pendingRoot = null;
}

/* Encrypt a JSON-able value with the household key. Returns base64 ciphertext + nonce. */
export function encryptContent(value) {
  if (!_session) throw new Error("locked");
  const nonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
  const ct = sodium.crypto_secretbox_easy(utf8(JSON.stringify(value)), nonce, _session.householdKey);
  return { ciphertext: dec(ct), nonce: dec(nonce) };
}

/* Decrypt a content blob. Throws on tampering/wrong key; callers must fail closed. */
export function decryptContent(ciphertextB64, nonceB64) {
  if (!_session) throw new Error("locked");
  const pt = sodium.crypto_secretbox_open_easy(enc(ciphertextB64), enc(nonceB64), _session.householdKey);
  return JSON.parse(fromUtf8(pt));
}

/* Deterministic id from a seed (e.g. bill id + period), so every member's client creates
   the SAME row id for the same occurrence and the server's idempotent create dedupes it. */
export function deterministicId(seed) {
  const hash = sodium.crypto_generichash(16, utf8(seed));
  const hex = sodium.to_hex(hash);
  return (
    hex.slice(0, 8) + "-" + hex.slice(8, 12) + "-" + hex.slice(12, 16) + "-" +
    hex.slice(16, 20) + "-" + hex.slice(20, 32)
  );
}

/* ---------- encrypted file attachments (F-104..F-106; ADR-017) ----------
   Files are encrypted with crypto_secretstream (XChaCha20-Poly1305) in 64 KiB chunks
   under a per-file random key; the key + header + name + type travel inside an
   encryptContent() envelope (household-wrapped). The server sees sizes only. */

const FILE_CHUNK = 65536;

export async function encryptFile(file) {
  if (!_session) throw new Error("locked");
  const data = new Uint8Array(await file.arrayBuffer());
  const fileKey = sodium.crypto_secretstream_xchacha20poly1305_keygen();
  const { state: st, header } = sodium.crypto_secretstream_xchacha20poly1305_init_push(fileKey);

  const chunks = [];
  for (let offset = 0; offset < data.length || offset === 0; offset += FILE_CHUNK) {
    const slice = data.subarray(offset, Math.min(offset + FILE_CHUNK, data.length));
    const last = offset + FILE_CHUNK >= data.length;
    chunks.push(
      sodium.crypto_secretstream_xchacha20poly1305_push(
        st,
        slice,
        null,
        last
          ? sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL
          : sodium.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
      )
    );
    if (last) break;
  }
  let total = 0;
  for (const c of chunks) total += c.length;
  const ciphertext = new Uint8Array(total);
  let at = 0;
  for (const c of chunks) {
    ciphertext.set(c, at);
    at += c.length;
  }

  const meta = {
    name: file.name,
    type: file.type,
    size: data.length,
    key: dec(fileKey),
    header: dec(header),
  };
  const envelope = encryptContent(meta);
  // meta is returned in the clear for the caller's in-memory state (same trust level as
  // any decrypted row); only the envelope ever leaves the device.
  return { ciphertext, encrypted_meta: envelope.ciphertext, nonce: envelope.nonce, meta };
}

/* Decrypt a downloaded blob using its decrypted meta envelope. Returns a Blob of the
   original file. Throws on tampering (fail closed). */
export function decryptFile(ciphertext, meta) {
  if (!_session) throw new Error("locked");
  const st = sodium.crypto_secretstream_xchacha20poly1305_init_pull(
    enc(meta.header),
    enc(meta.key)
  );
  const step = FILE_CHUNK + sodium.crypto_secretstream_xchacha20poly1305_ABYTES;
  const parts = [];
  let lastTag = null;
  for (let offset = 0; offset < ciphertext.length; offset += step) {
    const slice = ciphertext.subarray(offset, Math.min(offset + step, ciphertext.length));
    // pull() returns false (not a throw) on a bad MAC; fail closed explicitly.
    const result = sodium.crypto_secretstream_xchacha20poly1305_pull(st, slice);
    if (!result || !result.message) throw new Error("attachment_tampered");
    parts.push(result.message);
    lastTag = result.tag;
  }
  // The stream must END with TAG_FINAL, or a truncated ciphertext (chunks stripped on a
  // chunk boundary) would decrypt "cleanly" to a shorter file. Fail closed.
  if (lastTag !== sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL)
    throw new Error("attachment_truncated");
  return new Blob(parts, { type: meta.type || "application/octet-stream" });
}
