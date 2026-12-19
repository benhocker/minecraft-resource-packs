"""Make ore veins stand out against their host block.

An ore texture is "host block + ore pixels". We find the ore pixels by diffing
against the host texture, boost their saturation/contrast, and tint a 1px halo
of host pixels around them.
"""
from __future__ import annotations

import colorsys
from PIL import Image

DEFAULT_STYLE = {
    "threshold": 12,     # per-channel difference vs. host that counts as "ore"
    "saturation": 1.5,   # multiply ore pixel saturation
    "contrast": 0.35,    # push ore pixels away from the host's brightness (0..1)
    "outline": 0.5,      # how strongly the halo pixels blend toward the glow color (0..1)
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
              mode: str = "overlay", glow: str | None = None) -> Image.Image:
    """Return a highlighted copy of `ore`.

    mode "overlay": ore pixels = pixels that differ from `base` (stone, deepslate, ...).
    mode "whole":   the whole texture is the ore (e.g. ancient debris); `base` unused.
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
        boosted[(x, y)] = _boost(px[x, y], base_lum, st)
    for xy, v in boosted.items():
        px[xy] = v

    if mode != "whole" and mask and st["outline"] > 0:
        if glow:
            gr, gg, gb = _hex(glow)
        else:  # brightest, fully saturated version of the average vein color
            n = len(boosted)
            avg = [sum(p[i] for p in boosted.values()) / n / 255 for i in range(3)]
            h, s, _ = colorsys.rgb_to_hsv(*avg)
            gr, gg, gb = (round(c * 255) for c in colorsys.hsv_to_rgb(h, min(1.0, s * 1.2), 1.0))
        k = st["outline"]
        halo = set()
        for (x, y) in mask:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (x + dx, y + dy)
                if 0 <= n[0] < ore.width and 0 <= n[1] < ore.height and n not in mask:
                    halo.add(n)
        for (x, y) in halo:
            r, g, b, a = px[x, y]
            px[x, y] = (round(r + (gr - r) * k), round(g + (gg - g) * k),
                        round(b + (gb - b) * k), a)
    return out
