# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools>=4.50", "pillow>=10", "resvg-py>=0.2", "uharfbuzz>=0.40"]
# ///
import io

import brand
import resvg_py
from PIL import Image

OUT = brand.HERE.parents[1] / "docs" / "site" / "img" / "brand"

OG_W, OG_H = 1200, 630
OG_LOCKUP_W = 620
OG_TAG_W = 760
OG_GAP = 64
TOUCH = 180
# the mark fills 65% of the touch icon, inside the corners iOS rounds off
TOUCH_VIEW = 80

CONTRAST = [
    ("ink on surface, light", brand.LIGHT["ink"], brand.LIGHT["surface"]),
    ("ink on surface, dark", brand.DARK["ink"], brand.DARK["surface"]),
    ("ink-soft on surface, light", brand.LIGHT["ink_soft"], brand.LIGHT["surface"]),
    ("ink-soft on surface, dark", brand.DARK["ink_soft"], brand.DARK["surface"]),
    ("red-deep on surface, light", brand.RED_DEEP, brand.LIGHT["surface"]),
    ("white on red-deep", brand.WHITE, brand.RED_DEEP),
    ("amber on surface, dark", brand.AMBER, brand.DARK["surface"]),
    ("red on surface, light", brand.RED, brand.LIGHT["surface"]),
    ("red on surface, dark", brand.RED, brand.DARK["surface"]),
    ("amber on surface, light", brand.AMBER, brand.LIGHT["surface"]),
]


def write(name, data):
    path = OUT / name
    if isinstance(data, str):
        path.write_text(data)
    else:
        data.save(path, optimize=True)
    print(f"wrote {path.relative_to(brand.HERE.parents[1])}")


def raster(svg, width):
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=width))
    return Image.open(io.BytesIO(png)).convert("RGBA")


def touch_icon():
    off = (brand.BOX - TOUCH_VIEW) / 2
    body = f'<rect x="{off}" y="{off}" width="{TOUCH_VIEW}" height="{TOUCH_VIEW}" '
    body += f'fill="{brand.LIGHT["surface"]}"/>' + brand.mark_body(
        brand.FULL, (brand.AMBER, brand.RED)
    )
    return brand.svg((off, off, TOUCH_VIEW, TOUCH_VIEW), body, "bakefile logo")


def og_card(mode):
    colours = brand.MODES[mode]
    lockup, lw, lh = brand.lockup_parts(mode)
    scale = OG_LOCKUP_W / lw
    rec, (x0, y0, x1, y1), _ = brand.text(brand.TAGLINE, brand.TAG_FONT, 100)
    tag = OG_TAG_W / (x1 - x0)
    top = (OG_H - (lh * scale + OG_GAP + (y1 - y0) * tag)) / 2
    tag_x = (OG_W - OG_TAG_W) / 2 - x0 * tag
    tag_y = top + lh * scale + OG_GAP - y0 * tag
    # the glow ends before the card edge, so the docs hero meets the page colour
    body = (
        '<defs><radialGradient id="glow" cx="0.5" cy="0.45" r="0.75">'
        f'<stop offset="0" stop-color="{colours["glow"]}"/>'
        f'<stop offset="0.55" stop-color="{colours["surface"]}"/>'
        "</radialGradient></defs>"
        f'<rect width="{OG_W}" height="{OG_H}" fill="url(#glow)"/>'
        f'<g transform="translate({brand.num((OG_W - OG_LOCKUP_W) / 2)} {brand.num(top)}) '
        f'scale({brand.num(scale)})">{lockup}</g>'
        f'<path d="{brand.text_path(rec, tag_x, tag_y, tag)}" fill="{colours["ink_soft"]}"/>'
    )
    return brand.svg((0, 0, OG_W, OG_H), body, "bakefile")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    full = brand.mark_svg()
    small = brand.mark_svg(brand.SMALL)
    write("bakefile-mark.svg", full)
    write("bakefile-mark-small.svg", small)
    write("bakefile-mark-mono-dark.svg", brand.mark_svg(colours=(brand.LIGHT["ink"],) * 2))
    write("bakefile-mark-mono-white.svg", brand.mark_svg(colours=(brand.WHITE,) * 2))
    for mode, suffix in (("light", ""), ("dark", "-dark")):
        write(f"bakefile-wordmark{suffix}.svg", brand.wordmark_svg(mode))
        write(f"bakefile-lockup{suffix}.svg", brand.lockup_svg(mode))
        write(f"og-card-{mode}.png", raster(og_card(mode), OG_W).convert("RGB"))
    for size in (256, 512):
        write(f"bakefile-mark-{size}.png", raster(full, size))
    icons = {size: raster(small if size < 32 else full, size) for size in (16, 24, 32, 48)}
    for size in (16, 32, 48):
        write(f"favicon-{size}.png", icons[size])
    ico = OUT / "favicon.ico"
    icons[48].save(ico, sizes=[(s, s) for s in icons], append_images=list(icons.values())[:-1])
    print(f"wrote {ico.relative_to(brand.HERE.parents[1])}")
    write("apple-touch-icon.png", raster(touch_icon(), TOUCH).convert("RGB"))
    print()
    for label, fg, bg in CONTRAST:
        print(f"{brand.contrast(fg, bg):5.2f}:1  {label} ({fg} on {bg})")


if __name__ == "__main__":
    main()
