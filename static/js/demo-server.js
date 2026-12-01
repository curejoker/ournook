/* demo-server.js: the in-browser stand-in server for the GitHub Pages demo (PLAN.md F-114).

   Loaded ONLY by the generated root index.html (scripts/build_demo.py), never by the Flask
   app. It intercepts the app's /api and /auth requests and answers them with the same
   JSON shapes as the real server (app/api, app/auth), storing rows in this browser's
   localStorage. The client is unchanged: it still derives keys, encrypts and decrypts with
   libsodium, so this stand-in only ever holds ciphertext, exactly like the real server.

   Demo data is not private: the demo account's password is published in app.js and the
   rows live in the visitor's browser. Never point real use at this file. */

globalThis.NOOK_DEMO = true;

const STORAGE_KEY = "nook-demo-server-v1";
const TABLES = ["lists", "items", "comments", "money", "chores", "reference", "automations", "attachments"];
const blobs = new Map(); // attachment ciphertext: memory only (too big for localStorage)

function emptyDb() {
  const db = { users: [], wraps: [], members: [], invites: [], session: null };
  for (const t of TABLES) db[t] = [];
  return db;
}

function load() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return { ...emptyDb(), ...JSON.parse(raw) };
  } catch {
    /* storage blocked or corrupt: start fresh in memory */
  }
  return emptyDb();
}

let db = load();

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(db));
  } catch {
    /* storage full or blocked: the demo keeps working in memory */
  }
}

globalThis.NOOK_DEMO_RESET = () => resetDemoServer();

export function resetDemoServer() {
  db = emptyDb();
  blobs.clear();
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* nothing to clear */
  }
}

/* Strictly increasing timestamps so delta sync (updated_at > since) never misses a write. */
let lastStamp = 0;
function now() {
  lastStamp = Math.max(Date.now(), lastStamp + 1);
  return new Date(lastStamp).toISOString();
}

const uuid = () => globalThis.crypto.randomUUID();

function b64u(bytes) {
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

async function sha256(text) {
  return new Uint8Array(
    await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
  );
}

async function sha256b64u(text) {
  return b64u(await sha256(text));
}

/* ---------- helpers mirroring the server's scoping ---------- */

function reply(status, data) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
const ok = (data) => reply(200, data);
const created = (data) => reply(201, data);
const fail = (status, error) => reply(status, { error });

function membership(userId) {
  return db.members.find((m) => m.user_id === userId) || null;
}

function householdId() {
  const m = membership(db.session);
  return m && m.status === "active" ? m.household_id : null;
}

function wrapRow(w) {
  return w
    ? {
        wrapped_master_key: w.wrapped_master_key,
        wrapped_private_key: w.wrapped_private_key,
        mk_nonce: w.mk_nonce,
        pk_nonce: w.pk_nonce,
      }
    : null;
}

function bootstrapPayload(userId) {
  const user = db.users.find((u) => u.id === userId);
  const m = membership(userId);
  return {
    user: { id: user.id, email: user.email },
    kdf_salt: user.kdf_salt,
    kdf_params: user.kdf_params,
    public_key: user.public_key,
    wraps: {
      password: wrapRow(db.wraps.find((w) => w.user_id === userId && w.method === "password")),
      prf: [],
      recovery: wrapRow(db.wraps.find((w) => w.user_id === userId && w.method === "recovery")),
    },
    household: m
      ? { id: m.household_id, role: m.role, status: m.status, sealed_household_key: m.sealed }
      : null,
  };
}

const listInHousehold = (listId, hid) =>
  db.lists.some((l) => l.id === listId && l.household_id === hid);
const itemHousehold = (itemId) => {
  const item = db.items.find((i) => i.id === itemId);
  const list = item && db.lists.find((l) => l.id === item.list_id);
  return list ? list.household_id : null;
};

const strip = (row, keys) => Object.fromEntries(keys.map((k) => [k, row[k] ?? null]));
const since = (rows, s) => (s ? rows.filter((r) => r.updated_at > s) : rows);

/* ---------- routes ---------- */

const routes = [];
function route(method, pattern, handler, { auth = true } = {}) {
  routes.push({ method, pattern, handler, auth });
}

route(
  "POST",
  /^\/auth\/register$/,
  async (_m, body) => {
    const email = (body.email || "").trim().toLowerCase();
    if (!email.includes("@")) return fail(400, "invalid_email");
    if (db.users.some((u) => u.email === email)) return fail(409, "registration_failed");
    const id = uuid();
    const t = now();
    db.users.push({
      id,
      email,
      auth_hash: await sha256b64u(body.auth_key),
      kdf_salt: body.kdf_salt,
      kdf_params: body.kdf_params,
      public_key: body.public_key,
      created_at: t,
    });
    db.wraps.push({
      user_id: id,
      method: "password",
      wrapped_master_key: body.wrapped_master_key,
      wrapped_private_key: body.wrapped_private_key,
      mk_nonce: body.mk_nonce,
      pk_nonce: body.pk_nonce,
    });
    db.members.push({
      household_id: uuid(),
      user_id: id,
      role: "owner",
      status: "active",
      sealed: body.sealed_household_key,
      joined_at: t,
    });
    db.session = id;
    save();
    return created(bootstrapPayload(id));
  },
  { auth: false }
);

route(
  "POST",
  /^\/auth\/login\/challenge$/,
  async (_m, body) => {
    const email = (body.email || "").trim().toLowerCase();
    if (!email.includes("@")) return fail(400, "invalid_email");
    const user = db.users.find((u) => u.email === email);
    if (user) return ok({ kdf_salt: user.kdf_salt, kdf_params: user.kdf_params });
    // Stable decoy, like the real server, so unknown and known emails look alike.
    // Exactly 16 bytes, like the real server: a truncated string would not decode.
    const decoy = b64u((await sha256("nook-demo:" + email)).slice(0, 16));
    return ok({ kdf_salt: decoy, kdf_params: { alg: "argon2id", ops: 3, mem: 67108864 } });
  },
  { auth: false }
);

route(
  "POST",
  /^\/auth\/login$/,
  async (_m, body) => {
    const email = (body.email || "").trim().toLowerCase();
    const user = db.users.find((u) => u.email === email);
    if (!user || user.auth_hash !== (await sha256b64u(body.auth_key || ""))) {
      return fail(401, "login_failed");
    }
    db.session = user.id;
    save();
    return ok(bootstrapPayload(user.id));
  },
  { auth: false }
);

route(
  "POST",
  /^\/auth\/logout$/,
  () => {
    db.session = null;
    save();
    return ok({ ok: true });
  },
  { auth: false }
);

route("GET", /^\/api\/bootstrap$/, () => ok(bootstrapPayload(db.session)));

// Sign-in links and passkeys need a real server and a real domain: off in the demo.
route("POST", /^\/auth\/magic\/request$/, () => fail(400, "not_in_demo"), { auth: false });
route("GET", /^\/auth\/passkey\/list$/, () => ok({ passkeys: [] }));
route("POST", /^\/auth\/passkey\//, () => fail(400, "not_in_demo"), { auth: false });
route("DELETE", /^\/auth\/passkey\//, () => fail(404, "not_found"));

route("POST", /^\/auth\/recovery\/enrol$/, (_m, body) => {
  db.wraps = db.wraps.filter((w) => !(w.user_id === db.session && w.method === "recovery"));
  db.wraps.push({
    user_id: db.session,
    method: "recovery",
    wrapped_master_key: body.wrapped_master_key,
    wrapped_private_key: null,
    mk_nonce: body.mk_nonce,
    pk_nonce: null,
  });
  save();
  return ok({ ok: true });
});

route("POST", /^\/auth\/password$/, async (_m, body) => {
  const user = db.users.find((u) => u.id === db.session);
  user.auth_hash = await sha256b64u(body.auth_key);
  user.kdf_salt = body.kdf_salt;
  user.kdf_params = body.kdf_params;
  const wrap = db.wraps.find((w) => w.user_id === db.session && w.method === "password");
  Object.assign(wrap, {
    wrapped_master_key: body.wrapped_master_key,
    wrapped_private_key: body.wrapped_private_key,
    mk_nonce: body.mk_nonce,
    pk_nonce: body.pk_nonce,
  });
  save();
  return ok({ ok: true });
});

route("GET", /^\/api\/sync$/, (_m, _b, query) => {
  const hid = householdId();
  if (!hid) return fail(404, "no_household");
  const s = query.get("since");
  const listIds = new Set(db.lists.filter((l) => l.household_id === hid).map((l) => l.id));
  const items = db.items.filter((i) => listIds.has(i.list_id));
  const itemIds = new Set(items.map((i) => i.id));
  const out = {
    now: now(),
    lists: since(db.lists.filter((l) => l.household_id === hid), s)
      .sort((a, b) => a.position - b.position)
      .map((r) => strip(r, ["id", "position", "encrypted_meta", "nonce", "updated_at", "deleted_at"])),
    items: since(items, s)
      .sort((a, b) => a.position - b.position)
      .map((r) =>
        strip(r, ["id", "list_id", "position", "encrypted_payload", "nonce", "created_at", "updated_at", "deleted_at"])
      ),
    comments: since(db.comments.filter((c) => itemIds.has(c.item_id)), s).map((r) =>
      strip(r, ["id", "item_id", "encrypted_payload", "nonce", "created_at", "updated_at", "deleted_at"])
    ),
    attachments: since(db.attachments.filter((a) => a.household_id === hid), s).map((r) =>
      strip(r, ["id", "parent_type", "parent_id", "encrypted_meta", "nonce", "size_bytes", "uploaded", "created_at", "updated_at", "deleted_at"])
    ),
    automations: since(db.automations.filter((a) => a.household_id === hid), s).map((r) =>
      strip(r, ["id", "encrypted_payload", "nonce", "interval_seconds", "next_run", "last_run", "enabled", "remind", "created_at", "updated_at", "deleted_at"])
    ),
  };
  for (const t of ["money", "chores", "reference"]) {
    out[t] = since(db[t].filter((r) => r.household_id === hid), s).map((r) =>
      strip(r, ["id", "encrypted_payload", "nonce", "created_at", "updated_at", "deleted_at"])
    );
  }
  return ok(out);
});

/* lists */
route("POST", /^\/api\/lists$/, (_m, body) => {
  const hid = householdId();
  if (!hid) return fail(404, "no_household");
  const id = body.id || uuid();
  const t = now();
  const existing = db.lists.find((l) => l.id === id);
  if (existing) return existing.household_id === hid ? ok({ id, updated_at: t }) : fail(409, "id_conflict");
  const position = Math.max(0, ...db.lists.filter((l) => l.household_id === hid).map((l) => l.position)) + 1;
  db.lists.push({ id, household_id: hid, position, encrypted_meta: body.encrypted_meta, nonce: body.nonce, updated_at: t, deleted_at: null });
  save();
  return created({ id, position, updated_at: t });
});
route("POST", /^\/api\/lists\/reorder$/, (_m, body) => {
  const hid = householdId();
  const t = now();
  (body.list_ids || []).forEach((id, i) => {
    const l = db.lists.find((x) => x.id === id && x.household_id === hid);
    if (l) Object.assign(l, { position: i + 1, updated_at: t });
  });
  save();
  return ok({ ok: true, updated_at: t });
});
route("PUT", /^\/api\/lists\/([^/]+)$/, ([, id], body) => {
  const l = db.lists.find((x) => x.id === id && x.household_id === householdId());
  if (!l) return fail(404, "not_found");
  const t = now();
  Object.assign(l, { encrypted_meta: body.encrypted_meta, nonce: body.nonce, updated_at: t });
  save();
  return ok({ id, updated_at: t });
});
route("DELETE", /^\/api\/lists\/([^/]+)$/, ([, id]) => {
  const l = db.lists.find((x) => x.id === id && x.household_id === householdId());
  if (!l) return fail(404, "not_found");
  const t = now();
  Object.assign(l, { deleted_at: t, updated_at: t });
  for (const i of db.items) if (i.list_id === id && !i.deleted_at) Object.assign(i, { deleted_at: t, updated_at: t });
  save();
  return ok({ id, deleted_at: t });
});
route("POST", /^\/api\/lists\/([^/]+)\/reorder$/, ([, listId], body) => {
  if (!listInHousehold(listId, householdId())) return fail(404, "not_found");
  const t = now();
  (body.item_ids || []).forEach((id, i) => {
    const item = db.items.find((x) => x.id === id && x.list_id === listId);
    if (item) Object.assign(item, { position: i + 1, updated_at: t });
  });
  save();
  return ok({ ok: true, updated_at: t });
});

/* items */
route("POST", /^\/api\/items$/, (_m, body) => {
  const hid = householdId();
  if (!hid || !listInHousehold(body.list_id, hid)) return fail(404, "not_found");
  const id = body.id || uuid();
  const t = now();
  if (db.items.some((i) => i.id === id)) {
    return itemHousehold(id) === hid ? ok({ id, updated_at: t }) : fail(409, "id_conflict");
  }
  const position = Math.max(0, ...db.items.filter((i) => i.list_id === body.list_id).map((i) => i.position)) + 1;
  db.items.push({ id, list_id: body.list_id, position, encrypted_payload: body.encrypted_payload, nonce: body.nonce, created_at: t, updated_at: t, deleted_at: null });
  save();
  return created({ id, list_id: body.list_id, position, updated_at: t });
});
route("PUT", /^\/api\/items\/([^/]+)$/, ([, id], body) => {
  const item = db.items.find((i) => i.id === id);
  if (!item || itemHousehold(id) !== householdId()) return fail(404, "not_found");
  const t = now();
  Object.assign(item, { encrypted_payload: body.encrypted_payload, nonce: body.nonce, updated_at: t });
  save();
  return ok({ id, updated_at: t });
});
route("DELETE", /^\/api\/items\/([^/]+)$/, ([, id]) => {
  const item = db.items.find((i) => i.id === id);
  if (!item || itemHousehold(id) !== householdId()) return fail(404, "not_found");
  const t = now();
  Object.assign(item, { deleted_at: t, updated_at: t });
  save();
  return ok({ id, deleted_at: t });
});

/* comments */
route("POST", /^\/api\/comments$/, (_m, body) => {
  const hid = householdId();
  if (!hid || itemHousehold(body.item_id) !== hid) return fail(404, "not_found");
  const id = body.id || uuid();
  const t = now();
  if (db.comments.some((c) => c.id === id)) return ok({ id, updated_at: t });
  db.comments.push({ id, item_id: body.item_id, encrypted_payload: body.encrypted_payload, nonce: body.nonce, created_at: t, updated_at: t, deleted_at: null });
  save();
  return created({ id, item_id: body.item_id, updated_at: t });
});
route("DELETE", /^\/api\/comments\/([^/]+)$/, ([, id]) => {
  const c = db.comments.find((x) => x.id === id);
  if (!c || itemHousehold(c.item_id) !== householdId()) return fail(404, "not_found");
  const t = now();
  Object.assign(c, { deleted_at: t, updated_at: t });
  save();
  return ok({ id, deleted_at: t });
});

/* money, chores, reference: one generic surface, like app/api/collections.py */
route("POST", /^\/api\/(money|chores|reference)$/, ([, table], body) => {
  const hid = householdId();
  if (!hid) return fail(404, "no_household");
  const id = body.id || uuid();
  const t = now();
  const existing = db[table].find((r) => r.id === id);
  if (existing) return existing.household_id === hid ? ok({ id, updated_at: t }) : fail(409, "id_conflict");
  db[table].push({ id, household_id: hid, encrypted_payload: body.encrypted_payload, nonce: body.nonce, created_at: t, updated_at: t, deleted_at: null });
  save();
  return created({ id, updated_at: t });
});
route("PUT", /^\/api\/(money|chores|reference)\/([^/]+)$/, ([, table, id], body) => {
  const row = db[table].find((r) => r.id === id && r.household_id === householdId());
  if (!row) return fail(404, "not_found");
  const t = now();
  Object.assign(row, { encrypted_payload: body.encrypted_payload, nonce: body.nonce, updated_at: t });
  save();
  return ok({ id, updated_at: t });
});
route("DELETE", /^\/api\/(money|chores|reference)\/([^/]+)$/, ([, table, id]) => {
  const row = db[table].find((r) => r.id === id && r.household_id === householdId());
  if (!row) return fail(404, "not_found");
  const t = now();
  Object.assign(row, { deleted_at: t, updated_at: t });
  save();
  return ok({ id, deleted_at: t });
});

/* automations */
route("POST", /^\/api\/automations$/, (_m, body) => {
  const hid = householdId();
  if (!hid) return fail(404, "no_household");
  const id = body.id || uuid();
  const t = now();
  if (db.automations.some((a) => a.id === id)) return ok({ id, updated_at: t });
  db.automations.push({
    id,
    household_id: hid,
    encrypted_payload: body.encrypted_payload,
    nonce: body.nonce,
    interval_seconds: body.interval_seconds,
    next_run: new Date(body.next_run).toISOString(),
    last_run: null,
    enabled: 1,
    remind: body.remind ? 1 : 0,
    created_at: t,
    updated_at: t,
    deleted_at: null,
  });
  save();
  return created({ id, updated_at: t });
});
route("PUT", /^\/api\/automations\/([^/]+)$/, ([, id], body) => {
  const a = db.automations.find((x) => x.id === id && x.household_id === householdId() && !x.deleted_at);
  if (!a) return fail(404, "not_found");
  if ("encrypted_payload" in body) Object.assign(a, { encrypted_payload: body.encrypted_payload, nonce: body.nonce });
  if ("interval_seconds" in body) a.interval_seconds = body.interval_seconds;
  if ("next_run" in body) a.next_run = new Date(body.next_run).toISOString();
  if ("enabled" in body) a.enabled = body.enabled ? 1 : 0;
  if ("remind" in body) a.remind = body.remind ? 1 : 0;
  a.updated_at = now();
  save();
  return ok({ id, updated_at: a.updated_at });
});
route("DELETE", /^\/api\/automations\/([^/]+)$/, ([, id]) => {
  const a = db.automations.find((x) => x.id === id && x.household_id === householdId());
  if (!a) return fail(404, "not_found");
  const t = now();
  Object.assign(a, { deleted_at: t, updated_at: t, enabled: 0 });
  save();
  return ok({ id, deleted_at: t });
});

/* attachments: metadata persists; the encrypted file itself lives in memory for the visit */
route("POST", /^\/api\/attachments$/, (_m, body) => {
  const hid = householdId();
  if (!hid) return fail(404, "no_household");
  if (body.size_bytes > 10485760) return fail(413, "too_large");
  const id = body.id || uuid();
  const t = now();
  if (db.attachments.some((a) => a.id === id)) return ok({ id, updated_at: t });
  db.attachments.push({ id, household_id: hid, parent_type: body.parent_type, parent_id: body.parent_id, encrypted_meta: body.encrypted_meta, nonce: body.nonce, size_bytes: body.size_bytes, uploaded: 0, created_at: t, updated_at: t, deleted_at: null });
  save();
  return created({ id, updated_at: t });
});
route("PUT", /^\/api\/attachments\/([^/]+)\/blob$/, async ([, id], _b, _q, init) => {
  const a = db.attachments.find((x) => x.id === id && x.household_id === householdId());
  if (!a) return fail(404, "not_found");
  const bytes = new Uint8Array(await new Response(init.body).arrayBuffer());
  blobs.set(id, bytes);
  Object.assign(a, { uploaded: 1, updated_at: now() });
  save();
  return ok({ ok: true });
});
route("GET", /^\/api\/attachments\/([^/]+)\/blob$/, ([, id]) => {
  const bytes = blobs.get(id);
  if (!bytes) return fail(404, "not_found");
  return new Response(bytes, { status: 200, headers: { "Content-Type": "application/octet-stream" } });
});
route("DELETE", /^\/api\/attachments\/([^/]+)$/, ([, id]) => {
  const a = db.attachments.find((x) => x.id === id && x.household_id === householdId());
  if (!a) return fail(404, "not_found");
  blobs.delete(id);
  const t = now();
  Object.assign(a, { deleted_at: t, updated_at: t });
  save();
  return ok({ id, deleted_at: t });
});

/* household: invites are listed but no email goes anywhere */
route("GET", /^\/api\/household\/roster$/, () => {
  const m = membership(db.session);
  if (!m || m.status !== "active") return fail(403, "not_a_member");
  const members = db.members
    .filter((x) => x.household_id === m.household_id)
    .map((x) => {
      const u = db.users.find((usr) => usr.id === x.user_id);
      return { user_id: x.user_id, email: u.email, role: x.role, status: x.status, joined_at: x.joined_at, public_key: u.public_key, has_key: x.sealed ? 1 : 0 };
    });
  const t = now();
  const invites = db.invites
    .filter((i) => i.household_id === m.household_id && i.expires_at > t)
    .map((i) => strip(i, ["id", "email", "expires_at", "created_at"]));
  return ok({ household_id: m.household_id, members, invites });
});
route("POST", /^\/api\/household\/invite$/, (_m, body) => {
  const m = membership(db.session);
  if (!m || m.status !== "active") return fail(403, "not_a_member");
  const email = (body.email || "").trim().toLowerCase();
  if (!email.includes("@")) return fail(400, "invalid_email");
  db.invites.push({ id: uuid(), household_id: m.household_id, email, expires_at: new Date(Date.now() + 604800000).toISOString(), created_at: now() });
  save();
  return ok({ ok: true, message: "Invite saved. The demo does not send email." });
});
route("DELETE", /^\/api\/household\/invite\/([^/]+)$/, ([, id]) => {
  db.invites = db.invites.filter((i) => i.id !== id);
  save();
  return ok({ ok: true });
});
route("POST", /^\/api\/household\/admit$/, () => fail(404, "not_found"));

/* ---------- the fetch interceptor ---------- */

const realFetch = globalThis.fetch.bind(globalThis);

globalThis.fetch = async (input, init = {}) => {
  const url = new URL(typeof input === "string" ? input : input.url, location.href);
  const path = url.pathname.replace(/^.*?(?=\/(api|auth)\/)/, "");
  if (url.origin !== location.origin || !/^\/(api|auth)\//.test(path)) return realFetch(input, init);
  const method = (init.method || "GET").toUpperCase();
  for (const r of routes) {
    if (r.method !== method) continue;
    const match = path.match(r.pattern);
    if (!match) continue;
    if (r.auth && !db.session) return fail(401, "unauthorized");
    let body = {};
    if (typeof init.body === "string") {
      try {
        body = JSON.parse(init.body);
      } catch {
        return fail(400, "invalid_request");
      }
    }
    return r.handler(match, body, url.searchParams, init);
  }
  return fail(404, "not_found");
};
