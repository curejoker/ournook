/* webauthn.js: thin wrapper over the WebAuthn ceremonies with the PRF extension (ADR-005).
   Converts the server's base64url options into the ArrayBuffers the browser API needs, runs
   create()/get(), and serializes the credential back to base64url for py_webauthn. The PRF
   secret it returns is handed to crypto.js to wrap/unwrap the master key; it is never sent to
   the server. */

const sodium = window.sodium;

function bufToB64u(buf) {
  return sodium.to_base64(new Uint8Array(buf), sodium.base64_variants.URLSAFE_NO_PADDING);
}
function b64uToBuf(s) {
  return sodium.from_base64(s, sodium.base64_variants.URLSAFE_NO_PADDING);
}

export function isSupported() {
  return typeof window.PublicKeyCredential === "function";
}

/* A fresh challenge for assertions we verify locally (passkey unlock and the enrolment PRF
   step), where no server round-trip establishes the challenge. */
export function randomChallengeB64u() {
  return bufToB64u(window.crypto.getRandomValues(new Uint8Array(32)));
}

/* Enrol a new passkey. `options` is the server's creation options; PRF is requested so the
   credential supports it. Returns the credential serialized for the server. */
export async function createCredential(options) {
  const publicKey = {
    ...options,
    challenge: b64uToBuf(options.challenge),
    user: { ...options.user, id: b64uToBuf(options.user.id) },
    excludeCredentials: (options.excludeCredentials || []).map((c) => ({
      ...c,
      id: b64uToBuf(c.id),
    })),
    extensions: { ...(options.extensions || {}), prf: {} },
  };
  const cred = await navigator.credentials.create({ publicKey });
  return {
    id: cred.id,
    rawId: bufToB64u(cred.rawId),
    type: cred.type,
    response: {
      clientDataJSON: bufToB64u(cred.response.clientDataJSON),
      attestationObject: bufToB64u(cred.response.attestationObject),
      transports: cred.response.getTransports ? cred.response.getTransports() : [],
    },
    clientExtensionResults: cred.getClientExtensionResults(),
  };
}

/* Run an assertion. `prfSalts` maps credential_id (base64url) -> prf_salt (base64url).
   Returns the serialized credential plus the PRF secret bytes for the credential used. */
export async function getAssertion(options, prfSalts) {
  const evalByCredential = {};
  for (const [credId, salt] of Object.entries(prfSalts || {})) {
    evalByCredential[credId] = { first: b64uToBuf(salt) };
  }
  const publicKey = {
    ...options,
    challenge: b64uToBuf(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((c) => ({
      ...c,
      id: b64uToBuf(c.id),
    })),
    extensions: {
      ...(options.extensions || {}),
      prf: Object.keys(evalByCredential).length ? { evalByCredential } : undefined,
    },
  };
  const cred = await navigator.credentials.get({ publicKey });
  const ext = cred.getClientExtensionResults();
  const prfFirst = ext && ext.prf && ext.prf.results ? new Uint8Array(ext.prf.results.first) : null;
  return {
    credential: {
      id: cred.id,
      rawId: bufToB64u(cred.rawId),
      type: cred.type,
      response: {
        clientDataJSON: bufToB64u(cred.response.clientDataJSON),
        authenticatorData: bufToB64u(cred.response.authenticatorData),
        signature: bufToB64u(cred.response.signature),
        userHandle: cred.response.userHandle ? bufToB64u(cred.response.userHandle) : null,
      },
      clientExtensionResults: ext,
    },
    usedId: cred.id,
    prfFirst,
  };
}
