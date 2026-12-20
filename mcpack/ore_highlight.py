"""Make ore veins stand out against their host block.

An ore texture is "host block + ore pixels". We find the ore pixels by diffing
against the host texture, boost their saturation/contrast, paint a solid outline
in a bright glow color around them, and optionally draw a border round the whole
block so it is easy to spot in a dark cave.
"""
from __future__ import annotations

import colorsys
import math
from PIL import Image

DEFAULT_STYLE = {
    "threshold": 12,     # per-channel difference vs. host that counts as "ore"
    "saturation": 1.5,   # multiply ore pixel saturation
    "contrast": 0.35,    # push ore pixels away from the host's brightness (0..1)
    "boost": True,       # apply saturation/contrast to the vein (False = vanilla vein pixels)
    "frame_dash": 2,     # dash length in pixels when frame_glow lists several colors
    "frame_pattern": "dash",  # "dash": hard alternating dashes; "swirl": colors blend smoothly and twist round the block
    "swirl_turns": 2,    # swirl: how many times the colors go round the block
    "outline": 1.0,      # how strongly the outline pixels blend toward the glow color (0..1)
    "outline_width": 1,  # outline thickness in pixels around the vein
    "diagonal": True,    # also outline diagonal neighbours (closes gaps at corners)
    "frame": 2,          # width in pixels of a solid border round the block edge (0 = none)
}


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _lum(p) -> float:
    return (0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2]) / 255.0


def ore_mask(ore: Image.Image, base: Image.Image, threshold: int) -> set[tuple[int, int]]:
    op, bp = ore.load(), base.load()
    mask = set()
    for y in range(ore.height):
        for x in range(ore.width):
            if max(abs(a - b) for a, b in zip(op[x, y], bp[x, y])) > threshold:
                mask.add((x, y))
    return mask


def _boost(p, base_lum: float, style: dict):
    r, g, b, a = p
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    s = min(1.0, s * style["saturation"])
    c = style["contrast"]
    v = v + c * (1 - v) if v >= base_lum else v * (1 - c)
    nr, ng, nb = colorsys.hsv_to_rgb(h, s, min(1.0, max(0.0, v)))
    return (round(nr * 255), round(ng * 255), round(nb * 255), a)


def highlight(ore: Image.Image, base: Image.Image | None, style: dict,
              mode: str = "overlay", glow: str | None = None,
              return_painted: bool = False, frame_glow: str | list[str] | None = None):
    """Return a highlighted copy of `ore`.

    mode "overlay": ore pixels = pixels that differ from `base` (stone, deepslate, ...).
    mode "whole":   the whole texture is the ore (e.g. ancient debris); `base` unused.
    With return_painted=True, also return the set of outline/frame pixels painted
    in the glow color (used to build emissive overlays). `frame_glow` colors the
    block border; it defaults to `glow`. Give a list of colors for a dashed border.
    """
    st = {**DEFAULT_STYLE, **style}
    ore = ore.convert("RGBA")
    out = ore.copy()
    px = out.load()

    if mode == "whole":
        mask = {(x, y) for y in range(ore.height) for x in range(ore.width)}
        base_lum = 0.5
    else:
        if base is None:
            raise ValueError("overlay mode needs a base texture")
        base = base.convert("RGBA")
        if base.size != ore.size:
            base = base.resize(ore.size, Image.NEAREST)
        mask = ore_mask(ore, base, st["threshold"])
        pixels = list(base.getdata())
        base_lum = sum(_lum(p) for p in pixels) / len(pixels)

    boosted = {}
    for (x, y) in mask:
        boosted[(x, y)] = _boost(px[x, y], base_lum, st) if st["boost"] else px[x, y]
    for xy, v in boosted.items():
        px[xy] = v

    glow_rgb = _hex(glow) if glow else _auto_glow(boosted)
    gr, gg, gb = glow_rgb
    k = st["outline"]
    frame = frame_pixels(ore.size, st.get("frame", 0))
    outline = (outline_pixels(mask, ore.size, st) - mask - frame) if mode != "whole" else set()
    if k > 0:
        for (x, y) in outline:
            r, g, b, a = px[x, y]
            px[x, y] = (round(r + (gr - r) * k), round(g + (gg - g) * k),
                        round(b + (gb - b) * k), 255 if k >= 1 else a)
    # The block border is drawn last and solid, over ore pixels too, so it is an
    # unbroken square round every face.
    # frame_glow: one color, or a list of colors drawn as alternating dashes.
    if isinstance(frame_glow, str):
        frame_glow = [frame_glow]
    colors = [_hex(c) for c in frame_glow] if frame_glow else [glow_rgb]
    dash = max(1, int(st["frame_dash"]))
    for (x, y) in frame:
        if st["frame_pattern"] == "swirl" and len(colors) > 1:
            px[x, y] = (*_swirl(x, y, ore.size, colors, st["swirl_turns"]), 255)
        else:
            px[x, y] = (*colors[((x + y) // dash) % len(colors)], 255)
    painted = (outline if k > 0 else set()) | frame
    return (out, painted) if return_painted else out


def _swirl(x: int, y: int, size: tuple[int, int], colors: list, turns) -> tuple[int, int, int]:
    """Blend smoothly between the colors going round the block; each ring inward is
    turned a little further, so the bands twist like a swirl instead of meeting edge-on."""
    w, h = size
    cx, cy = (w - 1) / 2, (h - 1) / 2
    ring = min(x, y, w - 1 - x, h - 1 - y)
    angle = math.atan2(y - cy, x - cx)
    t = (angle / (2 * math.pi) * turns + ring * 0.3) % 1.0
    pos = t * len(colors)
    i = int(pos) % len(colors)
    f = pos - int(pos)
    f = f * f * (3 - 2 * f)  # ease so each color holds a moment before it mixes
    a, b = colors[i], colors[(i + 1) % len(colors)]
    return tuple(round(a[c] + (b[c] - a[c]) * f) for c in range(3))


def _auto_glow(boosted: dict) -> tuple[int, int, int]:
    """Brightest, fully saturated version of the average vein color."""
    if not boosted:
        return (255, 255, 255)
    n = len(boosted)
    avg = [sum(p[i] for p in boosted.values()) / n / 255 for i in range(3)]
    h, s, _ = colorsys.rgb_to_hsv(*avg)
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, min(1.0, s * 1.2), 1.0))


def outline_pixels(mask: set, size: tuple[int, int], style: dict) -> set[tuple[int, int]]:
    """Host pixels within `outline_width` of the vein (4- or 8-connected rings)."""
    w, h = size
    steps = ((1, 0), (-1, 0), (0, 1), (0, -1))
    if style.get("diagonal", True):
        steps += ((1, 1), (1, -1), (-1, 1), (-1, -1))
    ring, frontier = set(), set(mask)
    for _ in range(max(0, int(style.get("outline_width", 1)))):
        nxt = set()
        for (x, y) in frontier:
            for dx, dy in steps:
                n = (x + dx, y + dy)
                if 0 <= n[0] < w and 0 <= n[1] < h and n not in mask and n not in ring:
                    nxt.add(n)
        ring |= nxt
        frontier = nxt
    return ring


def frame_pixels(size: tuple[int, int], width: int) -> set[tuple[int, int]]:
    w, h = size
    width = max(0, int(width or 0))
    return {(x, y) for y in range(h) for x in range(w)
            if x < width or y < width or x >= w - width or y >= h - width}
