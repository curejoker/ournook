/* features.js: Money, Chores, and Reference tabs (PLAN.md F-078..F-094, F-104..F-106).

   All money math (splits, balances, settle-up) happens here, client-side, over decrypted
   rows (ADR-015): the server cannot add two amounts. Row types live inside the encrypted
   payload. Amounts are integer cents; never floats. The visual language mirrors
   mockups/index.html (heroes, chips, category squares, eyebrows). */

import * as crypto from "./crypto.js";
import { request } from "./sync.js";

let ctx = null; // { state, $, el, toast, showView, sendOrQueue, getRoster, memberName, render }

export function init(context) {
  ctx = context;
  ctx.$("money-seg").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    ctx.state.moneySeg = btn.dataset.seg;
    renderMoney();
  });
  ctx.$("btn-settle").addEventListener("click", () => {
    ctx.state.moneySeg = "balances";
    renderMoney();
  });
  ctx.$("btn-add-expense").addEventListener("click", () => openMoneyForm("expense"));
  ctx.$("btn-add-bill").addEventListener("click", () => openMoneyForm("bill"));
  ctx.$("money-form-back").addEventListener("click", () => ctx.showView("app"));
  ctx.$("form-money").addEventListener("submit", submitMoneyForm);
  ctx.$("money-split-mode").addEventListener("change", renderSplitInputs);
  ctx.$("money-amount").addEventListener("input", renderSplitInputs);
  ctx.$("btn-add-chore").addEventListener("click", openChoreForm);
  ctx.$("chore-form-back").addEventListener("click", () => ctx.showView("app"));
  ctx.$("form-chore").addEventListener("submit", submitChoreForm);
  ctx.$("reference-back").addEventListener("click", () => ctx.showView("app"));
  ctx.$("form-note").addEventListener("submit", saveNote);
  ctx.$("form-contact").addEventListener("submit", addContact);
  ctx.$("btn-export").addEventListener("click", exportCsv);
}

/* ---------- shared helpers ---------- */

const AV_COLORS = ["av-persimmon", "av-jade", "av-cobalt", "av-orchid", "av-amber"];

export function avatarFor(userId, index) {
  const name = ctx.memberName(userId);
  return ctx.el("span", {
    class: "av " + AV_COLORS[index % AV_COLORS.length],
    text: (name[0] || "?").toUpperCase(),
    title: name,
  });
}

function memberIndex(userId) {
  return Math.max(0, (ctx.state.roster || []).findIndex((m) => m.user_id === userId));
}

function money(cents) {
  return "$" + (cents / 100).toFixed(2);
}

function parseCents(text) {
  const value = Math.round(parseFloat(String(text).replace(/[^0-9.]/g, "")) * 100);
  return Number.isFinite(value) && value > 0 ? value : null;
}

function rowsOf(map, type) {
  return [...map.values()].filter((r) => r.payload.type === type);
}

async function createRow(table, payload, id) {
  const rowId = id || globalThis.crypto.randomUUID();
  const enc = crypto.encryptContent(payload);
  ctx.state[table].set(rowId, { id: rowId, payload, updated_at: null });
  await ctx.sendOrQueue("POST", "/api/" + table, {
    id: rowId,
    encrypted_payload: enc.ciphertext,
    nonce: enc.nonce,
  });
  return rowId;
}

async function updateRow(table, row) {
  const enc = crypto.encryptContent(row.payload);
  await ctx.sendOrQueue("PUT", `/api/${table}/${row.id}`, {
    encrypted_payload: enc.ciphertext,
    nonce: enc.nonce,
  });
}

async function deleteRow(table, id) {
  ctx.state[table].delete(id);
  await ctx.sendOrQueue("DELETE", `/api/${table}/${id}`, undefined);
}

const EYEBROW_ARCH =
  '<svg class="arch" width="15" height="9" viewBox="0 0 16 10" aria-hidden="true"><path d="M1 10 V5 a7 7 0 0 1 14 0 V10" fill="none" stroke="currentColor" stroke-width="2"/></svg>';

function eyebrow(text) {
  const node = ctx.el("h3", { class: "eyebrow" });
  node.innerHTML = EYEBROW_ARCH; // static markup
  node.appendChild(document.createTextNode(" " + text));
  return node;
}

function catSquare(emoji, color) {
  return ctx.el("span", { class: "cat " + (color || "cat-jade"), text: emoji });
}

const CATEGORY_LOOKS = [
  [/rent|mortgage/i, "🏠", "cat-persimmon"],
  [/grocer|food|market/i, "🛒", "cat-jade"],
  [/hydro|electric|power|gas|water|util/i, "⚡", "cat-amber"],
  [/internet|wifi|phone/i, "📶", "cat-cobalt"],
  [/dinner|restaurant|takeout|eat/i, "🍜", "cat-orchid"],
  [/stream|netflix|spotify|subscri/i, "📺", "cat-cobalt"],
];

function lookFor(text) {
  for (const [re, emoji, color] of CATEGORY_LOOKS) if (re.test(text || "")) return [emoji, color];
  return ["🧾", "cat-jade"];
}

/* ---------- money: balances (F-080) ---------- */

/* Pairwise net positions from expenses and settlements. Positive = they owe me. */
export function computeBalances() {
  const me = ctx.state.bundle.user.id;
  const net = new Map(); // counterparty -> cents (positive: owes me)
  const add = (who, cents) => net.set(who, (net.get(who) || 0) + cents);

  for (const row of rowsOf(ctx.state.money, "expense")) {
    const { payer, shares } = normalizeShares(row.payload);
    for (const [member, cents] of Object.entries(shares)) {
      if (member === payer) continue;
      if (payer === me && member !== me) add(member, cents);
      else if (member === me && payer !== me) add(payer, -cents);
    }
  }
  for (const row of rowsOf(ctx.state.money, "settlement")) {
    const { from, to, amount } = row.payload;
    // "from paid to": if they paid me, their debt to me shrinks.
    if (from !== me && to === me) add(from, -amount);
    else if (from === me && to !== me) add(to, amount);
  }
  return net;
}

/* Resolve an expense's per-member shares to integer cents that sum to the total. */
function normalizeShares(payload) {
  const participants = payload.participants || [];
  const total = payload.amount || 0;
  // A crafted/degenerate row with no participants contributes nothing rather than
  // dividing by zero; the expense still lists, it just moves no balances.
  if (!participants.length) return { payer: payload.payer, shares: {} };
  let shares = {};
  if (payload.split && payload.split.mode !== "equal" && payload.split.shares) {
    shares = { ...payload.split.shares };
  } else {
    const base = Math.floor(total / participants.length);
    participants.forEach((member, index) => {
      // Distribute remainder cents to the first members so nothing is lost (F-079).
      shares[member] = base + (index < total - base * participants.length ? 1 : 0);
    });
  }
  return { payer: payload.payer, shares };
}

/* ---------- money: rendering ---------- */

export function renderMoney() {
  const seg = ctx.state.moneySeg || "expenses";
  for (const btn of ctx.$("money-seg").querySelectorAll("button"))
    btn.classList.toggle("on", btn.dataset.seg === seg);

  renderMoneyHero();
  materializeBillInstances();

  const content = ctx.$("money-content");
  content.replaceChildren();
  if (seg === "expenses") renderExpenses(content);
  else if (seg === "bills") renderBills(content);
  else renderBalances(content);

  ctx.$("btn-add-expense").hidden = seg === "bills";
  ctx.$("btn-add-bill").hidden = seg !== "bills";
}

function renderMoneyHero() {
  const hero = ctx.$("money-hero");
  const net = computeBalances();
  let mine = 0;
  const lines = [];
  for (const [member, cents] of [...net.entries()].sort((a, b) => b[1] - a[1])) {
    if (cents === 0) continue;
    mine += cents;
    lines.push(
      cents > 0
        ? `${ctx.memberName(member)} owes you ${money(cents)}`
        : `You owe ${ctx.memberName(member)} ${money(-cents)}`
    );
  }
  hero.replaceChildren(
    ctx.el("div", { class: "hero hero-jade arch-card" }, [
      ctx.el("div", { class: "hero-label", text: "Your balance" }),
      ctx.el("div", {
        class: "hero-big num",
        text: (mine >= 0 ? "+ " : "− ") + money(Math.abs(mine)),
      }),
      ctx.el("div", { class: "hero-sub", text: lines.join(" · ") || "All square." }),
    ])
  );
}

function renderExpenses(content) {
  const expenses = rowsOf(ctx.state.money, "expense").sort(
    (a, b) => (b.payload.date || "").localeCompare(a.payload.date || "")
  );
  const monthTotal = expenses
    .filter((e) => (e.payload.date || "").slice(0, 7) === new Date().toISOString().slice(0, 7))
    .reduce((sum, e) => sum + (e.payload.amount || 0), 0);
  content.appendChild(eyebrow("This month · " + money(monthTotal)));

  const card = ctx.el("div", { class: "card" });
  if (!expenses.length)
    card.appendChild(
      ctx.el("p", { class: "empty muted", text: "No expenses yet. Add the first one below." })
    );
  const me = ctx.state.bundle.user.id;
  for (const row of expenses.slice(0, 50)) {
    const p = row.payload;
    const [emoji, color] = lookFor(p.category || p.desc);
    const { payer, shares } = normalizeShares(p);
    let myDelta = 0;
    if (payer === me) myDelta = (p.amount || 0) - (shares[me] || 0);
    else if (shares[me]) myDelta = -shares[me];

    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", { class: "row-title", text: p.desc || "Expense" }),
      ctx.el("span", {
        class: "row-meta",
        text:
          (payer === me ? "You paid" : ctx.memberName(payer) + " paid") +
          " · split " +
          (p.participants || []).length +
          " way" +
          ((p.participants || []).length === 1 ? "" : "s"),
      }),
    ]);
    const right = ctx.el("span", { class: "row-right" }, [
      ctx.el("span", { class: "num", text: money(p.amount || 0) }),
      myDelta !== 0
        ? ctx.el("span", {
            class: "row-delta " + (myDelta > 0 ? "pos" : "neg"),
            text: (myDelta > 0 ? "+" : "−") + money(Math.abs(myDelta)),
          })
        : null,
    ]);
    const line = ctx.el("div", { class: "moneyline" }, [catSquare(emoji, color), main, right]);
    const attachment = attachmentFor(row.id);
    if (attachment) {
      const view = ctx.el("button", { class: "linkish", type: "button", text: "📎" });
      view.setAttribute("aria-label", "View receipt");
      view.addEventListener("click", () => openAttachment(attachment));
      line.appendChild(view);
    }
    const del = ctx.el("button", { class: "item-del", type: "button", text: "Delete" });
    del.setAttribute("aria-label", "Delete expense " + (p.desc || ""));
    del.addEventListener("click", async () => {
      if (!window.confirm("Delete this expense? Balances will update.")) return;
      await deleteRow("money", row.id);
      renderMoney();
    });
    line.appendChild(del);
    card.appendChild(line);
  }
  content.appendChild(card);
}

function renderBills(content) {
  content.appendChild(eyebrow("Recurring bills"));
  const card = ctx.el("div", { class: "card" });
  const bills = rowsOf(ctx.state.money, "bill");
  if (!bills.length)
    card.appendChild(
      ctx.el("p", { class: "empty muted", text: "No recurring bills yet. Add rent, hydro, internet…" })
    );
  const period = new Date().toISOString().slice(0, 7);
  for (const bill of bills) {
    const p = bill.payload;
    const [emoji, color] = lookFor(p.name);
    const instance = [...ctx.state.money.values()].find(
      (r) =>
        r.payload.type === "bill_instance" &&
        r.payload.bill_id === bill.id &&
        r.payload.period === period
    );
    const paid = instance && instance.payload.paid;
    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", { class: "row-title", text: p.name }),
      ctx.el("span", {
        class: "row-meta",
        text:
          "Due the " + ordinal(p.due_day) + " · " +
          (p.payer === ctx.state.bundle.user.id ? "you front it" : ctx.memberName(p.payer) + " fronts it"),
      }),
    ]);
    const chip = ctx.el("span", { class: paid ? "chip chip-jade" : "chip chip-amber", text: paid ? "Paid" : "Unpaid" });
    const right = ctx.el("span", { class: "row-right" }, [
      ctx.el("span", { class: "num", text: money(p.amount || 0) }),
      chip,
    ]);
    const line = ctx.el("div", { class: "moneyline" }, [catSquare(emoji, color), main, right]);
    if (!paid && instance) {
      const pay = ctx.el("button", { class: "linkish", type: "button", text: "Mark paid" });
      pay.addEventListener("click", () => markBillPaid(bill, instance));
      line.appendChild(pay);
    }
    const del = ctx.el("button", { class: "item-del", type: "button", text: "Delete" });
    del.setAttribute("aria-label", "Delete bill " + p.name);
    del.addEventListener("click", async () => {
      if (!window.confirm("Delete this recurring bill?")) return;
      await deleteRow("money", bill.id);
      renderMoney();
    });
    line.appendChild(del);
    card.appendChild(line);
  }
  content.appendChild(card);
}

function renderBalances(content) {
  content.appendChild(eyebrow("Who owes whom"));
  const card = ctx.el("div", { class: "card" });
  const net = computeBalances();
  const entries = [...net.entries()].filter(([, cents]) => cents !== 0);
  if (!entries.length)
    card.appendChild(ctx.el("p", { class: "empty muted", text: "All square. Nothing to settle." }));
  for (const [member, cents] of entries.sort((a, b) => b[1] - a[1])) {
    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", {
        class: "row-title",
        text:
          cents > 0
            ? ctx.memberName(member) + " owes you " + money(cents)
            : "You owe " + ctx.memberName(member) + " " + money(-cents),
      }),
    ]);
    const settle = ctx.el("button", { class: "btn btn-outline btn-compact", type: "button", text: "Record payment" });
    settle.addEventListener("click", async () => {
      const suggestion = money(Math.abs(cents)).slice(1);
      const raw = window.prompt("How much was paid?", suggestion);
      if (raw === null) return;
      const amount = parseCents(raw);
      if (!amount) return ctx.toast("Enter an amount like 12.50");
      const payload = {
        type: "settlement",
        from: cents > 0 ? member : ctx.state.bundle.user.id,
        to: cents > 0 ? ctx.state.bundle.user.id : member,
        amount,
        date: new Date().toISOString().slice(0, 10),
      };
      await createRow("money", payload);
      ctx.toast("Payment recorded.");
      renderMoney();
    });
    card.appendChild(ctx.el("div", { class: "moneyline" }, [avatarFor(member, memberIndex(member)), main, settle]));
  }
  content.appendChild(card);
}

function ordinal(n) {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

/* Deterministic monthly instances (F-082, F-083): every member's client computes the same
   instance id, so whoever opens the app first creates it and the rest dedupe. */
function materializeBillInstances() {
  const period = new Date().toISOString().slice(0, 7);
  for (const bill of rowsOf(ctx.state.money, "bill")) {
    const id = crypto.deterministicId("bill:" + bill.id + ":" + period);
    if (ctx.state.money.has(id)) continue;
    const due = period + "-" + String(Math.min(bill.payload.due_day || 1, 28)).padStart(2, "0");
    createRow(
      "money",
      { type: "bill_instance", bill_id: bill.id, period, due_date: due, paid: false },
      id
    );
  }
}

async function markBillPaid(bill, instance) {
  if (!window.confirm("Mark " + bill.payload.name + " paid and split it with the household?"))
    return;
  instance.payload = { ...instance.payload, paid: true };
  await updateRow("money", instance);
  const participants = (ctx.state.roster || []).map((m) => m.user_id);
  await createRow("money", {
    type: "expense",
    desc: bill.payload.name,
    amount: bill.payload.amount,
    payer: bill.payload.payer || ctx.state.bundle.user.id,
    participants: participants.length ? participants : [ctx.state.bundle.user.id],
    split: { mode: "equal" },
    category: bill.payload.name,
    date: new Date().toISOString().slice(0, 10),
  });
  ctx.toast(bill.payload.name + " marked paid.");
  renderMoney();
}

/* ---------- money: add expense / bill form (F-078, F-079, F-082) ---------- */

let moneyFormKind = "expense";

async function openMoneyForm(kind) {
  moneyFormKind = kind;
  await ctx.getRoster();
  ctx.$("money-form-title").textContent = kind === "bill" ? "Add a bill" : "Add an expense";
  ctx.$("money-desc").value = "";
  ctx.$("money-amount").value = "";
  ctx.$("money-bill-fields").hidden = kind !== "bill";
  ctx.$("money-expense-fields").hidden = kind === "bill";
  ctx.$("money-attachment").value = "";

  const payerSel = ctx.$("money-payer");
  payerSel.replaceChildren(
    ...(ctx.state.roster || []).map((m) =>
      ctx.el("option", {
        value: m.user_id,
        text: m.user_id === ctx.state.bundle.user.id ? "You" : m.email,
      })
    )
  );
  payerSel.value = ctx.state.bundle.user.id;

  const parts = ctx.$("money-participants");
  parts.replaceChildren(
    ...(ctx.state.roster || []).map((m) => {
      const input = ctx.el("input", { type: "checkbox", id: "mp-" + m.user_id });
      input.value = m.user_id;
      input.checked = true;
      input.addEventListener("change", renderSplitInputs);
      return ctx.el("label", { class: "assignee-option" }, [
        input,
        ctx.el("span", { text: m.user_id === ctx.state.bundle.user.id ? "You" : m.email }),
      ]);
    })
  );
  renderSplitInputs();
  ctx.showView("money-form");
}

function selectedParticipants() {
  return [...ctx.$("money-participants").querySelectorAll("input:checked")].map((i) => i.value);
}

/* Per-member inputs for exact / percentage / by-assignment splits (F-079). */
function renderSplitInputs() {
  const mode = ctx.$("money-split-mode").value;
  const box = ctx.$("money-split-inputs");
  box.replaceChildren();
  if (moneyFormKind === "bill" || mode === "equal") return;
  for (const member of selectedParticipants()) {
    const input = ctx.el("input", { type: "text", inputmode: "decimal", id: "ms-" + member });
    input.placeholder = mode === "percent" ? "%" : "$";
    box.appendChild(
      ctx.el("label", { class: "split-row" }, [
        ctx.el("span", { text: ctx.memberName(member) }),
        input,
      ])
    );
  }
}

async function submitMoneyForm(event) {
  event.preventDefault();
  const desc = ctx.$("money-desc").value.trim();
  const amount = parseCents(ctx.$("money-amount").value);
  if (!desc || !amount) return ctx.toast("Give it a name and an amount like 12.50.");

  if (moneyFormKind === "bill") {
    const dueDay = Math.min(Math.max(parseInt(ctx.$("money-due-day").value || "1", 10), 1), 28);
    await createRow("money", {
      type: "bill",
      name: desc,
      amount,
      due_day: dueDay,
      payer: ctx.$("money-payer").value,
    });
    ctx.toast("Bill added.");
  } else {
    const participants = selectedParticipants();
    if (!participants.length) return ctx.toast("Pick at least one person.");
    const mode = ctx.$("money-split-mode").value;
    let split = { mode: "equal" };
    if (mode !== "equal") {
      const shares = {};
      let assigned = 0;
      for (const member of participants) {
        const raw = ctx.$("ms-" + member).value;
        const value = parseFloat(raw || "0");
        if (!Number.isFinite(value) || value < 0) return ctx.toast("Check the split values.");
        const cents = mode === "percent" ? Math.round((amount * value) / 100) : Math.round(value * 100);
        shares[member] = cents;
        assigned += cents;
      }
      if (mode === "percent") {
        // Rounding drift lands on the FIRST PARTICIPANT so shares always sum to the
        // total (F-079). Never the payer: a non-participant payer owes nothing, and
        // adding them to shares would corrupt their delta and lose the drift cents.
        shares[participants[0]] = (shares[participants[0]] || 0) + (amount - assigned);
      } else if (assigned !== amount) {
        return ctx.toast("The split must add up to " + money(amount) + ".");
      }
      split = { mode, shares };
    }
    const expenseId = await createRow("money", {
      type: "expense",
      desc,
      amount,
      payer: ctx.$("money-payer").value,
      participants,
      split,
      category: ctx.$("money-category").value.trim(),
      date: new Date().toISOString().slice(0, 10),
    });
    const file = ctx.$("money-attachment").files[0];
    if (file) await uploadAttachment(file, "money", expenseId);
    ctx.toast("Expense added.");
  }
  ctx.showView("app");
  renderMoney();
}

/* ---------- attachments (F-104..F-106) ---------- */

function attachmentFor(parentId) {
  return [...ctx.state.attachments.values()].find(
    (a) => a.parent_id === parentId && a.uploaded
  );
}

async function uploadAttachment(file, parentType, parentId) {
  if (file.size > 10000000) return ctx.toast("That file is too large (10 MB max).");
  try {
    const { ciphertext, encrypted_meta, nonce, meta } = await crypto.encryptFile(file);
    const id = globalThis.crypto.randomUUID();
    await request("POST", "/api/attachments", {
      id,
      parent_type: parentType,
      parent_id: parentId,
      encrypted_meta,
      nonce,
      size_bytes: ciphertext.length,
    });
    const csrf = (document.cookie.match(/nook_csrf=([^;]*)/) || [])[1] || "";
    const resp = await fetch(`/api/attachments/${id}/blob`, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream", "X-Nook-CSRF": csrf },
      body: ciphertext,
    });
    if (!resp.ok) throw new Error("upload_failed");
    // Store the FULL envelope (incl. key + header) so the receipt opens immediately,
    // before any sync refreshes this row from the server.
    ctx.state.attachments.set(id, {
      id,
      parent_type: parentType,
      parent_id: parentId,
      meta,
      uploaded: 1,
    });
    ctx.toast("Receipt attached.");
  } catch (err) {
    ctx.toast(
      err && err.status === 413
        ? "Not enough attachment space left."
        : "Could not attach the file."
    );
  }
}

async function openAttachment(attachment) {
  try {
    const resp = await fetch(`/api/attachments/${attachment.id}/blob`, {
      credentials: "same-origin",
    });
    if (!resp.ok) throw new Error("download_failed");
    const ciphertext = new Uint8Array(await resp.arrayBuffer());
    const meta = attachment.meta;
    const blob = crypto.decryptFile(ciphertext, meta);
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch {
    ctx.toast("Could not open the attachment.");
  }
}

/* ---------- chores (F-089..F-091) ---------- */

export function renderChores() {
  const chores = rowsOf(ctx.state.chores, "chore");
  const done = rowsOf(ctx.state.chores, "chore_done").sort(
    (a, b) => (b.payload.ts || 0) - (a.payload.ts || 0)
  );

  const hero = ctx.$("chore-hero");
  const mine = chores.find((c) => whoseTurn(c, done) === ctx.state.bundle.user.id);
  hero.replaceChildren(
    ctx.el("div", { class: "hero hero-persimmon arch-card" }, [
      ctx.el("div", { class: "hero-label", text: mine ? "Your turn" : "Chores" }),
      ctx.el("div", { class: "hero-big", text: mine ? mine.payload.name : "Nothing on you" }),
      ctx.el("div", {
        class: "hero-sub",
        text: mine
          ? capitalize(cadenceLabel(mine.payload.cadence_days))
          : chores.length
            ? "You're covered this round."
            : "Add the first chore below.",
      }),
    ])
  );

  const list = ctx.$("chore-list");
  list.replaceChildren();
  if (!chores.length)
    list.appendChild(ctx.el("p", { class: "empty muted", text: "No chores yet." }));
  for (const chore of chores) {
    const turn = whoseTurn(chore, done);
    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", { class: "row-title", text: chore.payload.name }),
      ctx.el("span", { class: "row-meta" }, [
        ctx.el("span", { class: "chip chip-soft", text: cadenceLabel(chore.payload.cadence_days) }),
        ctx.el("span", {
          text:
            " " + (turn === ctx.state.bundle.user.id ? "Your turn" : ctx.memberName(turn) + "'s turn"),
        }),
      ]),
    ]);
    const doneBtn = ctx.el("button", { class: "btn btn-outline btn-compact", type: "button", text: "Done" });
    doneBtn.addEventListener("click", async () => {
      await createRow("chores", {
        type: "chore_done",
        chore_id: chore.id,
        by: ctx.state.bundle.user.id,
        name: chore.payload.name,
        ts: Date.now(),
      });
      ctx.toast("Nice. " + chore.payload.name + " done.");
      renderChores();
    });
    const del = ctx.el("button", { class: "item-del", type: "button", text: "Delete" });
    del.setAttribute("aria-label", "Delete chore " + chore.payload.name);
    del.addEventListener("click", async () => {
      if (!window.confirm("Delete this chore?")) return;
      await deleteRow("chores", chore.id);
      renderChores();
    });
    list.appendChild(
      ctx.el("div", { class: "moneyline" }, [avatarFor(turn, memberIndex(turn)), main, doneBtn, del])
    );
  }

  const log = ctx.$("chore-log");
  log.replaceChildren();
  if (!done.length)
    log.appendChild(ctx.el("p", { class: "empty muted", text: "Nothing done yet. No judgement." }));
  for (const entry of done.slice(0, 8)) {
    log.appendChild(
      ctx.el("div", { class: "moneyline" }, [
        avatarFor(entry.payload.by, memberIndex(entry.payload.by)),
        ctx.el("span", { class: "row-main" }, [
          ctx.el("span", { class: "row-title", text: entry.payload.name || "Chore" }),
          ctx.el("span", {
            class: "row-meta",
            text:
              ctx.memberName(entry.payload.by) + " · " + new Date(entry.payload.ts).toLocaleDateString(),
          }),
        ]),
      ])
    );
  }
}

function capitalize(text) {
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function cadenceLabel(days) {
  if (!days || days >= 9000) return "once";
  if (days === 1) return "daily";
  if (days === 7) return "weekly";
  if (days === 14) return "every 2 weeks";
  if (days === 30) return "monthly";
  return "every " + days + " days";
}

/* Round-robin: completions count modulo the rotation (F-090). */
function whoseTurn(chore, allDone) {
  const rotation = chore.payload.rotation || [];
  if (!rotation.length) return chore.payload.created_by || ctx.state.bundle.user.id;
  const count = allDone.filter((d) => d.payload.chore_id === chore.id).length;
  return rotation[count % rotation.length];
}

async function openChoreForm() {
  await ctx.getRoster();
  ctx.$("chore-name").value = "";
  ctx.showView("chore-form");
}

async function submitChoreForm(event) {
  event.preventDefault();
  const name = ctx.$("chore-name").value.trim();
  if (!name) return;
  const cadence = parseInt(ctx.$("chore-cadence").value, 10);
  await createRow("chores", {
    type: "chore",
    name,
    cadence_days: cadence,
    rotation: (ctx.state.roster || []).map((m) => m.user_id),
    created_by: ctx.state.bundle.user.id,
  });
  ctx.toast("Chore added.");
  ctx.showView("app");
  renderChores();
}

/* ---------- reference: house notes + contacts (F-092, F-093) ---------- */

export function renderReference() {
  const note = rowsOf(ctx.state.reference, "note")[0];
  ctx.$("note-text").value = note ? note.payload.text : "";

  const list = ctx.$("contact-list");
  list.replaceChildren();
  const contacts = rowsOf(ctx.state.reference, "contact");
  ctx.$("no-contacts").hidden = contacts.length > 0;
  for (const contact of contacts) {
    const [emoji, color] = lookFor(contact.payload.name);
    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", { class: "row-title", text: contact.payload.name }),
      ctx.el("span", { class: "row-meta", text: contact.payload.value }),
    ]);
    const del = ctx.el("button", { class: "item-del", type: "button", text: "Delete" });
    del.setAttribute("aria-label", "Delete contact " + contact.payload.name);
    del.addEventListener("click", async () => {
      await deleteRow("reference", contact.id);
      renderReference();
    });
    list.appendChild(ctx.el("div", { class: "moneyline" }, [catSquare(emoji, color), main, del]));
  }
}

async function saveNote(event) {
  event.preventDefault();
  const text = ctx.$("note-text").value.trim();
  const existing = rowsOf(ctx.state.reference, "note")[0];
  if (existing) {
    existing.payload = { ...existing.payload, text };
    await updateRow("reference", existing);
  } else {
    await createRow("reference", { type: "note", text });
  }
  ctx.toast("House notes saved.");
}

async function addContact(event) {
  event.preventDefault();
  const name = ctx.$("contact-name").value.trim();
  const value = ctx.$("contact-value").value.trim();
  if (!name || !value) return;
  ctx.$("contact-name").value = "";
  ctx.$("contact-value").value = "";
  await createRow("reference", { type: "contact", name, value });
  renderReference();
}

/* ---------- export (F-088) ---------- */

function exportCsv() {
  const rows = [["date", "type", "description", "amount", "payer", "participants"]];
  for (const row of rowsOf(ctx.state.money, "expense"))
    rows.push([
      row.payload.date || "",
      "expense",
      row.payload.desc || "",
      (row.payload.amount / 100).toFixed(2),
      ctx.memberName(row.payload.payer),
      (row.payload.participants || []).map(ctx.memberName).join("; "),
    ]);
  for (const row of rowsOf(ctx.state.money, "settlement"))
    rows.push([
      row.payload.date || "",
      "settlement",
      ctx.memberName(row.payload.from) + " paid " + ctx.memberName(row.payload.to),
      (row.payload.amount / 100).toFixed(2),
      ctx.memberName(row.payload.from),
      "",
    ]);
  const csv = rows
    .map((cells) => cells.map((c) => '"' + String(c).replaceAll('"', '""') + '"').join(","))
    .join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "nook-expenses.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

/* ---------- automations (F-098..F-103; ADR-016) ----------
   The rule (what to do) is ciphertext; interval/next_run/enabled are the plaintext
   schedule references the cron needs. Due occurrences materialize HERE, client-side,
   with deterministic per-occurrence ids, so any member's device does the work exactly
   once no matter how many of them open the app. */

export function initAutomations() {
  ctx.$("btn-automations").addEventListener("click", () => {
    renderAutomations();
    ctx.showView("automations");
  });
  ctx.$("automations-back").addEventListener("click", () => ctx.showView("app"));
  ctx.$("form-automation").addEventListener("submit", submitAutomationForm);
  ctx.$("auto-kind").addEventListener("change", () => {
    ctx.$("auto-items-fields").hidden = ctx.$("auto-kind").value !== "items";
  });
}

function cadenceFromSeconds(seconds) {
  if (seconds === 86400) return "daily";
  if (seconds === 604800) return "weekly";
  if (seconds === 1209600) return "every 2 weeks";
  if (seconds === 2592000) return "monthly";
  return "every " + Math.round(seconds / 86400) + " days";
}

/* Add the automation's items to its list under deterministic occurrence ids (F-101).
   occurrence = "manual:<uuid>" for run-now (F-102), or the schedule index for due runs. */
async function materializeItems(automation, occurrence) {
  const action = automation.payload.action || {};
  if (!ctx.state.lists.has(action.list_id)) return 0;
  let added = 0;
  for (const [n, name] of (action.items || []).entries()) {
    const id = crypto.deterministicId("auto:" + automation.id + ":" + occurrence + ":" + n);
    if (ctx.state.items.has(id)) continue;
    const payload = { name, qty: 1, notes: "", checked: false };
    const enc = crypto.encryptContent(payload);
    ctx.state.items.set(id, {
      id,
      list_id: action.list_id,
      position: 1000 + n,
      payload,
      updated_at: null,
    });
    await ctx.sendOrQueue("POST", "/api/items", {
      id,
      list_id: action.list_id,
      encrypted_payload: enc.ciphertext,
      nonce: enc.nonce,
    });
    added += 1;
  }
  return added;
}

/* Materialize every due occurrence since the anchor (F-101). Runs after each sync; safe
   to run on every device because the occurrence ids are deterministic. */
export async function materializeAutomations() {
  for (const automation of ctx.state.automations.values()) {
    if (!automation.enabled) continue;
    const action = automation.payload.action || {};
    if (action.kind !== "items") continue;
    const anchor = automation.payload.anchor || 0;
    const index = Math.floor((Date.now() - anchor) / (automation.interval_seconds * 1000));
    // The first SCHEDULED occurrence is one interval after creation (matching next_run);
    // index 0 is the creation moment itself, which "run now" covers on demand. Only the
    // latest due index materializes, so a long absence yields one batch, not a backlog.
    if (index < 1) continue;
    await materializeItems(automation, index);
  }
}

export function renderAutomations() {
  const list = ctx.$("automation-list");
  list.replaceChildren();
  const automations = [...ctx.state.automations.values()];
  ctx.$("no-automations").hidden = automations.length > 0;

  // Target-list options for the form.
  const listSel = ctx.$("auto-list");
  listSel.replaceChildren(
    ...[...ctx.state.lists.values()]
      .sort((a, b) => a.position - b.position)
      .map((l) => ctx.el("option", { value: l.id, text: l.meta.name || "Untitled" }))
  );

  for (const automation of automations) {
    const action = automation.payload.action || {};
    const meta = [
      cadenceFromSeconds(automation.interval_seconds),
      automation.last_run ? "last ran " + automation.last_run.slice(0, 10) : "never run",
      "next " + (automation.next_run || "").slice(0, 10),
    ];
    const main = ctx.el("span", { class: "row-main" }, [
      ctx.el("span", { class: "row-title" }, [
        ctx.el("span", { text: automation.payload.name || "Automation" }),
        automation.enabled ? null : ctx.el("span", { class: "chip chip-soft", text: "Paused" }),
      ]),
      ctx.el("span", { class: "row-meta", text: meta.join(" · ") }),
    ]);

    const run = ctx.el("button", { class: "linkish", type: "button", text: "Run now" });
    run.addEventListener("click", async () => {
      if (action.kind !== "items") {
        ctx.toast("Reminders fire by email on their schedule; nothing to run by hand.");
        return;
      }
      run.disabled = true; // a double-tap must not produce a second batch
      try {
        const added = await materializeItems(automation, "manual:" + globalThis.crypto.randomUUID());
        ctx.toast(added ? added + " item(s) added." : "Nothing to add right now.");
        ctx.render();
      } finally {
        run.disabled = false;
      }
    });

    const pause = ctx.el("button", {
      class: "linkish",
      type: "button",
      text: automation.enabled ? "Pause" : "Resume",
    });
    pause.addEventListener("click", async () => {
      automation.enabled = automation.enabled ? 0 : 1;
      await ctx.sendOrQueue("PUT", "/api/automations/" + automation.id, {
        enabled: !!automation.enabled,
      });
      renderAutomations();
    });

    const del = ctx.el("button", { class: "item-del", type: "button", text: "Delete" });
    del.setAttribute("aria-label", "Delete automation " + (automation.payload.name || ""));
    del.addEventListener("click", async () => {
      if (!window.confirm("Delete this automation?")) return;
      ctx.state.automations.delete(automation.id);
      await ctx.sendOrQueue("DELETE", "/api/automations/" + automation.id, undefined);
      renderAutomations();
    });

    list.appendChild(
      ctx.el("div", { class: "moneyline automation-row" }, [
        catSquare("⏰", "cat-orchid"),
        main,
        // Actions get their own row so the name keeps the full width on phones.
        ctx.el("span", { class: "row-actions" }, [run, pause, del]),
      ])
    );
  }
}

async function submitAutomationForm(event) {
  event.preventDefault();
  const name = ctx.$("auto-name").value.trim();
  const kind = ctx.$("auto-kind").value;
  if (!name) return ctx.toast("Give the automation a name.");

  const action = { kind };
  if (kind === "items") {
    action.list_id = ctx.$("auto-list").value;
    action.items = ctx
      .$("auto-items")
      .value.split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    if (!action.list_id || !action.items.length)
      return ctx.toast("Pick a list and add at least one item line.");
  }

  const interval = parseInt(ctx.$("auto-cadence").value, 10);
  const payload = { type: "automation", name, action, anchor: Date.now() };
  const enc = crypto.encryptContent(payload);
  const id = globalThis.crypto.randomUUID();
  const nextRun = new Date(Date.now() + interval * 1000).toISOString();
  const body = {
    id,
    encrypted_payload: enc.ciphertext,
    nonce: enc.nonce,
    interval_seconds: interval,
    next_run: nextRun,
    remind: kind === "reminder" ? true : ctx.$("auto-remind").checked,
  };
  ctx.state.automations.set(id, {
    id,
    payload,
    interval_seconds: interval,
    next_run: nextRun,
    last_run: null,
    enabled: 1,
    remind: body.remind ? 1 : 0,
  });
  await ctx.sendOrQueue("POST", "/api/automations", body);
  ctx.$("auto-name").value = "";
  ctx.$("auto-items").value = "";
  ctx.toast("Automation added.");
  renderAutomations();
}
