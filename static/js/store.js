/* store.js: encrypted local cache + offline write queue (PLAN.md F-043, F-045).
   IndexedDB holds CIPHERTEXT server rows and queued request bodies (also ciphertext +
   references) — never plaintext, never key material (BEST_PRACTICES.md §3). Decryption
   happens in memory after unlock, in app.js. */

const DB_NAME = "nook";
const DB_VERSION = 1;

let _db = null;

function idb() {
  if (_db) return Promise.resolve(_db);
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains("rows")) {
        const rows = db.createObjectStore("rows", { keyPath: ["table", "id"] });
        rows.createIndex("byTable", "table");
      }
      if (!db.objectStoreNames.contains("queue"))
        db.createObjectStore("queue", { keyPath: "seq", autoIncrement: true });
      if (!db.objectStoreNames.contains("meta")) db.createObjectStore("meta", { keyPath: "key" });
    };
    req.onsuccess = () => {
      _db = req.result;
      resolve(_db);
    };
    req.onerror = () => reject(req.error);
  });
}

function tx(store, mode, fn) {
  return idb().then(
    (db) =>
      new Promise((resolve, reject) => {
        const t = db.transaction(store, mode);
        const result = fn(t.objectStore(store));
        t.oncomplete = () => resolve(result instanceof IDBRequest ? result.result : result);
        t.onerror = () => reject(t.error);
      })
  );
}

/* ---------- ciphertext row cache ---------- */

export async function cacheRows(table, rows) {
  if (!rows || !rows.length) return;
  await tx("rows", "readwrite", (s) => {
    for (const row of rows) s.put({ table, id: row.id, row });
  });
}

export async function readRows(table) {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const out = [];
    const idx = db.transaction("rows").objectStore("rows").index("byTable");
    const cur = idx.openCursor(IDBKeyRange.only(table));
    cur.onsuccess = () => {
      const c = cur.result;
      if (!c) return resolve(out.map((e) => e.row));
      out.push(c.value);
      c.continue();
    };
    cur.onerror = () => reject(cur.error);
  });
}

export async function clearAll() {
  await tx("rows", "readwrite", (s) => s.clear());
  await tx("queue", "readwrite", (s) => s.clear());
  await tx("meta", "readwrite", (s) => s.clear());
}

/* ---------- sync metadata ---------- */

export async function getMeta(key) {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const req = db.transaction("meta").objectStore("meta").get(key);
    req.onsuccess = () => resolve(req.result ? req.result.value : null);
    req.onerror = () => reject(req.error);
  });
}

export async function setMeta(key, value) {
  await tx("meta", "readwrite", (s) => s.put({ key, value }));
}

/* ---------- offline write queue (FIFO, idempotent via client UUIDs) ---------- */

export async function enqueue(method, path, body) {
  await tx("queue", "readwrite", (s) => s.add({ method, path, body, queued_at: Date.now() }));
}

export async function queueLength() {
  const db = await idb();
  return new Promise((resolve, reject) => {
    const req = db.transaction("queue").objectStore("queue").count();
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/* Replay queued writes in order via `send(method, path, body)`. Stops at the first
   network failure (caller retries later with backoff). A 4xx response means the write
   can never succeed (e.g. parent deleted); it is dropped so the queue cannot wedge. */
export async function drainQueue(send) {
  const db = await idb();
  const entries = await new Promise((resolve, reject) => {
    const out = [];
    const cur = db.transaction("queue").objectStore("queue").openCursor();
    cur.onsuccess = () => {
      const c = cur.result;
      if (!c) return resolve(out);
      out.push(c.value);
      c.continue();
    };
    cur.onerror = () => reject(cur.error);
  });

  let sent = 0;
  let dropped = 0;
  for (const entry of entries) {
    try {
      await send(entry.method, entry.path, entry.body);
    } catch (err) {
      if (err && err.status !== undefined && err.status >= 400 && err.status < 500) {
        await tx("queue", "readwrite", (s) => s.delete(entry.seq)); // permanent: drop
        dropped += 1;
        continue;
      }
      // Network/5xx: stop and let the caller retry later with backoff.
      return { sent, remaining: entries.length - sent - dropped };
    }
    await tx("queue", "readwrite", (s) => s.delete(entry.seq));
    sent += 1;
  }
  return { sent, remaining: 0 };
}
