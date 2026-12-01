# Nook: Brand Guidelines

> A bright little corner that's just yours.

Brand system for **Nook**, the private end-to-end-encrypted household tracker. This is the
written reference; `BRAND_GUIDELINES.html` is the living visual demonstration of everything
below. The name is swappable: every value here is a token, so rebranding to *Keep*,
*Larder*, or anything else means changing names, not the system.

- **Last updated:** 2026-06-12

---

## 1. The name

**Nook.** A small, sheltered corner of a home. It captures the product exactly: a snug,
private space where two people keep what they share. It is short, warm, easy to say, and
hands us a ready-made visual world (alcoves, arches, niches) and a typographic gift (the
paired round **o**'s).

**Runners-up worth keeping on file:** *Keep* (the security double-meaning is the sharpest
conceptual fit, but collides with Google Keep) and *Larder* (most distinctive).

---

## 2. Brand essence

| | |
| --- | --- |
| **Essence** | A bright little corner that's just yours. |
| **Personality** | Warm, private, confident, quietly clever. A well-painted room, not a beige one. |
| **Promise** | What you keep here stays yours. Only the two of you can read it. |
| **Feels like** | Coming home and knowing exactly where everything is. |
| **Not** | Corporate, clinical, "secure-and-grey," loud, or cute-to-the-point-of-twee. |

The tension we hold on purpose: **domestic warmth** expressed through a **colourful,
high-contrast** system. Privacy software usually looks cold. Nook looks like a home.

---

## 3. Voice & tone

Plain, warm, and direct. Speak from the user's side of the screen. Name things by what
people recognise, never by how the system is built.

- **Canadian English spelling.** Use "colour," "behaviour," "centre," "licence" (noun) /
  "license" (verb), "recognise," and so on. When in doubt, follow the *Canadian Oxford
  Dictionary*.
- **No em-dashes in prose.** An em-dash reads as American editorial style. Use a comma, a
  colon, a semicolon, or a new sentence instead. One per sentence is the absolute ceiling if
  an em-dash is genuinely the clearest choice; never use one decoratively.
- **Sentence case** everywhere. No Title Case Buttons.
- **Active voice.** A control says what it does: "Add item," "Send invite," "Save changes."
- **An action keeps its name through the flow.** "Send invite" → toast "Invite sent."
- **Errors don't apologise and are never vague.** Say what happened and how to fix it.
- **Empty states invite action**, they don't fill silence.

**Examples**

| Context | ✅ Do | 🚫 Don't |
| --- | --- | --- |
| Empty list | "Nothing here yet. Add the first thing you need." | "No items found." |
| Sync pending | "Saving… we'll sync this when you're back online." | "Error: request queued (offline)." |
| Invite | "Send Sam a link to join your household." | "Provision a new household member credential." |
| Lost password | "Your passphrase unlocks everything: there is no way for us to recover it. Keep your recovery key safe." | "Password cannot be reset." |

The privacy story is told plainly, never with fear: "Only the two of you can read what's in
here," not "Military-grade encryption."

---

## 4. Logo

### 4.1 The mark: the niche

The logomark is an **arch with a small shape nestled inside it**: a niche holding a kept
thing. It is the whole brand in one glyph: a private little nook for your stuff.

- **Primary form:** single-colour with the inner shape knocked out (negative space). Works
  on any background, any size.
- **Playful form:** two-tone (persimmon arch, jade dot), for friendly, large-format use.
- See `BRAND_GUIDELINES.html` and §11 for the SVG.

### 4.2 The wordmark

`nook` set in **Bricolage Grotesque**, heavy weight, **lowercase**. The two round **o**'s are
the typographic signature; treat them as the two nooks. Never replace them with a different
font or stretch them.

### 4.3 Clearspace & minimum size

- **Clearspace:** keep a margin equal to the height of the arch's opening on all sides.
- **Minimum size:** mark no smaller than 20px; wordmark no smaller than 16px cap height.

### 4.4 Misuse

Don't: recolour outside the palette · add shadows, bevels, or gradients to the mark ·
stretch or rotate · outline the wordmark · place the low-contrast colour pairs together ·
set the wordmark in Title Case or another typeface.

---

## 5. The arch motif (signature)

The arch is the one bold, recurring device. Use it with restraint so it stays memorable:

- **Arch-topped panels** for hero blocks and feature cards (one rounded-arch top edge).
- **Section markers** as small arches rather than bullets or numbers.
- Keep everything *around* the arch quiet: disciplined spacing, flat colour, no extra
  ornament. Spend the boldness here and nowhere else.

---

## 6. Colour

Colourful **and** high-contrast. The vivid "paints" carry energy; **ink** and **chalk**
carry legibility. All text on a solid brand-colour background uses **white (chalk)**. Ink is
for text on light surfaces only. The HTML demo shows the live white-on-colour contrast ratios.

### 6.1 Core palette

| Token | Hex (light) | Role | Text on it |
| --- | --- | --- | --- |
| `--ink` | `#1A1410` | Primary text, dark fills, high-contrast spine | `--chalk` |
| `--chalk` | `#FAF4EA` | Paper / light surfaces | `--ink` |
| `--persimmon` | `#FF5A36` | Primary: main actions, the arch, brand moments | `--chalk` |
| `--jade` | `#00A98F` | Secondary: success, confirmations, the "kept" dot | `--chalk` |
| `--cobalt` | `#3047FF` | Accent: links, focus, info | `--chalk` |
| `--amber` | `#FFB02E` | Highlight: badges, pending, emphasis | `--chalk` |

### 6.2 Expanded accents & semantics

| Token | Hex | Use |
| --- | --- | --- |
| `--orchid` | `#C44BD9` | Optional extra accent for range (illustration, charts) |
| `--success` | `#00A98F` (jade) | Synced / confirmed |
| `--warning` | `#FFB02E` (amber) | Pending / attention |
| `--danger` | `#E5392B` | Destructive actions, hard errors |
| `--info` | `#3047FF` (cobalt) | Neutral information |

### 6.3 Neutrals (warm-tinted)

`--ink #1A1410` · `--slate #4A433B` · `--stone #7A7268` · `--ash #C9C1B5` ·
`--bone #EBE5DA` · `--chalk #FAF4EA`

### 6.4 Dark mode (first-class)

| Token | Hex |
| --- | --- |
| `--bg` | `#14110D` |
| `--surface` | `#211C16` |
| `--surface-2` | `#2C261E` |
| `--text` | `#F5EFE4` |
| `--muted` | `#B0A899` |
| `--border` | `#3A332A` |
| `--persimmon` | `#FF6E4D` |
| `--jade` | `#2BC9AE` |
| `--cobalt` | `#6A78FF` |
| `--amber` | `#FFC04F` |

### 6.5 Contrast rules

- **All text on a solid brand-colour fill uses white (chalk).** No exceptions for persimmon,
  jade, cobalt, amber, orchid, or danger fills.
- **Ink** is for text on light surfaces (`--chalk`, `--surface`, `--surface-2`) only.
- Never put persimmon text on jade or vice-versa; vivid-on-vivid fails contrast.
- Colour is never the only signal; always pair it with text, icon, or shape.

---

## 7. Typography

| Role | Typeface | Weights | Use |
| --- | --- | --- | --- |
| **Display** | Bricolage Grotesque | 700 / 800 | Headlines, wordmark, big brand moments. Characterful; use with restraint. |
| **Body, UI & labels** | Hanken Grotesk | 400 / 500 / 600 | Everything readable, plus labels/eyebrows (uppercase, 600, +0.06em tracking) and data (tabular figures). One sans does double duty (no third font). |

Two faces only, both sans-serif. Labels are the body face uppercased, not a separate typeface.

> In-app, the UI may fall back to the system stack for performance (see `STYLE.md`); the
> brand faces above are for identity and marketing surfaces.

**Type scale** (1.25 ratio): 12 · 14 · 16 (body floor; never below 16px for inputs to
avoid iOS zoom) · 20 · 25 · 31 · 39 · 49px. Display at tight tracking (-0.02em); body at
normal; labels/eyebrows in Hanken Grotesk uppercase at 600 weight with +0.06em tracking, sized 13px and up so they stay clearly visible. Use tabular figures for data so columns of numbers align.

---

## 8. Application in the app

How the identity maps to the product (ties to `STYLE.md` tokens):

- **Primary button:** persimmon fill, chalk (white) text, `--radius-md`. Pressed state darkens 8%.
- **Secondary button:** ink outline on chalk; cobalt text for links.
- **List row:** chalk/surface, ink text, jade check when complete, six-dot drag handle.
- **Sync badges:** amber fill, white text = pending; jade fill, white text = just synced.
- **Destructive:** danger text/outline, confirmation required, placed out of the easy thumb zone.
- **Focus:** 2px cobalt ring, always visible for keyboard users.

---

## 9. Accessibility

- Meet WCAG **AA** for text and UI; aim higher for body copy.
- Visible keyboard focus on every interactive element.
- Respect `prefers-reduced-motion`: arches and transitions settle instantly.
- Touch targets ≥ 44px (prefer 48px).
- Don't rely on colour alone; pair with label, icon, or shape.

---

## 10. Quick do / don't

| ✅ Do | 🚫 Don't |
| --- | --- |
| Lead with one bold colour block + the arch | Spread every colour everywhere at once |
| White text on every coloured fill; ink only on light surfaces | Mix ink text onto coloured fills |
| Keep the arch the single signature | Add shadows, gradients, extra ornament |
| Write plainly, sentence case | Use fear-marketing or jargon |
| Let the wordmark's o's breathe | Re-set the wordmark in another font |

---

## 11. Logomark SVG

Primary (single-colour, knockout). Set `fill` to any one brand colour.

```svg
<svg viewBox="0 0 48 48" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Nook">
  <path fill="#FF5A36" fill-rule="evenodd"
        d="M9 43 V20 a15 15 0 0 1 30 0 V43 a1 1 0 0 1-1 1 H10 a1 1 0 0 1-1-1 Z
           M24 32 a6.5 6.5 0 1 0 0-13 a6.5 6.5 0 1 0 0 13 Z"/>
</svg>
```

Two-tone (playful): persimmon arch + jade dot.

```svg
<svg viewBox="0 0 48 48" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Nook">
  <path fill="#FF5A36" d="M9 43 V20 a15 15 0 0 1 30 0 V43 a1 1 0 0 1-1 1 H10 a1 1 0 0 1-1-1 Z"/>
  <circle cx="24" cy="25.5" r="6.5" fill="#00A98F"/>
</svg>
```
