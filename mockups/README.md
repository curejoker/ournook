# Mockups

Static visual mockups of Nook. These are for design and communication only: nothing here is
wired to a backend, no crypto runs, and every name, amount, and contact is fictional.

- **Last updated:** 2026-06-12

## [`index.html`](./index.html): the fully featured app

A single, self-contained phone mockup of Nook with everything from
[`docs/PLAN.md`](../docs/PLAN.md) Phases 1–5 in one place:

- **Lists** (Phase 1/3): multiple lists, items with quantity and check state, drag handles,
  categories, a pending "Saving…" badge, bottom-anchored quick-add.
- **Bills & expenses** (Phase 5): your balance and "who owes whom", settle-up, recent
  expenses with splits, recurring bills with due dates and paid/unpaid chips.
- **Chores** (Phase 5): "your turn" rotation, recurring chores with assignees, a done log.
- **Household** (Phase 2): members and roles for a three-person household, a pending invite,
  and the sealed-household-key explainer.
- **Devices & passkeys** (Phase 1.x/4): enrolled passkeys, add-a-passkey, recovery key.
- **Settings** and the **sign-in / unlock** screens (password, passkey, magic link).

Light and dark are both first-class; use the **Toggle dark** control. Tap the bottom tabs and
the items under **More** to move between screens.

## Viewing it

Open `index.html` in any browser, or serve the folder:

```bash
python -m http.server 5055 --directory mockups   # then open http://localhost:5055
```

> The mockup embeds a snapshot of the design tokens and loads the brand faces (Bricolage
> Grotesque, Hanken Grotesk) from Google Fonts, so it is a faithful identity surface rather
> than a token-linked part of the app. The app itself keeps tokens in
> [`static/css/tokens.css`](../static/css/tokens.css) per `STYLE.md`.
