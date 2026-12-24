# bakefile-preview.gif

Terminal preview GIF used in README and directory listings (Terminal Trove, etc).

## Dependencies

- [vhs](https://github.com/charmbracelet/vhs) >= 0.12.1 (0.12.0 has a bug where no output file is written: charmbracelet/vhs#787)
- bakefile (`uv tool install bakefile` or `pip install bakefile`)
- cargo
- bat
- ffmpeg + uv + project dev deps with Pillow (still PNG only)

## Theme

The three tapes share one theme, built from the dark colours in
[`BRAND.md`](../../../../../scripts/branding/BRAND.md): background `#16171C`, text
`#FFF3E2`, red `#EE5A36` and yellow `#F6A21E`. vhs reads one key per terminal colour
(`red`, `brightRed`) and ignores a `palette` list.

## Render

```bash
cargo build          # once, so `bake build` finishes fast
vhs bakefile.tape    # writes bakefile-preview.gif in this directory
```

On macOS arm64, this records with no global install of `vhs`, `ttyd`, `ffmpeg` or `bat`:

```bash
mise x aqua:charmbracelet/vhs conda:ttyd conda:ffmpeg aqua:sharkdp/bat -- vhs bakefile.tape
```

## Still PNG

`bakefile-preview.png` is a two-column still rendered by separate tapes (not
part of `bakefile.tape`, so re-render it with the script, not `vhs bakefile.tape`):

- left: `bakefile.py` via `bat` (`bat-png.tape`)
- right: `bake --help`, usage header plus the Commands panel and docs footer;
  the Options panel is cropped out (`help-png.tape`, a 860x2200 terminal so
  nothing scrolls)

```bash
./render-png.sh      # renders both tapes and composes bakefile-preview.png
```

`compose-png.py` holds the crop offsets; they are tuned to the tapes' fixed
sizes, so if the help text changes, re-check them against the extracted frames.
