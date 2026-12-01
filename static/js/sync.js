/* sync.js: the API client (ARCHITECTURE.md §5). Sends only ciphertext + references.
   The server treats every payload as opaque. CSRF uses a double-submit cookie: read the
   non-HttpOnly nook_csrf cookie and echo it in the X-Nook-CSRF header on writes. */

const CSRF_COOKIE = "nook_csrf";
const CSRF_HEADER = "X-Nook-CSRF";

function csrfToken() {
  const match = document.cookie.match(new RegExp("(?:^|; )" + CSRF_COOKIE + "=([^;]*)"));
  return match ? decodeURIComponent(match[1]) : "";
}

async function request(method, path, body) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers[CSRF_HEADER] = csrfToken();

  const resp = await fetch(path, {
    method,
    headers,
    credentials: "same-origin",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  let data = null;
  try {
    data = await resp.json();
  } catch {
    /* empty or non-JSON response */
  }
  if (!resp.ok) {
    const err = new Error((data && data.error) || "request_failed");
    err.status = resp.status;
    throw err;
  }
  return data;
}

/* Raw request, used by the offline queue to replay stored writes verbatim. */
export { request };

export const api = {
  register: (body) => request("POST", "/auth/register", body),
  loginChallenge: (email) => request("POST", "/auth/login/challenge", { email }),
  login: (email, authKey) => request("POST", "/auth/login", { email, auth_key: authKey }),
  logout: () => request("POST", "/auth/logout", {}),
  bootstrap: () => request("GET", "/api/bootstrap"),

  magicRequest: (email) => request("POST", "/auth/magic/request", { email }),

  recoveryEnrol: (body) => request("POST", "/auth/recovery/enrol", body),
  changePassword: (body) => request("POST", "/auth/password", body),
  passkeyList: () => request("GET", "/auth/passkey/list"),
  passkeyRemove: (credentialId) =>
    request("DELETE", "/auth/passkey/" + encodeURIComponent(credentialId)),

  createComment: (body) => request("POST", "/api/comments", body),
  deleteComment: (id) => request("DELETE", "/api/comments/" + id),

  roster: () => request("GET", "/api/household/roster"),
  invite: (email) => request("POST", "/api/household/invite", { email }),
  revokeInvite: (id) => request("DELETE", "/api/household/invite/" + id),
  admit: (userId, sealed) =>
    request("POST", "/api/household/admit", { user_id: userId, sealed_household_key: sealed }),

  passkeyRegisterOptions: () => request("POST", "/auth/passkey/register/options", {}),
  passkeyRegisterVerify: (credential, label) =>
    request("POST", "/auth/passkey/register/verify", { credential, label }),
  passkeyWrap: (body) => request("POST", "/auth/passkey/wrap", body),
  passkeyLoginOptions: (email) => request("POST", "/auth/passkey/login/options", { email }),
  passkeyLoginVerify: (credential) =>
    request("POST", "/auth/passkey/login/verify", { credential }),
  sync: (since) => request("GET", "/api/sync" + (since ? "?since=" + encodeURIComponent(since) : "")),

  createList: (body) => request("POST", "/api/lists", body),
  updateList: (id, body) => request("PUT", "/api/lists/" + id, body),
  deleteList: (id) => request("DELETE", "/api/lists/" + id),
  reorderLists: (listIds) => request("POST", "/api/lists/reorder", { list_ids: listIds }),
  reorderItems: (listId, itemIds) =>
    request("POST", "/api/lists/" + listId + "/reorder", { item_ids: itemIds }),

  createItem: (body) => request("POST", "/api/items", body),
  updateItem: (id, body) => request("PUT", "/api/items/" + id, body),
  deleteItem: (id) => request("DELETE", "/api/items/" + id),
};
