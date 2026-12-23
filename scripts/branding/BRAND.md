# bakefile brand

This file holds the design decisions: the idea, the colours, the tagline and the design constants. [`README.md`](./README.md) describes the generators. Change a value in `brand.py`, rebuild, then update this file.

## Idea

The mark is a run button that is also a slice of layer cake. The two amber layers are the shared base tasks. The red piece on top is your project. The gaps run parallel to the lower edge of the triangle.

"Stack your tasks, then run them" describes the mark inside the project. It is not a tagline and does not appear in public copy.

## Colours

The brand has two hues, red and amber, on warm neutral surfaces. Contrast ratios are WCAG 2 ratios that `build.py` prints.

| Name       | Value     | Role                                                                    |
| ---------- | --------- | ----------------------------------------------------------------------- |
| `red`      | `#EE5A36` | The top piece of the mark. Graphics only.                               |
| `amber`    | `#F6A21E` | The two layers of the mark. Links and active items on the dark surface. |
| `red-deep` | `#C43D1C` | Links and active items on the light surface. Button fill in both modes. |

| Role       | Light     | Dark      | Contrast on its surface |
| ---------- | --------- | --------- | ----------------------- |
| `surface`  | `#FAF7F2` | `#16171C` |                         |
| `glow`     | `#FFFFFF` | `#1F2027` |                         |
| `ink`      | `#2B1B12` | `#FFF3E2` | 15.50:1 and 16.34:1     |
| `ink-soft` | `#6B574B` | `#B8AC9F` | 6.36:1 and 8.04:1       |
| link       | `#C43D1C` | `#F6A21E` | 4.87:1 and 8.61:1       |

- `ink` is the wordmark and body text. `ink-soft` is the OG card tagline and secondary text.
- `glow` is the centre colour of the OG card background. The glow ends before the card edge, so the edge is `surface`.
- White text on a `red-deep` button has 5.21:1.
- `red` has 3.19:1 on the light surface and `amber` has 1.94:1. Neither is a text colour there. Use `red-deep` for links on light.
- `red` has 5.24:1 on the dark surface. Links on dark still use `amber`, so each mode has one link colour.
- The full-colour mark is the same on both surfaces. Only the wordmark changes colour.
- `docs/site/docs.json` maps `colors.primary` and `colors.dark` to `red-deep`, `colors.light` to `amber`, and `background.color` to the two surfaces. `docs/site/custom.css` sets body text to `ink`.

## Tagline

Two versions, one voice. Locked 2026-08-18. Never paraphrase, never add a third.

**Card** (OG card, README subtitle, anywhere the logo appears):

```
An OOP task runner. Write tasks once, reuse everywhere.
```

**Metadata** (`pyproject.toml` description, GitHub About):

```
An OOP task runner. Write tasks once, reuse everywhere. Like a Makefile, but reusable and in Python.
```

Card version stays rival-free (no Makefile up top, see promo-copy rule). Metadata version carries the Makefile keyword for search, at the end where it belongs.

## Design constants

All lengths are units of the 64 by 64 box of `bakefile-mark.svg`. `brand.py` holds every value.

### Mark

- The triangle has corners at (12, 6), (59.5, 32) and (12, 58). Its left edge sits on a whole pixel at 32, 48, 256 and 512 px.
- Two gaps parallel to the lower edge split it into two amber layers and the red piece. Each gap is 2.3 wide.
- Each amber layer is 8.2 thick. The red piece is three layers thick, 24.6.
- Every corner has radius 1.3. Each piece is straight lines and circular arcs. Each amber layer has 4 of each, the red piece 3.
- The triangle sits 3 units right of the box centre, so its weight looks centred.

### Small drawing

- `bakefile-mark-small.svg` is for sizes under 32 px. The 16 px favicon and the 16 and 24 px icons in `favicon.ico` use it.
- It has two amber layers, each 9.4 thick, and a red piece 24.4 thick. Each gap is 3.4 wide and every corner has radius 1.3. A gap is 0.85 px wide at 16 px.
- Its triangle is the full triangle scaled by 52/47.5, with the left edge at 8 and the tip at 60. The left edge sits on a whole pixel at 16 and 24 px.

### Wordmark and lockup

- The wordmark is "bakefile" in Outfit Bold, weight 700, with kerning on and ligatures off. The files hold outlined paths.
- In the lockup the wordmark is set at size 42. The gap between the tip of the mark and the stem of the "b" is 14.
- The tip of the mark points at the middle of the x-height. The x-height is 20.4, so the baseline is 10.2 below the tip.
- The lockup and wordmark files have 2 units of padding. The lockup is 219 by 55.

### Clear space and minimum size

- Keep a quarter of the mark's height clear on every side of the mark and of the lockup.
- The lockup is at least 20 px tall on screen, which is 80 px wide.
- The full drawing is at least 32 px. Under 32 px use the small drawing, and never go under 16 px.

### One-colour use

- Use `bakefile-mark-mono-dark.svg`, in `ink`, on a light background when only one ink is available.
- Use `bakefile-mark-mono-white.svg` on a dark background or on `red-deep`.
- The gaps separate the layers, so keep them open. Do not use a one-colour mark where the full-colour mark fits.

### Other assets

- The apple touch icon is 180 px with an opaque light `surface`, because iOS puts black behind transparency. The mark fills 63% of its height.
- The OG cards are 1200 by 630. The lockup is 620 wide. The tagline is Inter Medium in `ink-soft`, 760 wide, 64 below the lockup.

## Avoid

- A hollow triangle or a triangle in one flat red. Both are too near the asciinema logo.
- A literal cake slice, with icing, a cherry or a side view. It is too near the Cake Build logo.
- New colours for the pieces, a swapped order, or a third hue.
- Closed gaps, changed gap widths or sharper corners.
- A rotated, stretched, outlined or shadowed mark.
- The full-colour mark on a red or amber background.
- `red` or `amber` text on the light surface.

## Asset usage

README logo URLs point at `cdn.jsdelivr.net` (raw GitHub SVGs are blocked in `<img>` on PyPI, see jsdelivr note in project memory).
