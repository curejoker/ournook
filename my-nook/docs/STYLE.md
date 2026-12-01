# Style Guide

Mechanical conventions for Nook: how code, commits, and the UI should look. For the
*reasoning* and principles, see [`BEST_PRACTICES.md`](./BEST_PRACTICES.md).

- **Last updated:** 2026-06-12 (v0.6.1: rem-based relative sizing, fluid gutters/titles)

---

## 1. Repository layout

```
hearth/
├── passenger_wsgi.py        # Passenger entry point
├── app/
│   ├── __init__.py          # Flask app factory
│   ├── config.py            # config from env vars
│   ├── db.py                # SQLite access (WAL, parameterised)
│   ├── auth/                # sessions, magic links, WebAuthn
│   ├── api/                 # JSON endpoints (lists, items, households, sync)
│   └── email/               # SMTP send
├── static/
│   ├── js/                  # app modules (crypto, sync, ui) + vendor/ (libsodium, SRI-pinned)
│   ├── css/                 # tokens.css + app.css
│   ├── wasm/                # reserved; the sumo build embeds its WASM in js/vendor/sodium.js
│   ├── manifest.webmanifest
│   └── service-worker.js
├── templates/               # minimal shell only (app is client-rendered)
├── migrations/              # schema migrations
├── tests/
└── docs/ (these .md files live at repo root)
```

## 2. Python style

- **PEP 8**, enforced with **Black** (line length 100) and **isort**. **Ruff** for linting.
- **Type hints** on all function signatures; check with **mypy** where practical.
- Docstrings on modules and non-trivial functions (one-line summary, then detail if needed).
- Prefer small, single-purpose functions. Keep request handlers thin; push logic into modules.
- Parameterised SQL only; never string-format a query.
- Names: `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE` constants.

## 3. JavaScript style

- ES modules, no build step required for development; format with **Prettier** (2-space indent).
- `camelCase` variables/functions, `PascalCase` for component-like factories,
  `SCREAMING_SNAKE` for constants.
- Keep crypto in a dedicated `crypto.js` module with a small, audited surface; nothing else
  touches raw key bytes.
- No secrets, tokens, or keys in source. No `localStorage`/`sessionStorage` for sensitive data.
- Prefer `async/await`; always handle rejection (especially crypto and fetch).

## 4. Numbers in code & docs

Write numbers **without thousands separators** (e.g. `65536`, `900`, `600000`) for
consistency across config, docs, and UI copy.

## 5. Commits

Use **[Conventional Commits](https://www.conventionalcommits.org/)**:

```
<type>(<scope>): <summary>

<body>            # optional, wrap at 72 cols
<footer>          # optional, e.g. "Refs: F-031"
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `chore`, `security`.
Reference plan feature IDs in the footer (`Refs: F-031`). Keep summaries imperative and ≤ 72 chars.

## 6. Branching & versioning

- `main` is always deployable. Work on short-lived `feat/F-031-quick-add` branches.
- For two people: open a PR, the other reviews before merge (self-merge only for docs/trivial).
- **Semantic Versioning** (`MAJOR.MINOR.PATCH`); pre-1.0, minor bumps may break.
- A release = update `CHANGELOG.md`, tag `vX.Y.Z`, mark shipped features in `PLAN.md`.

## 7. Documentation style

- One `#` H1 per file (the title). Sentence-case headings.
- Wrap prose at a comfortable width; tables for structured/reference data.
- Every doc carries a `**Last updated:**` line; update it when you change the doc.
- Cross-link related docs rather than duplicating content.
- Keep `PLAN.md`'s structure stable: change its Section 1 conventions before changing usage.

---

## 8. UI design tokens

The single source of visual truth. Define these as CSS custom properties in
`static/css/tokens.css`; components reference tokens, never hard-coded values.

### 8.1 Color (semantic, theme-aware)

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#FAFAF7` | `#14140F` | App background |
| `--surface` | `#FFFFFF` | `#1E1E18` | Cards, sheets, rows |
| `--surface-alt` | `#F2F1EC` | `#262620` | Grouped/section backgrounds |
| `--text` | `#1A1A17` | `#F2F1EC` | Primary text |
| `--text-muted` | `#6B6B63` | `#A3A399` | Secondary text |
| `--border` | `#E4E3DC` | `#33332B` | Dividers, outlines |
| `--accent` | `#B5563A` | `#D98E6A` | Primary actions, active states |
| `--accent-contrast` | `#FFFFFF` | `#1A1A17` | Text/icon on accent |
| `--success` | `#3E7A52` | `#6FB389` | Synced/confirmed |
| `--warning` | `#B8862E` | `#E0B25A` | Pending/attention |
| `--danger` | `#A33A33` | `#E07A6E` | Destructive actions |

> The palette above is a warm, low-glare starting point. Adjust freely, but keep tokens
> semantic (name by role, not by color) so theming stays trivial. **Dark mode is
> first-class**, not a late add-on.

### 8.2 Spacing scale (relative; 0.25rem = 4px base)

Spacing tokens are **rem**, so the whole layout scales with the user's text size:
`--space-1: 0.25rem` · `--space-2: 0.5rem` · `--space-3: 0.75rem` · `--space-4: 1rem` ·
`--space-6: 1.5rem` · `--space-8: 2rem` · `--space-12: 3rem`. Page gutters use the fluid
`--gutter: clamp(0.75rem, 4vw, 1.5rem)` so margins breathe between an iPhone SE and a
tablet. Touch-target tokens: `--tap-min: 2.75rem` (44px) · `--tap: 3rem` (48px).

### 8.3 Type scale

Type tokens are **rem** (1.25 ratio; px equivalents 12 14 16 20 25 31 39 49):
`--text-xs: 0.75rem` · `--text-sm: 0.875rem` · `--text-base: 1rem` (the body floor; 1rem
inputs prevent iOS zoom) · `--text-lg: 1.25rem` · `--text-xl: 1.5625rem` ·
`--text-2xl: 1.9375rem` · `--text-3xl: 2.4375rem` · `--text-4xl: 3.0625rem`. Display sizes
are fluid: `--text-title` and `--text-display` use `clamp()` so titles shrink gracefully on
narrow phones. The brand faces (Bricolage Grotesque for display, Hanken Grotesk for body)
are **self-hosted** under `static/fonts/` (the CSP is first-party only) with the system
stack as fallback; line-height 1.4–1.6 for body.

**Relative-sizing rules:** component dimensions, paddings, and radii are rem; only
hairlines (1px/2px borders), shadows, and blur radii stay px (they are device-detail, not
layout). Breakpoints are em-based (`40em`); full-height views use `100dvh` with a `100vh`
fallback; flex inputs/tabs carry `min-width: 0` so 320px-wide phones at 125% text never
overflow horizontally.

### 8.4 Radius, elevation & the liquid-glass material

`--radius-sm: 0.5rem` · `--radius-md: 0.75rem` · `--radius-lg: 1.25rem` (sheets) ·
`--radius-full: 9999px`. Use soft, low shadows; prefer borders/`--surface-alt` over heavy
elevation on mobile.

App surfaces (cards, bars, capsules) use a **liquid-glass material**: a translucent
surface over an ambient brand tint, with a backdrop blur, a hairline border, and a 1px
specular top highlight. The brand itself (colour, type, the arch) is unchanged; glass is
the surface treatment only. Tokens in `tokens.css`:

| Token | Role |
| --- | --- |
| `--glass-bg` / `--glass-bg-strong` | Translucent surface fills (72% / 86% surface) |
| `--glass-border` | Hairline edge |
| `--glass-highlight` | 1px inset specular top edge (dimmer in dark mode) |
| `--glass-shadow` | Soft floating shadow |
| `--glass-blur` | `blur(22px) saturate(1.5)` backdrop filter |

Rules: text never sits on raw blur without a `--glass-bg` fill behind it; vivid fills
(heroes, primary buttons) stay opaque; **`prefers-reduced-transparency` falls back to
solid `--surface`**, and `prefers-reduced-motion` still disables the springy transitions
(`--ease-spring`).

### 8.5 Motion

`--motion-fast: 120ms` · `--motion-base: 200ms` · `--motion-slow: 320ms`; default easing
`cubic-bezier(0.2, 0, 0, 1)`. **Respect `prefers-reduced-motion`**: disable non-essential
transitions.

### 8.6 Layout & breakpoints

- Mobile-first: design at ~360px width first, enhance upward.
- `--bp-tablet: 640px` · `--bp-desktop: 1024px`.
- Reserve the bottom bar's space with `padding-bottom: env(safe-area-inset-bottom)`.

---

## 9. Component conventions

- **Touch target minimum 44px** (prefer 48px) on any interactive element; enforce via a
  shared utility class.
- Interactive rows show clear pressed/focused states that remain visible under the thumb.
- Drag handles use a consistent six-dot glyph; pending items show the `--warning` badge;
  synced items briefly flash `--success`.
- Every icon-only control has an `aria-label`. Every input has an associated label.
- Colour is never the only signal; pair it with text or icon (for color-blind users).
