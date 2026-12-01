/* shelves.js: virtual shelves (PLAN.md F-112).

   A shelf is an ordinary list whose encrypted meta carries kind: "shelf"; each shelf item
   carries an encrypted stock level ("plenty" | "low" | "out"). Marking an item low or out
   adds it to the shopping list (linked by from_shelf, also encrypted); ticking it off there
   restocks the shelf. The server sees only the same ciphertext rows it always has, so the
   §3 invariants are untouched. All user content is rendered with textContent. */

import * as crypto from "./crypto.js";

let ctx = null;

export const STOCK = [
  { key: "plenty", label: "Plenty" },
  { key: "low", label: "Low" },
  { key: "out", label: "Out" },
];

export const PRESET_SHELVES = ["Pantry", "Fridge", "Freezer", "Bathroom", "Cleaning"];

export function isShelf(list) {
  return !!(list && list.meta && list.meta.kind === "shelf");
}

export function init(context) {
  ctx = context;
  ctx.$("form-new-shelf").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = ctx.$("new-shelf-name");
    const name = input.value.trim();
    if (!name) return;
    input.value = "";
    await createShelf(name);
  });
}

function shelfLists() {
  return [...ctx.state.lists.values()]
    .filter(isShelf)
    .sort((a, b) => a.position - b.position);
}

function itemsOn(shelfId) {
  return [...ctx.state.items.values()]
    .filter((i) => i.list_id === shelfId)
    .sort((a, b) => a.position - b.position);
}

function stockOf(item) {
  return item.payload.stock || "plenty";
}

/* The open (not yet bought) shopping-list entry a shelf item created, if any. */
function openShoppingEntry(shelfItem) {
  for (const item of ctx.state.items.values()) {
    if (item.payload.from_shelf === shelfItem.id && !item.payload.checked) return item;
  }
  return null;
}

async function savePayload(item, payload) {
  const previous = item.payload;
  item.payload = payload;
  const enc = crypto.encryptContent(payload);
  try {
    await ctx.sendOrQueue("PUT", "/api/items/" + item.id, {
      encrypted_payload: enc.ciphertext,
      nonce: enc.nonce,
    });
    return true;
  } catch {
    item.payload = previous;
    ctx.toast("Could not save that change.");
    return false;
  }
}

export async function createShelf(name) {
  return ctx.createList(name, { kind: "shelf" });
}

export async function addToShelf(shelfId, name, stock = "plenty") {
  const id = await ctx.addItem(name, { listId: shelfId, extra: { stock }, quiet: true });
  const item = id && ctx.state.items.get(id);
  if (item && stock !== "plenty") await linkToShopping(item, { quiet: true });
  ctx.render();
  return id;
}

async function linkToShopping(shelfItem, { quiet = false } = {}) {
  if (openShoppingEntry(shelfItem)) return;
  const list = ctx.shoppingLists()[0];
  if (!list) return;
  const shelf = ctx.state.lists.get(shelfItem.list_id);
  await ctx.addItem(shelfItem.payload.name || "Item", {
    listId: list.id,
    // Category groups the shopping list by where the item lives at home.
    extra: { from_shelf: shelfItem.id, category: (shelf && shelf.meta.name) || "" },
    quiet: true,
  });
  if (!quiet) ctx.toast(`Added ${shelfItem.payload.name} to ${list.meta.name || "your list"}.`);
}

export async function setStock(item, level) {
  if (stockOf(item) === level) return;
  const ok = await savePayload(item, { ...item.payload, stock: level });
  if (!ok) return ctx.render();
  ctx.announce(`${item.payload.name}: ${level}`);
  if (level === "plenty") {
    // Restocked by hand: the shopping entry is no longer needed.
    const entry = openShoppingEntry(item);
    if (entry) await ctx.deleteItem(entry);
  } else {
    await linkToShopping(item);
  }
  ctx.render();
}

/* Called when a shopping-list entry that came from a shelf is ticked off as bought. */
export async function restockFrom(shoppingItem) {
  const shelfItem = ctx.state.items.get(shoppingItem.payload.from_shelf);
  if (!shelfItem || stockOf(shelfItem) === "plenty") return;
  const ok = await savePayload(shelfItem, { ...shelfItem.payload, stock: "plenty" });
  if (!ok) return;
  const shelf = ctx.state.lists.get(shelfItem.list_id);
  ctx.toast(`${shelfItem.payload.name} is back on the ${(shelf && shelf.meta.name) || "shelf"}.`);
}

/* ---------- rendering ---------- */

export function render() {
  const { el } = ctx;
  const shelves = shelfLists();
  const all = shelves.flatMap((s) => itemsOn(s.id));
  const low = all.filter((i) => stockOf(i) === "low").length;
  const out = all.filter((i) => stockOf(i) === "out").length;

  const hero = ctx.$("shelf-hero");
  hero.replaceChildren();
  if (all.length) {
    const needs = low + out;
    hero.appendChild(
      el("div", { class: "hero hero-persimmon arch-card" }, [
        el("div", { class: "hero-label", text: "Running low" }),
        el("div", {
          class: "hero-big",
          text: needs ? `${needs} ${needs === 1 ? "thing" : "things"}` : "All stocked",
        }),
        el("div", {
          class: "hero-sub",
          text: needs
            ? [low && `${low} low`, out && `${out} out`].filter(Boolean).join(" · ") +
              " · already on your shopping list"
            : `${all.length} items across ${shelves.length} shelves`,
        }),
      ])
    );
  }

  const container = ctx.$("shelves");
  container.replaceChildren();
  if (!shelves.length) {
    container.appendChild(renderSetup());
    return;
  }
  for (const shelf of shelves) container.appendChild(renderShelf(shelf));
}

function renderSetup() {
  const { el } = ctx;
  const presets = el(
    "div",
    { class: "shelf-presets" },
    PRESET_SHELVES.map((name) => {
      const b = el("button", { class: "chip-btn", type: "button", text: "+ " + name });
      b.addEventListener("click", async () => {
        b.disabled = true;
        await createShelf(name);
      });
      return b;
    })
  );
  return el("div", { class: "empty shelf-setup" }, [
    el("p", { class: "shelf-setup-title", text: "Set up your shelves" }),
    el("p", {
      class: "muted",
      text: "Add the places you keep things. Mark what's running low and it goes straight on the shopping list.",
    }),
    presets,
  ]);
}

function renderShelf(shelf) {
  const { el } = ctx;
  const items = itemsOn(shelf.id);
  const needs = items.filter((i) => stockOf(i) !== "plenty").length;

  const head = el("div", { class: "shelf-head" }, [
    el("h3", { class: "shelf-name", text: shelf.meta.name || "Shelf" }),
    el("span", { class: "cat-count", text: `(${items.length})` }),
    needs ? el("span", { class: "chip chip-amber", text: `${needs} to buy` }) : null,
  ]);

  const rows = el(
    "ul",
    { class: "shelf-items" },
    items.map((item) => renderShelfItem(item))
  );

  const input = el("input", {
    type: "text",
    autocomplete: "off",
    placeholder: "Add to " + (shelf.meta.name || "this shelf"),
  });
  input.setAttribute("aria-label", "Add an item to " + (shelf.meta.name || "this shelf"));
  const form = el("form", { class: "shelf-add" }, [
    input,
    el("button", { class: "btn btn-compact btn-outline", type: "submit", text: "Add" }),
  ]);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name) return;
    input.value = "";
    await addToShelf(shelf.id, name);
    // Keep focus for quick entry after the re-render.
    const again = [...ctx.$("shelves").querySelectorAll(".shelf")].find(
      (n) => n.dataset.id === shelf.id
    );
    if (again) again.querySelector(".shelf-add input").focus();
  });

  const card = el("section", { class: "card shelf" }, [head, rows, form]);
  card.dataset.id = shelf.id;
  return card;
}

function renderShelfItem(item) {
  const { el } = ctx;
  const level = stockOf(item);
  const seg = el(
    "div",
    { class: "stock", role: "group" },
    STOCK.map((s) => {
      const b = el("button", {
        class: "stock-btn stock-" + s.key + (level === s.key ? " on" : ""),
        type: "button",
        text: s.label,
      });
      b.setAttribute("aria-pressed", level === s.key ? "true" : "false");
      b.addEventListener("click", () => setStock(item, s.key));
      return b;
    })
  );
  seg.setAttribute("aria-label", "Stock level for " + (item.payload.name || "item"));

  const del = el("button", { class: "item-del", type: "button", text: "✕" });
  del.setAttribute("aria-label", "Remove " + (item.payload.name || "item") + " from the shelf");
  del.addEventListener("click", () => {
    if (window.confirm(`Remove ${item.payload.name} from this shelf?`)) ctx.deleteItem(item);
  });

  const li = el("li", { class: "shelf-item" + (level !== "plenty" ? " needs" : "") }, [
    el("span", { class: "shelf-item-name", text: item.payload.name || "Item" }),
    seg,
    del,
  ]);
  return li;
}
