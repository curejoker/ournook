/* app.js: UI shell (BEST_PRACTICES.md §4, STYLE.md §8–9). Mobile-first, bottom-anchored
   quick-add. Renders only after client-side decryption; all user content goes through
   textContent (never innerHTML) so a decrypted name can never inject markup. */

import * as crypto from "./crypto.js";
import * as features from "./features.js";
import * as shelves from "./shelves.js";
import * as store from "./store.js";
import { api, request } from "./sync.js";
import * as webauthn from "./webauthn.js";

const $ = (id) => document.getElementById(id);

/* True only on the static GitHub Pages demo, where static/js/demo-server.js stands in for
   the server (F-114). The Flask app never loads that file, so this is false there. */
const isDemo = () => !!globalThis.NOOK_DEMO;

const state = {
  bundle: null, // server key bundle (ciphertext + references)
  email: "",
  lists: new Map(), // id -> { id, position, meta, updated_at }
  items: new Map(), // id -> { id, list_id, position, payload, updated_at }
  comments: new Map(), // id -> { id, item_id, payload, created_at }
  money: new Map(), // id -> { id, payload, updated_at } (expense/settlement/bill/bill_instance)
  chores: new Map(), // id -> { id, payload, updated_at } (chore/chore_done)
  reference: new Map(), // id -> { id, payload, updated_at } (note/contact/settings)
  attachments: new Map(), // id -> { id, parent_type, parent_id, meta, uploaded }
  automations: new Map(), // id -> { id, payload, interval_seconds, next_run, last_run, enabled }
  currentListId: null,
  currentItemId: null,
  currentPane: "shelves", // home screen is the virtual shelves (F-112)
  moneySeg: "expenses",
  roster: null, // cached household roster for assignment + author names
  authMode: "login", // 'login' | 'register'
  inviteToken: null, // present when arriving via an invite link
  waitingTimer: null,
  searchQuery: "",
  reorderMode: false,
  onboardingStep: 1, // current step of the tour (F-110)
  onboardingReplay: false, // true when replayed from More (finishing returns to the app)
};

/* ---------- offline-aware sending (F-043) ---------- */

let flushTimer = null;
let flushDelay = 1000;

/* Send a write now, or queue it (ciphertext only) when the network is down. Returns the
   server response, or null when the write was queued for later. */
async function sendOrQueue(method, path, body) {
  try {
    return await request(method, path, body);
  } catch (err) {
    if (err.status !== undefined) throw err; // server said no: a real error
    await store.enqueue(method, path, body);
    scheduleFlush();
    updateNetDot();
    return null;
  }
}

function scheduleFlush(immediate = false) {
  if (flushTimer) return;
  flushTimer = setTimeout(runFlush, immediate ? 0 : flushDelay);
}

async function runFlush() {
  flushTimer = null;
  if (!navigator.onLine) return; // the 'online' listener re-arms us
  let result;
  try {
    result = await store.drainQueue(request);
  } catch {
    result = { sent: 0, remaining: 1 };
  }
  updateNetDot();
  if (result.remaining > 0) {
    flushDelay = Math.min(flushDelay * 2, 60000); // exponential backoff, capped
    scheduleFlush();
  } else {
    flushDelay = 1000;
    if (result.sent > 0 && crypto.hasHousehold()) {
      toast("Back in sync.");
      await syncNow();
    }
  }
}

/* ---------- small helpers ---------- */

function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("aria") || k === "role" || k === "type" || k === "title")
      node.setAttribute(k, v);
    else if (k === "dataset") Object.assign(node.dataset, v);
    else node[k] = v;
  }
  for (const child of [].concat(children)) if (child) node.appendChild(child);
  return node;
}

let toastTimer = null;
function toast(message) {
  const t = $("toast");
  t.textContent = message;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 3200);
}

function showView(name) {
  const views = [
    "view-auth",
    "view-unlock",
    "view-app",
    "view-household",
    "view-waiting",
    "view-security",
    "view-item",
    "view-money-form",
    "view-chore-form",
    "view-reference",
    "view-automations",
    "view-onboarding",
  ];
  for (const id of views) $(id).hidden = id !== "view-" + name;
  if (name !== "waiting" && state.waitingTimer) {
    clearInterval(state.waitingTimer);
    state.waitingTimer = null;
  }
}

/* ---------- boot ---------- */

async function boot() {
  if (!isDemo()) registerServiceWorker(); // the demo has no server to cache against

  wireEvents();
  updateNetDot();
  maybeShowIosHint();
  window.addEventListener("online", () => {
    updateNetDot();
    // Reconnect overrides any pending backoff timer: flush now, not in up to 60s.
    if (flushTimer) {
      clearTimeout(flushTimer);
      flushTimer = null;
    }
    flushDelay = 1000;
    scheduleFlush(true);
  });
  window.addEventListener("offline", updateNetDot);

  // Passkey controls only appear where WebAuthn is available.
  const pk = webauthn.isSupported() && !isDemo(); // passkeys need a real domain
  $("btn-passkey-login").hidden = !pk;
  $("btn-add-passkey").hidden = !pk;
  if (isDemo()) setupDemoMode();

  const params = new URLSearchParams(location.search);
  const magicInvalid = params.get("magic") === "invalid";
  state.inviteToken = params.get("invite");
  if (magicInvalid || state.inviteToken) history.replaceState(null, "", location.pathname);

  await crypto.ready();

  try {
    const bundle = await api.bootstrap();
    if (bundle && bundle.household && isDemo()) {
      // The demo has one shared demo account: go straight back in, no unlock screen.
      showView("auth");
      await openDemo();
      return;
    }
    if (bundle && bundle.household) {
      // A live session wins over an invite link; drop the token so it can never leak
      // into a later registration from this page session.
      state.inviteToken = null;
      state.bundle = bundle;
      state.email = bundle.user.email;
      $("unlock-email").textContent = bundle.user.email;
      updatePasskeyUnlock();
      $("btn-recovery-unlock").hidden = !bundle.wraps.recovery;
      showView("unlock");
      $("unlock-password").focus();
      return;
    }
  } catch (err) {
    if (err.status !== 401) toast("Could not reach the server.");
  }
  if (state.inviteToken) {
    setAuthMode("register");
    showView("auth");
    $("auth-tagline").textContent = "You've been invited. Create your account to join.";
    return;
  }
  if (!magicInvalid && !onboardingSeen()) {
    showOnboarding(false);
    return;
  }
  if (isDemo()) {
    showView("auth");
    await openDemo();
    return;
  }
  setAuthMode("login");
  showView("auth");
  if (magicInvalid) showHint("auth-hint", "That sign-in link was invalid or has expired.");
}

/* ---------- onboarding (F-110) ---------- */

/* First-visit tour, replayable from More. The "seen" flag is a per-device convenience
   (a boolean, not sensitive data); if storage is unavailable the tour simply shows again. */
const ONBOARDING_KEY = "nook-onboarded";
const ONBOARDING_STEPS = 6;

function onboardingSeen() {
  try {
    return localStorage.getItem(ONBOARDING_KEY) === "1";
  } catch {
    return false;
  }
}

function showOnboarding(replay) {
  state.onboardingReplay = replay;
  $("ob-signin").hidden = replay;
  setOnboardingStep(1);
  showView("onboarding");
  window.scrollTo(0, 0);
}

function setOnboardingStep(step) {
  state.onboardingStep = step;
  const view = $("view-onboarding");
  view.dataset.step = String(step);
  let title = null;
  for (const slide of view.querySelectorAll(".ob-slide")) {
    const on = slide.dataset.step === String(step);
    slide.hidden = !on;
    if (on) title = slide.querySelector(".ob-title");
  }
  const last = step === ONBOARDING_STEPS;
  $("ob-back").classList.toggle("ob-invisible", step === 1);
  $("ob-skip").classList.toggle("ob-invisible", last);
  $("ob-next").textContent = last ? (state.onboardingReplay ? "Done" : "Get started") : "Next";
  const bar = $("ob-progress");
  bar.setAttribute("aria-valuenow", String(step));
  bar.setAttribute("aria-valuetext", `Step ${step} of ${ONBOARDING_STEPS}`);
  if (title && !view.hidden) title.focus({ preventScroll: true });
}

function finishOnboarding(mode) {
  try {
    localStorage.setItem(ONBOARDING_KEY, "1");
  } catch {
    /* storage unavailable: the tour shows again next visit, which is harmless */
  }
  if (state.onboardingReplay) {
    showView("app");
    return;
  }
  if (isDemo()) {
    // No accounts in the demo: Get started (or "I already have an account") opens it.
    showView("auth");
    openDemo();
    return;
  }
  setAuthMode(mode);
  showView("auth");
  $("email").focus();
}

/* ---------- dev demo household (F-113) ----------
   The button only exists when the server rendered it (dev mode + DEV_DEMO_BUTTON, never in
   production). It signs in through the normal encrypted login/register flows with a fixed
   demo account, so nothing about key handling is bypassed. */
const DEMO_ACCOUNT = { email: "demo@nook.test", password: "nook-demo-household" };
const DEMO_LABEL_DEV = "Dev: open the demo household";
const DEMO_LABEL_PAGES = "Open the demo household";
const demoLabel = () => (isDemo() ? DEMO_LABEL_PAGES : DEMO_LABEL_DEV);

/* GitHub Pages demo (F-114): relabel the demo buttons, hide what needs a real server
   (email sign-in links), and offer a reset in More. */
function setupDemoMode() {
  for (const b of document.querySelectorAll("[data-dev-demo]")) {
    b.textContent = DEMO_LABEL_PAGES;
    b.classList.add("btn-demo");
  }
  $("btn-magic").hidden = true;
  const reset = $("btn-reset-demo");
  reset.hidden = false;
  reset.addEventListener("click", async () => {
    if (!window.confirm("Reset the demo? Everything you changed goes back to the start.")) return;
    try {
      globalThis.NOOK_DEMO_RESET();
      await store.clearAll();
      localStorage.removeItem(ONBOARDING_KEY);
    } catch {
      /* best effort: a reload still starts fresh in memory */
    }
    crypto.lock();
    location.reload();
  });
}

async function openDemo() {
  const buttons = [...document.querySelectorAll("[data-dev-demo]")];
  for (const b of buttons) {
    b.disabled = true;
    b.textContent = "Opening the demo…";
  }
  const { email, password } = DEMO_ACCOUNT;
  try {
    try {
      const challenge = await api.loginChallenge(email);
      const authKey = crypto.deriveAuthKey(password, challenge.kdf_salt);
      state.bundle = await api.login(email, authKey);
      crypto.unlock(state.bundle, password);
    } catch (err) {
      // 401 is what an account that does not exist yet looks like (decoy salt): create it.
      if (err.status !== 401) throw err;
      crypto.lock();
      state.bundle = await api.register(crypto.createAccount(email, password, null));
    }
    state.email = email;
    try {
      localStorage.setItem(ONBOARDING_KEY, "1");
    } catch {
      /* storage unavailable: harmless */
    }
    state.currentPane = "shelves";
    await enterApp();
    if (![...state.lists.values()].some(shelves.isShelf)) await seedDemo();
    showPane("shelves");
  } catch (err) {
    crypto.lock();
    toast("Could not open the demo. " + messageFor(err, "login"));
  } finally {
    for (const b of buttons) {
      b.disabled = false;
      b.textContent = demoLabel();
    }
  }
}

/* Sample household content for demos: stocked shelves (some low or out, which puts them
   on the shopping list automatically) plus a couple of one-off shopping items. */
async function seedDemo() {
  const plan = [
    ["Pantry", [["Olive oil", "plenty"], ["Basmati rice", "low"], ["Pasta", "plenty"], ["Coffee beans", "out"], ["Peanut butter", "plenty"]]],
    ["Fridge", [["Oat milk", "low"], ["Eggs", "plenty"], ["Greek yogurt", "plenty"], ["Butter", "out"], ["Cheddar", "plenty"]]],
    ["Freezer", [["Frozen peas", "plenty"], ["Dumplings", "low"]]],
    ["Bathroom", [["Toilet paper", "low"], ["Toothpaste", "plenty"], ["Shampoo", "plenty"]]],
    ["Cleaning", [["Dish soap", "plenty"], ["Paper towels", "out"], ["Laundry pods", "plenty"]]],
  ];
  toast("Setting up the demo household…");
  for (const [shelfName, items] of plan) {
    const shelfId = await shelves.createShelf(shelfName);
    if (!shelfId) return;
    for (const [name, stock] of items) await shelves.addToShelf(shelfId, name, stock);
  }
  for (const name of ["Birthday candles", "AA batteries"])
    await addItem(name, { listId: state.currentListId, quiet: true });
  render();
}

function wireOnboarding() {
  $("ob-next").addEventListener("click", () => {
    if (state.onboardingStep < ONBOARDING_STEPS) setOnboardingStep(state.onboardingStep + 1);
    else finishOnboarding("register");
  });
  $("ob-back").addEventListener("click", () => {
    if (state.onboardingStep > 1) setOnboardingStep(state.onboardingStep - 1);
  });
  $("ob-skip").addEventListener("click", () => finishOnboarding("register"));
  $("ob-signin").addEventListener("click", () => finishOnboarding("login"));
  $("btn-tour").addEventListener("click", () => showOnboarding(true));
  for (const b of document.querySelectorAll("[data-dev-demo]")) b.addEventListener("click", openDemo);

  // Swipe between steps, as on a phone onboarding.
  let startX = null;
  const slides = $("view-onboarding").querySelector(".ob-slides");
  slides.addEventListener("touchstart", (e) => (startX = e.touches[0].clientX), { passive: true });
  slides.addEventListener("touchend", (e) => {
    if (startX === null) return;
    const dx = e.changedTouches[0].clientX - startX;
    startX = null;
    if (Math.abs(dx) < 60) return;
    if (dx < 0 && state.onboardingStep < ONBOARDING_STEPS) setOnboardingStep(state.onboardingStep + 1);
    if (dx > 0 && state.onboardingStep > 1) setOnboardingStep(state.onboardingStep - 1);
  });
}

function updatePasskeyUnlock() {
  const prf = (state.bundle && state.bundle.wraps && state.bundle.wraps.prf) || [];
  $("btn-passkey-unlock").hidden = !(prf.length && webauthn.isSupported());
}

function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  navigator.serviceWorker.register("/service-worker.js").catch(() => {
    /* SW is a progressive enhancement; ignore failures */
  });
}

async function updateNetDot() {
  const dot = $("net-dot");
  if (!dot) return;
  const online = navigator.onLine;
  let pending = 0;
  try {
    pending = await store.queueLength();
  } catch {
    /* cache unavailable */
  }
  dot.classList.toggle("dot-offline", !online || pending > 0);
  dot.title = !online
    ? "Offline" + (pending ? ` · ${pending} change(s) waiting` : "")
    : pending
      ? `Syncing ${pending} change(s)`
      : "Online";
}

/* One-time iOS install hint (F-053): Safari has no install prompt, so nudge once. */
function maybeShowIosHint() {
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (!isIos || standalone || localStorage.getItem("nook-a2hs-hint")) return;
  const banner = $("ios-hint");
  banner.hidden = false;
  $("ios-hint-dismiss").addEventListener("click", () => {
    banner.hidden = true;
    localStorage.setItem("nook-a2hs-hint", "1"); // a boolean flag, not sensitive data
  });
}

/* ---------- auth ---------- */

function setAuthMode(mode) {
  state.authMode = mode;
  const register = mode === "register";
  $("auth-submit").textContent = register ? "Create account" : "Sign in";
  $("switch-text").textContent = register ? "Already have an account?" : "New here?";
  $("auth-switch").textContent = register ? "Sign in" : "Create an account";
  $("label-password2").hidden = !register;
  $("password2").hidden = !register;
  $("password").autocomplete = register ? "new-password" : "current-password";
  hideHint("auth-hint");
}

function showHint(id, message) {
  const h = $(id);
  h.textContent = message;
  h.hidden = false;
}
function hideHint(id) {
  $(id).hidden = true;
}

async function handleAuthSubmit(event) {
  event.preventDefault();
  hideHint("auth-hint");
  const email = $("email").value.trim().toLowerCase();
  const password = $("password").value;
  if (!email || !password) return showHint("auth-hint", "Enter your email and password.");

  const submit = $("auth-submit");
  submit.disabled = true;
  submit.textContent = "Working…";
  try {
    if (state.authMode === "register") {
      if (password.length < 8) throw new UserError("Use a password of at least 8 characters.");
      if (password !== $("password2").value) throw new UserError("Passwords do not match.");
      const body = crypto.createAccount(email, password, state.inviteToken);
      state.bundle = await api.register(body);
      state.email = email;
      state.inviteToken = null;
    } else {
      const challenge = await api.loginChallenge(email);
      const authKey = crypto.deriveAuthKey(password, challenge.kdf_salt);
      state.bundle = await api.login(email, authKey);
      crypto.unlock(state.bundle, password);
      state.email = email;
    }
    await enterApp();
  } catch (err) {
    crypto.lock();
    showHint("auth-hint", messageFor(err, state.authMode === "register" ? "register" : "login"));
  } finally {
    // Restore the button without calling setAuthMode(), which would clear the hint above.
    submit.disabled = false;
    submit.textContent = state.authMode === "register" ? "Create account" : "Sign in";
  }
}

async function handleUnlockSubmit(event) {
  event.preventDefault();
  hideHint("unlock-hint");
  const password = $("unlock-password").value;
  if (!password) return;
  try {
    crypto.unlock(state.bundle, password);
    $("unlock-password").value = "";
    await enterApp();
  } catch {
    showHint("unlock-hint", "That password didn’t work. Try again.");
  }
}

class UserError extends Error {}

function messageFor(err, flow) {
  if (err instanceof UserError) return err.message;
  if (err.status === 429) return "Too many attempts. Wait a minute and try again.";
  if (flow === "register" && err.status === 409)
    return "That account could not be created. Try signing in instead.";
  if (flow === "login" && err.status === 401) return "Email or password is incorrect.";
  if (err.status === undefined) return "Could not reach the server. Check your connection.";
  return "Something went wrong. Please try again.";
}

/* ---------- magic link ---------- */

async function handleMagicRequest() {
  hideHint("auth-hint");
  const email = $("email").value.trim().toLowerCase();
  if (!email) return showHint("auth-hint", "Enter your email first.");
  const btn = $("btn-magic");
  btn.disabled = true;
  try {
    const resp = await api.magicRequest(email);
    if (resp && resp.dev_link) {
      // Dev only: the server returned the link, so follow it straight away.
      toast("Dev: opening your sign-in link…");
      window.location.assign(resp.dev_link);
      return;
    }
    toast("If that email has an account, a sign-in link is on its way.");
  } catch (err) {
    showHint(
      "auth-hint",
      err.status === 429 ? "Too many attempts. Wait a minute." : "Could not send the link."
    );
  } finally {
    btn.disabled = false;
  }
}

/* ---------- passkeys (F-005, F-006, F-014) ---------- */

function passkeyError(err) {
  if (err && err.name === "NotAllowedError")
    return "Passkey request was cancelled or timed out.";
  if (err && err.message === "no_prf")
    return "This passkey can’t unlock here (no PRF support on this device).";
  if (err && err.status === 503) return "Passkeys aren’t enabled on this server.";
  return "Couldn’t complete the passkey. Please try again.";
}

// Passkey login from the sign-in screen: one assertion logs in and yields the unlock secret.
async function handlePasskeyLogin() {
  hideHint("auth-hint");
  const email = $("email").value.trim().toLowerCase();
  if (!email) return showHint("auth-hint", "Enter your email first.");
  try {
    const { options, prf } = await api.passkeyLoginOptions(email);
    const { credential, usedId, prfFirst } = await webauthn.getAssertion(options, prf);
    if (!prfFirst) throw new Error("no_prf");
    const bundle = await api.passkeyLoginVerify(credential);
    const wrap = (bundle.wraps.prf || []).find((w) => w.credential_id === usedId);
    if (!wrap) throw new Error("no_prf");
    state.bundle = bundle;
    state.email = bundle.user.email;
    await crypto.unlockWithPrf(bundle, wrap, prfFirst);
    await enterApp();
  } catch (err) {
    crypto.lock();
    showHint("auth-hint", passkeyError(err));
  }
}

// Passkey unlock on a device with a live session: a local assertion (no server round-trip).
async function handlePasskeyUnlock() {
  hideHint("unlock-hint");
  const prfWraps = (state.bundle && state.bundle.wraps && state.bundle.wraps.prf) || [];
  if (!prfWraps.length) return;
  try {
    const options = {
      challenge: webauthn.randomChallengeB64u(),
      allowCredentials: prfWraps.map((w) => ({ type: "public-key", id: w.credential_id })),
      userVerification: "required",
      timeout: 60000,
    };
    const prfSalts = {};
    prfWraps.forEach((w) => (prfSalts[w.credential_id] = w.prf_salt));
    const { usedId, prfFirst } = await webauthn.getAssertion(options, prfSalts);
    if (!prfFirst) throw new Error("no_prf");
    const wrap = prfWraps.find((w) => w.credential_id === usedId);
    if (!wrap) throw new Error("no_prf");
    await crypto.unlockWithPrf(state.bundle, wrap, prfFirst);
    await enterApp();
  } catch (err) {
    showHint("unlock-hint", passkeyError(err));
  }
}

// Enrol a passkey on this device (F-005, F-007). Runs while unlocked so it can wrap the
// master key under the new credential's PRF secret (F-014).
async function handleAddPasskey() {
  const btn = $("btn-add-passkey");
  btn.disabled = true;
  try {
    const { options } = await api.passkeyRegisterOptions();
    const credential = await webauthn.createCredential(options);
    const label = (navigator.platform || "This device").slice(0, 64);
    const { credential_id, prf_salt } = await api.passkeyRegisterVerify(credential, label);

    // One PRF assertion to obtain the secret, then wrap the master key under it.
    const assertOptions = {
      challenge: webauthn.randomChallengeB64u(),
      allowCredentials: [{ type: "public-key", id: credential_id }],
      userVerification: "required",
      timeout: 60000,
    };
    const { prfFirst } = await webauthn.getAssertion(assertOptions, { [credential_id]: prf_salt });
    if (!prfFirst) throw new Error("no_prf");
    const wrapped = await crypto.wrapMasterKeyWithPrf(prfFirst);
    await api.passkeyWrap({ credential_id, ...wrapped });

    if (!state.bundle.wraps) state.bundle.wraps = { password: null, prf: [] };
    state.bundle.wraps.prf.push({ credential_id, prf_salt, ...wrapped });
    toast("Passkey added to this device.");
  } catch (err) {
    toast(passkeyError(err));
  } finally {
    btn.disabled = false;
  }
}

/* ---------- app data ---------- */

async function enterApp() {
  if (!crypto.hasHousehold()) {
    // Pending member: unlocked, but no household key has been sealed to us yet.
    enterWaiting();
    return;
  }
  showView("app");
  showPane(state.currentPane || "shelves");
  renderHouseholdHeader();
  await loadData();
}

/* ---------- app shell: tabs, header avatars (mockup parity) ---------- */

function showPane(name) {
  state.currentPane = name;
  for (const pane of ["shelves", "lists", "money", "chores", "more"])
    $("pane-" + pane).hidden = pane !== name;
  for (const tab of document.querySelectorAll(".tabbar .tab"))
    tab.classList.toggle("tab-on", tab.dataset.pane === name);
  $("quick-add").hidden = name !== "lists";
  render();
}

async function renderHouseholdHeader() {
  const roster = await getRoster();
  const count = roster.length;
  $("household-label").textContent = count > 1 ? count + " members" : state.email;
  const menuMeta = $("household-menu-meta");
  if (menuMeta) menuMeta.textContent = count + (count === 1 ? " member" : " members");
  const stack = $("avatar-stack");
  stack.replaceChildren();
  roster.slice(0, 4).forEach((member, index) => {
    stack.appendChild(features.avatarFor(member.user_id, index));
  });
}

/* ---------- pending admission (invitee side, F-022) ---------- */

function enterWaiting() {
  showView("waiting");
  hideHint("waiting-status");
  if (!state.waitingTimer) state.waitingTimer = setInterval(checkAdmission, 8000);
}

async function checkAdmission() {
  let sealed = null;
  try {
    const bundle = await api.bootstrap();
    sealed = bundle.household && bundle.household.sealed_household_key;
    if (!sealed) return; // still pending; keep polling
    state.bundle = bundle;
  } catch {
    return; // transient network/server error; keep polling
  }
  try {
    crypto.adoptHousehold(sealed);
  } catch {
    // Fail closed and visibly: the sealed key did not open with our keypair. Polling the
    // same bad blob again cannot help, so stop and tell the user (CLAUDE.md §3.8).
    clearInterval(state.waitingTimer);
    state.waitingTimer = null;
    showHint(
      "waiting-status",
      "Something is wrong with the key you were given. Ask a member to remove and re-invite you."
    );
    return;
  }
  toast("You're in. Welcome to the household.");
  await enterApp();
}

/* ---------- household panel (roster, invites, admission; F-021, F-022, F-026) ---------- */

async function openHousehold() {
  showView("household");
  await refreshRoster();
}

async function refreshRoster() {
  let data;
  try {
    data = await api.roster();
    // Membership may have changed; refresh the assignment/author cache too.
    state.roster = data.members.filter((m) => m.status === "active");
  } catch {
    toast("Could not load the household.");
    return;
  }
  const roster = $("roster");
  roster.replaceChildren();
  for (const m of data.members) {
    const who = el("span", { class: "who" }, [
      el("span", { text: m.email + (m.user_id === state.bundle.user.id ? " (you)" : "") }),
      el("span", { class: "sub", text: "Joined " + (m.joined_at || "").slice(0, 10) }),
    ]);
    const tail =
      m.status === "pending"
        ? null
        : el("span", {
            class: m.role === "owner" ? "role-badge" : "muted",
            text: m.role === "owner" ? "Owner" : "Member",
          });
    const li = el("li", {}, [who, tail]);
    if (m.status === "pending") {
      li.appendChild(el("span", { class: "pending-badge", text: "Waiting" }));
      const admitBtn = el("button", { class: "btn btn-primary", type: "button", text: "Let them in" });
      admitBtn.addEventListener("click", async () => {
        admitBtn.disabled = true;
        try {
          const sealed = crypto.sealHouseholdKeyFor(m.public_key);
          await api.admit(m.user_id, sealed);
          toast(m.email + " is in.");
          await refreshRoster();
        } catch {
          admitBtn.disabled = false;
          toast("Could not admit them. Try again.");
        }
      });
      li.appendChild(admitBtn);
    }
    roster.appendChild(li);
  }

  const invites = $("open-invites");
  invites.replaceChildren();
  $("no-invites").hidden = data.invites.length > 0;
  for (const inv of data.invites) {
    const who = el("span", { class: "who" }, [
      el("span", { text: inv.email }),
      el("span", { class: "sub", text: "Invited " + (inv.created_at || "").slice(0, 10) }),
    ]);
    const revoke = el("button", { class: "item-del", type: "button", text: "Revoke" });
    revoke.setAttribute("aria-label", "Revoke invite to " + inv.email);
    revoke.addEventListener("click", async () => {
      try {
        await api.revokeInvite(inv.id);
        await refreshRoster();
      } catch {
        toast("Could not revoke that invite.");
      }
    });
    invites.appendChild(el("li", {}, [who, revoke]));
  }
}

async function handleInviteSubmit(event) {
  event.preventDefault();
  const input = $("invite-email");
  const email = input.value.trim().toLowerCase();
  if (!email) return;
  try {
    const resp = await api.invite(email);
    input.value = "";
    toast("Invite sent.");
    if (resp && resp.dev_link) console.log("dev invite link:", resp.dev_link);
    await refreshRoster();
  } catch (err) {
    toast(err.status === 429 ? "Too many invites. Wait a minute." : "Could not send the invite.");
  }
}

/* Decrypt server rows into state. Rows are authoritative (row-level LWW): a deleted row
   removes the entry; an undecryptable row is skipped (fail closed). */
function ingestComments(comments) {
  for (const row of comments || []) {
    if (row.deleted_at) {
      state.comments.delete(row.id);
      continue;
    }
    try {
      state.comments.set(row.id, {
        id: row.id,
        item_id: row.item_id,
        payload: crypto.decryptContent(row.encrypted_payload, row.nonce),
        created_at: row.created_at,
      });
    } catch {
      /* skip undecryptable comment */
    }
  }
}

/* Generic collection rows (money/chores/reference): type lives inside the payload. */
function ingestCollection(map, rows) {
  for (const row of rows || []) {
    if (row.deleted_at) {
      map.delete(row.id);
      continue;
    }
    try {
      map.set(row.id, {
        id: row.id,
        payload: crypto.decryptContent(row.encrypted_payload, row.nonce),
        updated_at: row.updated_at,
      });
    } catch {
      /* fail closed: skip an undecryptable row */
    }
  }
}

function ingestAutomations(rows) {
  for (const row of rows || []) {
    if (row.deleted_at) {
      state.automations.delete(row.id);
      continue;
    }
    try {
      state.automations.set(row.id, {
        id: row.id,
        payload: crypto.decryptContent(row.encrypted_payload, row.nonce),
        interval_seconds: row.interval_seconds,
        next_run: row.next_run,
        last_run: row.last_run,
        enabled: row.enabled,
        remind: row.remind,
      });
    } catch {
      /* skip undecryptable automation */
    }
  }
}

function ingestAttachments(rows) {
  for (const row of rows || []) {
    if (row.deleted_at) {
      state.attachments.delete(row.id);
      continue;
    }
    try {
      state.attachments.set(row.id, {
        id: row.id,
        parent_type: row.parent_type,
        parent_id: row.parent_id,
        meta: crypto.decryptContent(row.encrypted_meta, row.nonce),
        uploaded: row.uploaded,
      });
    } catch {
      /* skip undecryptable attachment meta */
    }
  }
}

function ingest(lists, items) {
  for (const row of lists || []) {
    if (row.deleted_at) {
      state.lists.delete(row.id);
      continue;
    }
    try {
      state.lists.set(row.id, {
        id: row.id,
        position: row.position,
        meta: crypto.decryptContent(row.encrypted_meta, row.nonce),
        updated_at: row.updated_at,
      });
    } catch {
      /* fail closed: skip a row we cannot decrypt rather than show garbage */
    }
  }
  for (const row of items || []) {
    if (row.deleted_at) {
      state.items.delete(row.id);
      continue;
    }
    try {
      state.items.set(row.id, {
        id: row.id,
        list_id: row.list_id,
        position: row.position,
        payload: crypto.decryptContent(row.encrypted_payload, row.nonce),
        updated_at: row.updated_at,
      });
    } catch {
      /* skip undecryptable item */
    }
  }
}

/* Shopping lists are every list that is not a shelf (F-112: a shelf is a list whose
   encrypted meta says kind "shelf"; the server cannot tell them apart). */
function shoppingLists() {
  return [...state.lists.values()]
    .filter((l) => !shelves.isShelf(l))
    .sort((a, b) => a.position - b.position);
}

function pickCurrentList() {
  const current = state.lists.get(state.currentListId);
  if (!current || shelves.isShelf(current)) {
    const first = shoppingLists()[0];
    state.currentListId = first ? first.id : null;
  }
}

/* Delta-pull from the server and reconcile cache + state (F-040, F-045). */
async function syncNow() {
  try {
    const since = await store.getMeta("lastSync");
    const data = await api.sync(since || undefined);
    ingest(data.lists, data.items);
    ingestComments(data.comments);
    ingestCollection(state.money, data.money);
    ingestCollection(state.chores, data.chores);
    ingestCollection(state.reference, data.reference);
    ingestAttachments(data.attachments);
    ingestAutomations(data.automations);
    const tables = ["lists", "items", "comments", "money", "chores", "reference", "attachments", "automations"];
    for (const table of tables) await store.cacheRows(table, data[table]);
    await store.setMeta("lastSync", data.now);
    pickCurrentList();
    render();
  } catch (err) {
    if (err.status === undefined) updateNetDot(); // offline: the cached view stands
  }
}

/* Cache-first load: render from the encrypted local cache immediately, then delta-sync. */
async function loadData() {
  state.lists.clear();
  state.items.clear();
  try {
    const [cachedLists, cachedItems, cachedComments, cMoney, cChores, cRef, cAtt] =
      await Promise.all([
        store.readRows("lists"),
        store.readRows("items"),
        store.readRows("comments"),
        store.readRows("money"),
        store.readRows("chores"),
        store.readRows("reference"),
        store.readRows("attachments"),
      ]);
    if (cachedLists.length || cachedItems.length) {
      ingest(cachedLists, cachedItems);
      ingestComments(cachedComments);
      ingestCollection(state.money, cMoney);
      ingestCollection(state.chores, cChores);
      ingestCollection(state.reference, cRef);
      ingestAttachments(cAtt);
      ingestAutomations(await store.readRows("automations"));
      pickCurrentList();
      render();
    }
  } catch {
    /* cache unavailable (private mode); fall through to network */
  }
  await syncNow();
  if (!state.currentListId && navigator.onLine) await createList("My list");
  // Materialize any due automation occurrences (F-101); deterministic ids make this
  // safe to run on every device, every open.
  try {
    await features.materializeAutomations();
  } catch {
    /* never block loading on automation work */
  }
  render();
  scheduleFlush(true);
}

/* ---------- mutations (optimistic with rollback) ---------- */

/* Create a list. Shelves pass extraMeta {kind: "shelf"}; that lives inside the encrypted
   meta, and a shelf never becomes the current shopping list (F-112). Returns the id. */
async function createList(name, extraMeta = {}) {
  const id = globalThis.crypto.randomUUID();
  const meta = { name, ...extraMeta };
  const enc = crypto.encryptContent(meta);
  const position = state.lists.size + 1;
  state.lists.set(id, { id, position, meta, updated_at: null });
  if (!shelves.isShelf({ meta })) state.currentListId = id;
  render();
  const body = { id, encrypted_meta: enc.ciphertext, nonce: enc.nonce };
  try {
    const saved = await sendOrQueue("POST", "/api/lists", body);
    const list = state.lists.get(id);
    if (saved && list) {
      list.updated_at = saved.updated_at;
    } else {
      // Queued offline: cache the ciphertext row so a reload still shows it (F-045).
      await store.cacheRows("lists", [
        { id, position, encrypted_meta: enc.ciphertext, nonce: enc.nonce, updated_at: null },
      ]);
      toast("Saved on this device. It syncs when you're back online.");
    }
    render();
    return id;
  } catch {
    state.lists.delete(id);
    render();
    toast("Could not create the list.");
    return null;
  }
}

/* Add an item to the current list, or to opts.listId with extra encrypted fields
   (shelves use this for stock levels and shopping-list links, F-112). Returns the id. */
async function addItem(name, opts = {}) {
  const listId = opts.listId || state.currentListId;
  if (!listId) return null;
  const id = globalThis.crypto.randomUUID();
  const payload = { name, qty: 1, notes: "", checked: false, ...(opts.extra || {}) };
  const enc = crypto.encryptContent(payload);
  const position = nextItemPosition(listId);
  state.items.set(id, { id, list_id: listId, position, payload, updated_at: null });
  if (!opts.quiet) render();
  const body = {
    id,
    list_id: listId,
    encrypted_payload: enc.ciphertext,
    nonce: enc.nonce,
  };
  try {
    const saved = await sendOrQueue("POST", "/api/items", body);
    const item = state.items.get(id);
    if (saved && item) {
      item.updated_at = saved.updated_at;
    } else {
      await store.cacheRows("items", [
        {
          id,
          list_id: listId,
          position,
          encrypted_payload: enc.ciphertext,
          nonce: enc.nonce,
          updated_at: null,
        },
      ]);
      toast("Saved on this device. It syncs when you're back online.");
    }
    if (!opts.quiet) render();
    return id;
  } catch {
    state.items.delete(id);
    render();
    toast("Could not add the item.");
    return null;
  }
}

async function toggleItem(item) {
  const next = { ...item.payload, checked: !item.payload.checked };
  item.payload = next;
  render();
  announce((item.payload.name || "Item") + (next.checked ? " done" : " not done"));
  const enc = crypto.encryptContent(next);
  try {
    await sendOrQueue("PUT", "/api/items/" + item.id, {
      encrypted_payload: enc.ciphertext,
      nonce: enc.nonce,
    });
  } catch {
    item.payload = { ...next, checked: !next.checked };
    render();
    toast("Could not save that change.");
    return;
  }
  // Bought something a shelf asked for: put it back on the shelf (F-112).
  if (next.checked && next.from_shelf) await shelves.restockFrom(item);
}

async function deleteItem(item) {
  state.items.delete(item.id);
  render();
  try {
    await sendOrQueue("DELETE", "/api/items/" + item.id, undefined);
  } catch {
    state.items.set(item.id, item);
    render();
    toast("Could not delete that item.");
  }
}

/* ---------- reordering (F-032, F-033) ---------- */

function visibleItems() {
  return [...state.items.values()]
    .filter((i) => i.list_id === state.currentListId)
    .sort((a, b) => a.position - b.position);
}

async function persistItemOrder() {
  const ids = visibleItems().map((i) => i.id);
  ids.forEach((id, index) => {
    state.items.get(id).position = index + 1;
  });
  try {
    await sendOrQueue("POST", "/api/lists/" + state.currentListId + "/reorder", {
      item_ids: ids,
    });
  } catch {
    toast("Could not save the new order.");
    await syncNow();
  }
}

/* Apply the row order currently in the DOM (after a drag). Re-rendering is deferred so we
   never destroy the SortableJS instance from inside its own onEnd callback. */
function reorderFromDom() {
  const ids = [...$("items").querySelectorAll("li[data-id]")].map((li) => li.dataset.id);
  ids.forEach((id, index) => {
    const item = state.items.get(id);
    if (item) item.position = index + 1;
  });
  persistItemOrder();
  setTimeout(render, 0);
}

/* Keyboard/tap fallback: move an item one step up or down (F-033). */
function moveItem(item, delta) {
  const items = visibleItems();
  const from = items.findIndex((i) => i.id === item.id);
  const to = from + delta;
  if (to < 0 || to >= items.length) return;
  [items[from], items[to]] = [items[to], items[from]];
  items.forEach((i, index) => {
    i.position = index + 1;
  });
  render();
  announce(
    (item.payload.name || "Item") + " moved to position " + (to + 1) + " of " + items.length
  );
  persistItemOrder();
}

let sortable = null;
function initSortable(grouped = false) {
  if (sortable) {
    sortable.destroy();
    sortable = null;
  }
  if (!window.Sortable || grouped || state.reorderMode || state.searchQuery) return;
  const ul = $("items").querySelector("ul.item-group");
  if (!ul) return;
  sortable = window.Sortable.create(ul, {
    handle: ".grip",
    animation: 150,
    onEnd: reorderFromDom,
  });
}

function nextItemPosition(listId = state.currentListId) {
  const positions = [...state.items.values()]
    .filter((i) => i.list_id === listId)
    .map((i) => i.position || 0);
  return (positions.length ? Math.max(...positions) : 0) + 1;
}

/* ---------- rendering ---------- */

function render() {
  if (state.currentPane === "shelves" || !state.currentPane) {
    shelves.render();
  } else if (state.currentPane === "lists") {
    renderTabs();
    renderItems();
  } else if (state.currentPane === "money") {
    features.renderMoney();
  } else if (state.currentPane === "chores") {
    features.renderChores();
  }
}

function renderTabs() {
  const tabs = $("list-tabs");
  tabs.replaceChildren();
  for (const list of shoppingLists()) {
    const active = list.id === state.currentListId;
    const btn = el("button", {
      class: "tab" + (active ? " tab-active" : ""),
      type: "button",
      text: list.meta.name || "Untitled",
      "aria-current": active ? "true" : "false",
    });
    btn.addEventListener("click", () => {
      state.currentListId = list.id;
      render();
    });
    tabs.appendChild(btn);
  }
  const add = el("button", { class: "tab tab-add", type: "button", text: "+", title: "New list" });
  add.setAttribute("aria-label", "New list");
  add.addEventListener("click", onAddList);
  tabs.appendChild(add);
}

const GRIP_SVG =
  '<svg viewBox="0 0 6 16" aria-hidden="true"><circle cx="1.5" cy="2" r="1.3"/><circle cx="4.5" cy="2" r="1.3"/><circle cx="1.5" cy="8" r="1.3"/><circle cx="4.5" cy="8" r="1.3"/><circle cx="1.5" cy="14" r="1.3"/><circle cx="4.5" cy="14" r="1.3"/></svg>';

function buildItemRow(item) {
  const checked = !!item.payload.checked;

  const grip = el("span", { class: "grip", title: "Drag to reorder" });
  grip.innerHTML = GRIP_SVG; // static markup, no user content
  grip.setAttribute("aria-hidden", "true");

  const box = el("button", {
    class: "check" + (checked ? " check-on" : ""),
    type: "button",
    "aria-label": (checked ? "Mark not done: " : "Mark done: ") + (item.payload.name || "item"),
  });
  box.setAttribute("aria-pressed", checked ? "true" : "false");
  box.addEventListener("click", () => toggleItem(item));

  const name = el("button", {
    class: "item-name item-open" + (checked ? " item-done" : ""),
    type: "button",
    text: item.payload.name || "",
  });
  name.setAttribute("aria-label", "Open " + (item.payload.name || "item"));
  name.addEventListener("click", () => openItemDetail(item));

  const metaBits = [];
  const assignees = item.payload.assignees || [];
  if (assignees.length) metaBits.push("→ " + assignees.map(memberName).join(", "));
  const count = commentsFor(item.id).length;
  if (count) metaBits.push(count + (count === 1 ? " comment" : " comments"));
  if (item.payload.notes) metaBits.push("note");
  const main = el("span", { class: "item-main" }, [
    name,
    metaBits.length ? el("span", { class: "item-meta", text: metaBits.join(" · ") }) : null,
  ]);

  const pending =
    item.updated_at === null
      ? el("span", { class: "badge-pending", text: "•", title: "Saving" })
      : null;

  const tail = [];
  if (state.reorderMode) {
    const up = el("button", { class: "move-btn", type: "button", text: "↑" });
    up.setAttribute("aria-label", "Move " + (item.payload.name || "item") + " up");
    up.addEventListener("click", () => moveItem(item, -1));
    const down = el("button", { class: "move-btn", type: "button", text: "↓" });
    down.setAttribute("aria-label", "Move " + (item.payload.name || "item") + " down");
    down.addEventListener("click", () => moveItem(item, 1));
    tail.push(up, down);
  } else {
    const del = el("button", { class: "item-del", type: "button", text: "✕" });
    del.setAttribute("aria-label", "Delete " + (item.payload.name || "item"));
    del.addEventListener("click", () => confirmDeleteItem(item));
    tail.push(del);
  }

  const li = el("li", { class: "item", dataset: { id: item.id } }, [
    grip,
    box,
    main,
    pending,
    ...tail,
  ]);
  attachSwipe(li, item);
  return li;
}

function renderItems() {
  const container = $("items");
  container.replaceChildren();
  const query = state.searchQuery.trim().toLowerCase();
  const items = visibleItems().filter(
    (i) => !query || (i.payload.name || "").toLowerCase().includes(query)
  );

  $("items-empty").hidden = items.length > 0 || !!query;
  $("search-empty").hidden = items.length > 0 || !query;

  // Collapsible category groups (F-036) appear once any item is categorised; drag is
  // disabled while grouped (cross-group positions would be ambiguous) but reorder mode
  // and swipe still work.
  const grouped = !state.reorderMode && items.some((i) => (i.payload.category || "").trim());
  if (!grouped) {
    const ul = el("ul", { class: "item-group" });
    for (const item of items) ul.appendChild(buildItemRow(item));
    container.appendChild(ul);
  } else {
    const byCategory = new Map();
    for (const item of items) {
      const category = (item.payload.category || "").trim() || "Everything else";
      if (!byCategory.has(category)) byCategory.set(category, []);
      byCategory.get(category).push(item);
    }
    const names = [...byCategory.keys()].sort((a, b) =>
      a === "Everything else" ? 1 : b === "Everything else" ? -1 : a.localeCompare(b)
    );
    for (const category of names) {
      const details = el("details", { class: "cat-group" });
      details.open = true;
      const count = byCategory.get(category).length;
      details.appendChild(
        el("summary", {}, [
          document.createTextNode(category),
          el("span", { class: "cat-count", text: `(${count})` }),
        ])
      );
      const ul = el("ul", { class: "item-group" });
      for (const item of byCategory.get(category)) ul.appendChild(buildItemRow(item));
      details.appendChild(ul);
      container.appendChild(details);
    }
  }
  refreshHistory();
  initSortable(grouped);
}

/* Add-from-history (F-037): previous item names and categories feed the datalists. */
function refreshHistory() {
  const names = new Set();
  const categories = new Set();
  for (const item of state.items.values()) {
    if (item.payload.name) names.add(item.payload.name);
    if (item.payload.category) categories.add(item.payload.category);
  }
  $("item-history").replaceChildren(
    ...[...names].sort().map((n) => el("option", { value: n }))
  );
  $("category-history").replaceChildren(
    ...[...categories].sort().map((c) => el("option", { value: c }))
  );
}

/* Swipe right to check, swipe left to delete (F-034). Pointer events, so it works for
   touch and mouse; vertical scrolling wins (we only act on mostly-horizontal moves). */
function attachSwipe(li, item) {
  let startX = null;
  let startY = null;
  li.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button") || e.target.closest(".grip")) return;
    startX = e.clientX;
    startY = e.clientY;
  });
  li.addEventListener("pointerup", (e) => {
    if (startX === null) return;
    const dx = e.clientX - startX;
    const dy = Math.abs(e.clientY - startY);
    startX = startY = null;
    if (dy > 40 || Math.abs(dx) < 70) return;
    if (dx > 0) toggleItem(item);
    else confirmDeleteItem(item);
  });
  li.addEventListener("pointercancel", () => {
    startX = startY = null;
  });
}

/* Screen-reader announcements for state changes (F-033, F-056). */
function announce(message) {
  const live = $("sr-live");
  if (live) live.textContent = message;
}

/* ---------- events ---------- */

/* ---------- item detail: note, category, assignment, comments (F-095..F-097) ---------- */

async function getRoster() {
  if (state.roster) return state.roster;
  try {
    // Cache on success only: a transient failure must not pin an empty roster for the
    // whole session (assignment options and author names would silently vanish).
    state.roster = (await api.roster()).members.filter((m) => m.status === "active");
    return state.roster;
  } catch {
    return [];
  }
}

function memberName(userId) {
  const member = (state.roster || []).find((m) => m.user_id === userId);
  return member ? member.email.split("@")[0] : "member";
}

function commentsFor(itemId) {
  return [...state.comments.values()]
    .filter((c) => c.item_id === itemId)
    .sort((a, b) => (a.payload.ts || 0) - (b.payload.ts || 0));
}

async function openItemDetail(item) {
  state.currentItemId = item.id;
  $("item-title").textContent = item.payload.name || "Item";
  $("item-note").value = item.payload.notes || "";
  $("item-category").value = item.payload.category || "";
  showView("item");

  const roster = await getRoster();
  const box = $("assignee-options");
  box.replaceChildren();
  const assigned = new Set(item.payload.assignees || []);
  for (const member of roster) {
    const input = el("input", { type: "checkbox", id: "as-" + member.user_id });
    input.value = member.user_id;
    input.checked = assigned.has(member.user_id);
    const label = el("label", { class: "assignee-option" }, [
      input,
      el("span", { text: member.email + (member.user_id === state.bundle.user.id ? " (you)" : "") }),
    ]);
    box.appendChild(label);
  }
  renderComments(item.id);
}

function renderComments(itemId) {
  const list = $("comment-list");
  list.replaceChildren();
  const comments = commentsFor(itemId);
  $("no-comments").hidden = comments.length > 0;
  for (const comment of comments) {
    const mine = comment.payload.author === state.bundle.user.id;
    const who = el("span", { class: "who" }, [
      el("span", { text: comment.payload.text || "" }),
      el("span", {
        class: "sub",
        text: memberName(comment.payload.author) + " · " + new Date(comment.payload.ts || 0).toLocaleDateString(),
      }),
    ]);
    const li = el("li", {}, [who]);
    if (mine) {
      const del = el("button", { class: "item-del", type: "button", text: "Delete" });
      del.setAttribute("aria-label", "Delete comment");
      del.addEventListener("click", async () => {
        state.comments.delete(comment.id);
        renderComments(itemId);
        try {
          await sendOrQueue("DELETE", "/api/comments/" + comment.id, undefined);
        } catch {
          toast("Could not delete the comment.");
        }
      });
      li.appendChild(del);
    }
    list.appendChild(li);
  }
}

async function saveItemDetail(event) {
  event.preventDefault();
  const item = state.items.get(state.currentItemId);
  if (!item) return showView("app");
  const assignees = [...$("assignee-options").querySelectorAll("input:checked")].map(
    (i) => i.value
  );
  item.payload = {
    ...item.payload,
    notes: $("item-note").value.trim(),
    category: $("item-category").value.trim(),
    assignees,
  };
  const enc = crypto.encryptContent(item.payload);
  try {
    await sendOrQueue("PUT", "/api/items/" + item.id, {
      encrypted_payload: enc.ciphertext,
      nonce: enc.nonce,
    });
    toast("Saved.");
  } catch {
    toast("Could not save the item.");
  }
  showView("app");
  render();
}

async function addComment(event) {
  event.preventDefault();
  const input = $("comment-input");
  const text = input.value.trim();
  const item = state.items.get(state.currentItemId);
  if (!text || !item) return;
  input.value = "";
  const id = globalThis.crypto.randomUUID();
  const payload = { author: state.bundle.user.id, text, ts: Date.now() };
  state.comments.set(id, { id, item_id: item.id, payload, created_at: null });
  renderComments(item.id);
  const enc = crypto.encryptContent(payload);
  try {
    await sendOrQueue("POST", "/api/comments", {
      id,
      item_id: item.id,
      encrypted_payload: enc.ciphertext,
      nonce: enc.nonce,
    });
  } catch {
    state.comments.delete(id);
    renderComments(item.id);
    toast("Could not post the comment.");
  }
}

/* ---------- security: recovery key, password change, passkeys (F-015, F-016, F-009) ---------- */

async function openSecurity() {
  showView("security");
  $("recovery-reveal").hidden = true;
  $("btn-recovery").textContent = state.bundle.wraps.recovery
    ? "Replace recovery key"
    : "Generate recovery key";
  await renderPasskeys();
}

async function renderPasskeys() {
  let passkeys = [];
  try {
    passkeys = (await api.passkeyList()).passkeys;
  } catch {
    /* offline: leave empty */
  }
  const list = $("passkey-list");
  list.replaceChildren();
  $("no-passkeys").hidden = passkeys.length > 0;
  for (const pk of passkeys) {
    const who = el("span", { class: "who" }, [
      el("span", { text: pk.device_label || "Unnamed device" }),
      el("span", {
        class: "sub",
        text:
          "Added " +
          (pk.created_at || "").slice(0, 10) +
          (pk.last_used_at ? " · last used " + pk.last_used_at.slice(0, 10) : ""),
      }),
    ]);
    const remove = el("button", { class: "item-del", type: "button", text: "Remove" });
    remove.setAttribute("aria-label", "Remove passkey " + (pk.device_label || ""));
    remove.addEventListener("click", async () => {
      if (!window.confirm("Remove this passkey? That device will need another way to unlock."))
        return;
      try {
        await api.passkeyRemove(pk.credential_id);
        state.bundle.wraps.prf = (state.bundle.wraps.prf || []).filter(
          (w) => w.credential_id !== pk.credential_id
        );
        await renderPasskeys();
        toast("Passkey removed.");
      } catch {
        toast("Could not remove that passkey.");
      }
    });
    list.appendChild(el("li", {}, [who, remove]));
  }
}

async function handleGenerateRecovery() {
  if (
    state.bundle.wraps.recovery &&
    !window.confirm("Replace your recovery key? The old one stops working immediately.")
  )
    return;
  const btn = $("btn-recovery");
  btn.disabled = true;
  try {
    const { recoveryCode, body } = crypto.enrolRecovery();
    await api.recoveryEnrol(body);
    state.bundle.wraps.recovery = { ...body, wrapped_private_key: null, pk_nonce: null };
    $("recovery-code").textContent = recoveryCode;
    $("recovery-reveal").hidden = false;
    btn.textContent = "Replace recovery key";
  } catch {
    toast("Could not save the recovery key. Nothing changed.");
  } finally {
    btn.disabled = false;
  }
}

async function handleChangePassword(event) {
  event.preventDefault();
  hideHint("password-hint");
  const p1 = $("new-password").value;
  const p2 = $("new-password2").value;
  if (p1.length < 8) return showHint("password-hint", "Use at least 8 characters.");
  if (p1 !== p2) return showHint("password-hint", "Passwords do not match.");
  try {
    const body = crypto.buildPasswordChange(p1);
    await api.changePassword(body);
    // Keep the in-memory bundle current so lock -> unlock uses the NEW password.
    state.bundle.kdf_salt = body.kdf_salt;
    state.bundle.kdf_params = body.kdf_params;
    state.bundle.wraps.password = {
      wrapped_master_key: body.wrapped_master_key,
      mk_nonce: body.mk_nonce,
      wrapped_private_key: body.wrapped_private_key,
      pk_nonce: body.pk_nonce,
    };
    $("new-password").value = "";
    $("new-password2").value = "";
    toast("Password changed.");
  } catch (err) {
    showHint(
      "password-hint",
      err.status === undefined ? "You're offline; try again later." : "Could not change the password."
    );
  }
}

/* Recovery-key unlock from the unlock screen (after e.g. a magic-link session). */
async function handleRecoveryUnlock(event) {
  event.preventDefault();
  hideHint("recovery-hint");
  const code = $("recovery-input").value.trim();
  if (!code) return;
  try {
    crypto.unlockWithRecovery(state.bundle, code);
    $("recovery-input").value = "";
    await enterApp();
    toast("Set a new password now, under Security.");
  } catch {
    showHint("recovery-hint", "That recovery key didn't work. Check it and try again.");
  }
}

function onAddList() {
  const name = window.prompt("Name this list");
  if (name && name.trim()) createList(name.trim());
}

function confirmDeleteItem(item) {
  if (window.confirm("Delete “" + (item.payload.name || "this item") + "”?")) deleteItem(item);
}

async function lock() {
  crypto.lock();
  $("unlock-email").textContent = state.email;
  showView("unlock");
  $("unlock-password").focus();
}

async function logout() {
  try {
    await api.logout();
  } catch {
    /* clear locally regardless */
  }
  crypto.lock();
  state.bundle = null;
  state.inviteToken = null;
  state.lists.clear();
  state.items.clear();
  try {
    await store.clearAll(); // another user may sign in on this device; drop the cache
  } catch {
    /* cache unavailable */
  }
  $("password").value = "";
  setAuthMode("login");
  showView("auth");
}

function wireEvents() {
  wireOnboarding();
  $("form-auth").addEventListener("submit", handleAuthSubmit);
  $("auth-switch").addEventListener("click", () =>
    setAuthMode(state.authMode === "login" ? "register" : "login")
  );
  $("form-unlock").addEventListener("submit", handleUnlockSubmit);
  $("unlock-signout").addEventListener("click", logout);
  $("btn-lock").addEventListener("click", lock);
  $("btn-logout").addEventListener("click", logout);
  $("btn-magic").addEventListener("click", handleMagicRequest);
  $("btn-passkey-login").addEventListener("click", handlePasskeyLogin);
  $("btn-passkey-unlock").addEventListener("click", handlePasskeyUnlock);
  $("btn-add-passkey").addEventListener("click", handleAddPasskey);
  for (const tab of document.querySelectorAll(".tabbar .tab"))
    tab.addEventListener("click", () => showPane(tab.dataset.pane));
  $("btn-reference").addEventListener("click", () => {
    features.renderReference();
    showView("reference");
  });
  features.init({
    state,
    $,
    el,
    toast,
    showView,
    sendOrQueue,
    getRoster,
    memberName,
    render,
  });
  features.initAutomations();
  shelves.init({
    state,
    $,
    el,
    toast,
    announce,
    render,
    sendOrQueue,
    addItem,
    deleteItem,
    createList,
    shoppingLists,
    showPane,
  });
  $("btn-household").addEventListener("click", openHousehold);
  $("household-back").addEventListener("click", () => showView("app"));
  $("form-invite").addEventListener("submit", handleInviteSubmit);
  $("waiting-refresh").addEventListener("click", checkAdmission);
  $("waiting-signout").addEventListener("click", logout);
  $("btn-security").addEventListener("click", openSecurity);
  $("security-back").addEventListener("click", () => showView("app"));
  $("btn-recovery").addEventListener("click", handleGenerateRecovery);
  $("form-password").addEventListener("submit", handleChangePassword);
  $("item-back").addEventListener("click", () => {
    showView("app");
    render();
  });
  $("form-item-detail").addEventListener("submit", saveItemDetail);
  $("form-comment").addEventListener("submit", addComment);
  $("btn-recovery-unlock").addEventListener("click", () => {
    $("form-recovery").hidden = !$("form-recovery").hidden;
    if (!$("form-recovery").hidden) $("recovery-input").focus();
  });
  $("form-recovery").addEventListener("submit", handleRecoveryUnlock);
  $("quick-add").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("quick-add-input");
    const name = input.value.trim();
    if (!name) return;
    input.value = "";
    addItem(name);
    input.focus();
  });
  $("search-input").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderItems();
  });
  $("btn-reorder").addEventListener("click", () => {
    state.reorderMode = !state.reorderMode;
    // Reordering and search filtering are mutually exclusive: moving an item relative to
    // hidden neighbours would silently scramble positions the user cannot see.
    state.searchQuery = "";
    $("search-input").value = "";
    $("search-input").disabled = state.reorderMode;
    $("btn-reorder").setAttribute("aria-pressed", state.reorderMode ? "true" : "false");
    $("btn-reorder").textContent = state.reorderMode ? "Done" : "Reorder";
    announce(state.reorderMode ? "Reorder mode on. Use the arrows to move items." : "Reorder mode off.");
    renderItems();
  });
}

boot();
