/* Crypto round-trip tests for the v0.1.0 key hierarchy (CLAUDE.md §4.3, BEST_PRACTICES.md §7).
   Mirrors static/js/crypto.js exactly: Argon2id -> KDF(wrap/auth), random master key wraps
   the X25519 private key, random household key sealed to the public key encrypts content.

   Run:  cd tests && npm install && npm test
   Uses libsodium-wrappers-sumo (the same WASM the browser build embeds). */
import sodium from "libsodium-wrappers-sumo";

await sodium.ready;

const B = sodium.base64_variants.URLSAFE_NO_PADDING;
const dec = (u) => sodium.to_base64(u, B);
const enc = (s) => sodium.from_base64(s, B);
const utf8 = (s) => sodium.from_string(s);
const fromUtf8 = (u) => sodium.to_string(u);

const OPS = 3;
const MEM = 67108864;
const WRAP = "nookwrap";
const AUTH = "nookauth";

let failures = 0;
function check(name, cond) {
  console.log((cond ? "PASS" : "FAIL") + "  " + name);
  if (!cond) failures += 1;
}

const deriveRoot = (password, saltB64) =>
  sodium.crypto_pwhash(32, password, enc(saltB64), OPS, MEM, sodium.crypto_pwhash_ALG_ARGON2ID13);

// --- registration (mirrors crypto.createAccount) ---
const password = "correct horse battery staple";
const saltB64 = dec(sodium.randombytes_buf(sodium.crypto_pwhash_SALTBYTES));
const rootKey = deriveRoot(password, saltB64);
const wrapKey = sodium.crypto_kdf_derive_from_key(32, 1, WRAP, rootKey);
const authKey = sodium.crypto_kdf_derive_from_key(32, 2, AUTH, rootKey);

const masterKey = sodium.randombytes_buf(32);
const mkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
const wrappedMaster = sodium.crypto_secretbox_easy(masterKey, mkNonce, wrapKey);

const keypair = sodium.crypto_box_keypair();
const pkNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
const wrappedPrivate = sodium.crypto_secretbox_easy(keypair.privateKey, pkNonce, masterKey);

const householdKey = sodium.randombytes_buf(sodium.crypto_secretbox_KEYBYTES);
const sealed = sodium.crypto_box_seal(householdKey, keypair.publicKey);

const payload = JSON.stringify({ name: "Oat milk", qty: 2, notes: "barista", checked: false });
const itemNonce = sodium.randombytes_buf(sodium.crypto_secretbox_NONCEBYTES);
const itemCt = sodium.crypto_secretbox_easy(utf8(payload), itemNonce, householdKey);

// --- unlock on a fresh device, only server-stored values available (mirrors crypto.unlock) ---
const rootKey2 = deriveRoot(password, saltB64);
const authKey2 = sodium.crypto_kdf_derive_from_key(32, 2, AUTH, rootKey2);
const wrapKey2 = sodium.crypto_kdf_derive_from_key(32, 1, WRAP, rootKey2);
const masterKey2 = sodium.crypto_secretbox_open_easy(wrappedMaster, mkNonce, wrapKey2);
const private2 = sodium.crypto_secretbox_open_easy(wrappedPrivate, pkNonce, masterKey2);
const householdKey2 = sodium.crypto_box_seal_open(sealed, keypair.publicKey, private2);
const itemPt = fromUtf8(sodium.crypto_secretbox_open_easy(itemCt, itemNonce, householdKey2));

const eq = (a, b) => sodium.memcmp(a, b);
check("auth verifier is deterministic", eq(authKey, authKey2));
check("master key unwraps via password", eq(masterKey, masterKey2));
check("private key unwraps via master key", eq(keypair.privateKey, private2));
check("household key unseals via keypair", eq(householdKey, householdKey2));
check("item payload round-trips", itemPt === payload);
check("auth verifier cannot decrypt (independent of master key)", !eq(authKey, masterKey));

// --- fail closed on the wrong password (SECURITY.md §6, invariant §8) ---
let failedClosed = false;
try {
  const bad = deriveRoot("wrong password", saltB64);
  const badWrap = sodium.crypto_kdf_derive_from_key(32, 1, WRAP, bad);
  sodium.crypto_secretbox_open_easy(wrappedMaster, mkNonce, badWrap);
} catch {
  failedClosed = true;
}
check("wrong password fails closed (no plaintext fallback)", failedClosed);

// --- passkey PRF wrap layer (WebCrypto HKDF -> AES-GCM), mirrors crypto.js ---
const PRF_INFO = new TextEncoder().encode("nook-prf-aes-v1");
async function prfAesKey(prfBytes) {
  const base = await crypto.subtle.importKey("raw", prfBytes, "HKDF", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: PRF_INFO },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

const prfSecret = sodium.randombytes_buf(32);
const iv = crypto.getRandomValues(new Uint8Array(12));
const wrappedMk = new Uint8Array(
  await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await prfAesKey(prfSecret), masterKey)
);
const unwrappedMk = new Uint8Array(
  await crypto.subtle.decrypt({ name: "AES-GCM", iv }, await prfAesKey(prfSecret), wrappedMk)
);
check("PRF-wrapped master key round-trips", eq(masterKey, unwrappedMk));

let prfFailClosed = false;
try {
  const wrong = await prfAesKey(sodium.randombytes_buf(32));
  await crypto.subtle.decrypt({ name: "AES-GCM", iv }, wrong, wrappedMk);
} catch {
  prfFailClosed = true;
}
check("wrong PRF secret fails closed", prfFailClosed);

// --- attachment secretstream (F-104, ADR-017): 64 KiB chunks, per-file key ---
const FILE_CHUNK = 65536;
const fileKey = sodium.crypto_secretstream_xchacha20poly1305_keygen();
const filePlain = sodium.randombytes_buf(150000); // spans 3 chunks
const pushState = sodium.crypto_secretstream_xchacha20poly1305_init_push(fileKey);
const fileChunks = [];
for (let offset = 0; offset < filePlain.length; offset += FILE_CHUNK) {
  const slice = filePlain.subarray(offset, Math.min(offset + FILE_CHUNK, filePlain.length));
  const last = offset + FILE_CHUNK >= filePlain.length;
  fileChunks.push(
    sodium.crypto_secretstream_xchacha20poly1305_push(
      pushState.state,
      slice,
      null,
      last
        ? sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL
        : sodium.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE
    )
  );
}
const fileCipher = new Uint8Array(fileChunks.reduce((n, c) => n + c.length, 0));
let fileAt = 0;
for (const c of fileChunks) {
  fileCipher.set(c, fileAt);
  fileAt += c.length;
}

const pullState = sodium.crypto_secretstream_xchacha20poly1305_init_pull(
  pushState.header,
  fileKey
);
const step = FILE_CHUNK + sodium.crypto_secretstream_xchacha20poly1305_ABYTES;
const outParts = [];
for (let offset = 0; offset < fileCipher.length; offset += step) {
  const slice = fileCipher.subarray(offset, Math.min(offset + step, fileCipher.length));
  outParts.push(sodium.crypto_secretstream_xchacha20poly1305_pull(pullState, slice).message);
}
const fileOut = new Uint8Array(outParts.reduce((n, c) => n + c.length, 0));
let outAt = 0;
for (const c of outParts) {
  fileOut.set(c, outAt);
  outAt += c.length;
}
check("attachment secretstream round-trips (3 chunks)", eq(filePlain, fileOut));

// pull() reports a bad MAC by returning false rather than throwing; the client treats
// any falsy result as tampering and aborts (crypto.js decryptFile).
let fileFailClosed = false;
{
  const tampered = new Uint8Array(fileCipher);
  tampered[70000] ^= 1;
  const badState = sodium.crypto_secretstream_xchacha20poly1305_init_pull(
    pushState.header,
    fileKey
  );
  try {
    for (let offset = 0; offset < tampered.length; offset += step) {
      const result = sodium.crypto_secretstream_xchacha20poly1305_pull(
        badState,
        tampered.subarray(offset, Math.min(offset + step, tampered.length))
      );
      if (!result || !result.message) {
        fileFailClosed = true;
        break;
      }
    }
  } catch {
    fileFailClosed = true;
  }
}
check("tampered attachment chunk fails closed", fileFailClosed);

// Truncation: stripping trailing whole chunks must NOT decrypt cleanly. Each chunk pulls
// fine, but the stream never reaches TAG_FINAL; the client checks for that and aborts.
{
  const truncated = fileCipher.subarray(0, step * 2); // drop the final chunk
  const truncState = sodium.crypto_secretstream_xchacha20poly1305_init_pull(
    pushState.header,
    fileKey
  );
  let lastTag = null;
  let pullFailed = false;
  for (let offset = 0; offset < truncated.length; offset += step) {
    const result = sodium.crypto_secretstream_xchacha20poly1305_pull(
      truncState,
      truncated.subarray(offset, Math.min(offset + step, truncated.length))
    );
    if (!result || !result.message) {
      pullFailed = true;
      break;
    }
    lastTag = result.tag;
  }
  const detected =
    pullFailed || lastTag !== sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL;
  check("truncated attachment fails closed (missing TAG_FINAL)", detected);
}

console.log(failures === 0 ? "\nALL CRYPTO ROUND-TRIPS OK" : `\n${failures} FAILURE(S)`);
process.exit(failures === 0 ? 0 : 1);
