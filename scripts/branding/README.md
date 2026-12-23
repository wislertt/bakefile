# Branding generators

These scripts build every brand asset in `docs/site/img/brand/`. [`BRAND.md`](./BRAND.md) holds the design decisions.

## Files

| File           | What it holds                                                                                             |
| -------------- | --------------------------------------------------------------------------------------------------------- |
| `brand.py`     | Colours, the geometry of the mark, the outlined text and the SVG of the mark, the wordmark and the lockup |
| `build.py`     | Writes every asset and prints the contrast ratios that `BRAND.md` quotes                                  |
| `preview.html` | Shows the committed assets on the light and the dark surface                                              |
| `fonts/`       | Outfit for the wordmark and Inter for the OG card tagline, each with its license                          |

## Assets

| Asset                                                         | Source                                                 |
| ------------------------------------------------------------- | ------------------------------------------------------ |
| `bakefile-mark.svg`, `bakefile-mark-256.png`, `-512.png`      | Full drawing                                           |
| `bakefile-mark-small.svg`                                     | Small drawing, for sizes under 32 px                   |
| `bakefile-mark-mono-dark.svg`, `bakefile-mark-mono-white.svg` | Full drawing in one colour                             |
| `bakefile-wordmark.svg`, `bakefile-wordmark-dark.svg`         | Outfit Bold outlines                                   |
| `bakefile-lockup.svg`, `bakefile-lockup-dark.svg`             | Mark and wordmark                                      |
| `favicon-16.png`, `favicon-32.png`, `favicon-48.png`          | Small drawing at 16 px, full drawing at 32 and 48 px   |
| `favicon.ico`                                                 | 16 and 24 px from the small drawing, 32 and 48 px full |
| `apple-touch-icon.png`                                        | 180 px, opaque light surface                           |
| `og-card-light.png`, `og-card-dark.png`                       | 1200 by 630, lockup and tagline                        |

The README and published PyPI pages load the lockup files by URL, and the docs site loads the favicon, the lockup and the OG cards by path. Keep those file names.

## Rebuild

Run from the repo root. `build.py` declares its dependencies inline, so [uv](https://docs.astral.sh/uv/) installs them on the fly:

```bash
uv run scripts/branding/build.py
```

It writes straight into `docs/site/img/brand/`, so `git status` shows what changed. Every dependency ships a wheel, so the build needs no system library.

## Preview

Open `scripts/branding/preview.html` in a browser. It loads the assets by relative path, so it also works from a server started at the repo root:

```bash
python3 -m http.server 8742
```

Then open `http://localhost:8742/scripts/branding/preview.html`.

## Font licenses

`fonts/Outfit.ttf` is [Outfit](https://fonts.google.com/specimen/Outfit) by the Outfit Project Authors, under the [SIL Open Font License 1.1](./fonts/Outfit-OFL.txt). `fonts/Inter.ttf` is [Inter](https://fonts.google.com/specimen/Inter) by Rasmus Andersson, also under the OFL 1.1, in [`fonts/Inter-OFL.txt`](./fonts/Inter-OFL.txt). The committed assets contain outlined paths only.
