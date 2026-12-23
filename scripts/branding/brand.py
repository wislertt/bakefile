import io
import math
from functools import cache
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).parent

RED = "#EE5A36"
AMBER = "#F6A21E"
RED_DEEP = "#C43D1C"
WHITE = "#FFFFFF"
LIGHT = {"surface": "#FAF7F2", "glow": "#FFFFFF", "ink": "#2B1B12", "ink_soft": "#6B574B"}
DARK = {"surface": "#16171C", "glow": "#1F2027", "ink": "#FFF3E2", "ink_soft": "#B8AC9F"}
MODES = {"light": LIGHT, "dark": DARK}

BOX = 64
MID = BOX / 2
# the left edge sits on a whole pixel at 32, 48, 256 and 512 px
FULL = {"left": 12, "tip": 59.5, "half": 26, "gap": 2.3, "radius": 1.3, "layers": 2, "top": 3}
# scaled by 52/47.5 so the left edge sits on a whole pixel at 16 and 24 px
SMALL = {
    "left": 8,
    "tip": 60,
    "half": 28.463,
    "gap": 4.16,
    "radius": 1.75,
    "layers": 1,
    "top": 2.32,
}

WORD = "bakefile"
WORD_FONT = ("Outfit.ttf", 700)
WORD_SIZE = 42
LOCKUP_GAP = 14
PAD = 2

TAGLINE = "An OOP task runner. Write tasks once, reuse everywhere."
TAG_FONT = ("Inter.ttf", 500)


def num(v):
    return f"{v:.3f}".rstrip("0").rstrip(".")


def clip(poly, origin, normal, lo, hi):
    def depth(p):
        return (p[0] - origin[0]) * normal[0] + (p[1] - origin[1]) * normal[1]

    for sign, limit in ((1, hi), (-1, -lo)):
        out = []
        for a, b in zip(poly, poly[1:] + poly[:1], strict=True):
            da, db = sign * depth(a) - limit, sign * depth(b) - limit
            if da <= 0:
                out.append(a)
            if da * db < 0:
                t = da / (da - db)
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        poly = out
    return poly


def corners(poly, radius):
    for prev, cur, nxt in zip(poly[-1:] + poly[:-1], poly, poly[1:] + poly[:1], strict=True):
        din = math.dist(prev, cur)
        dout = math.dist(cur, nxt)
        uin = ((cur[0] - prev[0]) / din, (cur[1] - prev[1]) / din)
        uout = ((nxt[0] - cur[0]) / dout, (nxt[1] - cur[1]) / dout)
        side = 1 if uin[0] * uout[1] - uin[1] * uout[0] > 0 else -1
        turn = math.acos(max(-1, min(1, uin[0] * uout[0] + uin[1] * uout[1])))
        cut = radius * math.tan(turn / 2)
        if cut > min(din, dout) / 2:
            raise ValueError(f"radius {radius} does not fit the corner at {cur}")
        start = (cur[0] - uin[0] * cut, cur[1] - uin[1] * cut)
        end = (cur[0] + uout[0] * cut, cur[1] + uout[1] * cut)
        centre = (start[0] - side * uin[1] * radius, start[1] + side * uin[0] * radius)
        yield start, end, centre, side


def rounded(poly, radius):
    r = num(radius)
    cmds = [
        f"L{num(start[0])} {num(start[1])}A{r} {r} 0 0 {int(side > 0)} {num(end[0])} {num(end[1])}"
        for start, end, _, side in corners(poly, radius)
    ]
    return "M" + "".join(cmds)[1:] + "Z"


def slice_parts(spec):
    left, tip, half = spec["left"], spec["tip"], spec["half"]
    triangle = [(left, MID - half), (tip, MID), (left, MID + half)]
    run = math.hypot(tip - left, half)
    normal = (-half / run, -(tip - left) / run)
    height = 2 * half * (tip - left) / run
    layers, gap = spec["layers"], spec["gap"]
    layer = (height - layers * gap) / (layers + spec["top"])
    base = triangle[2]
    amber = [
        clip(triangle, base, normal, n * (layer + gap), n * (layer + gap) + layer)
        for n in range(layers)
    ]
    red = clip(triangle, base, normal, layers * (layer + gap), height + 1)
    return amber, red


def mark_paths(spec, dx=0, dy=0):
    amber, red = slice_parts(spec)

    def path(poly):
        return rounded([(x + dx, y + dy) for x, y in poly], spec["radius"])

    return "".join(path(p) for p in amber), path(red)


def mark_bounds(spec):
    amber, red = slice_parts(spec)
    r = spec["radius"]
    centres = [c for poly in [*amber, red] for _, _, c, _ in corners(poly, r)]
    xs, ys = [c[0] for c in centres], [c[1] for c in centres]
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


def mark_body(spec, colours, dx=0, dy=0):
    amber, red = mark_paths(spec, dx, dy)
    if colours[0] == colours[1]:
        return f'<path d="{amber}{red}" fill="{colours[0]}"/>'
    return f'<path d="{amber}" fill="{colours[0]}"/><path d="{red}" fill="{colours[1]}"/>'


@cache
def font(name, weight):
    src = TTFont(HERE / "fonts" / name)
    buf = io.BytesIO()
    instancer.instantiateVariableFont(src, {"wght": weight}).save(buf)
    return TTFont(io.BytesIO(buf.getvalue())), buf.getvalue()


def text(string, face, size):
    ttf, data = font(*face)
    scale = size / ttf["head"].unitsPerEm
    buf = hb.Buffer()
    buf.add_str(string)
    buf.guess_segment_properties()
    hb.shape(hb.Font(hb.Face(data)), buf, {"kern": True, "liga": False})
    glyphs = ttf.getGlyphSet()
    order = ttf.getGlyphOrder()
    rec = DecomposingRecordingPen(glyphs)
    x = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions, strict=True):
        shift = (scale, 0, 0, -scale, (x + pos.x_offset) * scale, 0)
        glyphs[order[info.codepoint]].draw(TransformPen(rec, shift))
        x += pos.x_advance
    bounds = BoundsPen(None)
    rec.replay(bounds)
    return rec, bounds.bounds, ttf["OS/2"].sxHeight * scale


def text_path(rec, dx, dy, scale=1.0):
    pen = SVGPathPen(None, ntos=num)
    rec.replay(TransformPen(pen, (scale, 0, 0, scale, dx, dy)))
    return pen.getCommands()


def svg(view, body, label, scale=1.0):
    x, y, w, h = view
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{num(x)} {num(y)} {num(w)} {num(h)}" '
        f'width="{num(w * scale)}" height="{num(h * scale)}" role="img" aria-label="{label}">'
        f"{body}</svg>\n"
    )


def mark_svg(spec=FULL, colours=(AMBER, RED)):
    return svg((0, 0, BOX, BOX), mark_body(spec, colours), "bakefile logo", 4)


def wordmark_svg(mode):
    rec, (x0, y0, x1, y1), _ = text(WORD, WORD_FONT, WORD_SIZE)
    w, h = math.ceil(x1 - x0 + 2 * PAD), math.ceil(y1 - y0 + 2 * PAD)
    d = text_path(rec, (w - x0 - x1) / 2, (h - y0 - y1) / 2)
    body = f'<path d="{d}" fill="{MODES[mode]["ink"]}"/>'
    return svg((0, 0, w, h), body, "bakefile wordmark", 4)


def lockup_parts(mode):
    mx0, my0, mx1, my1 = mark_bounds(FULL)
    rec, (x0, _, x1, _), xheight = text(WORD, WORD_FONT, WORD_SIZE)
    width = mx1 - mx0 + LOCKUP_GAP + x1 - x0
    w, h = math.ceil(width + 2 * PAD), math.ceil(my1 - my0 + 2 * PAD)
    dx, dy = (w - width) / 2 - mx0, h / 2 - MID
    tx = mx1 + dx + LOCKUP_GAP - x0
    body = mark_body(FULL, (AMBER, RED), dx, dy)
    body += f'<path d="{text_path(rec, tx, h / 2 + xheight / 2)}" fill="{MODES[mode]["ink"]}"/>'
    return body, w, h


def lockup_svg(mode):
    body, w, h = lockup_parts(mode)
    return svg((0, 0, w, h), body, "bakefile logo", 4)


def luminance(colour):
    rgb = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
