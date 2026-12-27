"""Brother thread palette matching.

Uses pyembroidery's built-in Brother PEC thread set (the 64 colors the
Brother SE600 shows on its screen) and matches artwork colors to it in
CIE Lab space so the machine display and the design agree.
"""
from __future__ import annotations

import math
from functools import lru_cache

from pyembroidery.EmbThreadPec import get_thread_set


def _srgb_to_linear(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = (_srgb_to_linear(v) for v in rgb)
    x = (r * 0.4124 + g * 0.3576 + b * 0.1805) / 0.95047
    y = (r * 0.2126 + g * 0.7152 + b * 0.0722) / 1.00000
    z = (r * 0.0193 + g * 0.1192 + b * 0.9505) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(a, b) -> float:
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in rgb)


@lru_cache(maxsize=1)
def brother_palette() -> list[dict]:
    out = []
    for t in get_thread_set():
        if t is None:
            continue
        out.append({
            "hex": t.hex_color().lower(),
            "name": t.description,
            "catalog": str(t.catalog_number),
            "brand": "Brother",
            "lab": rgb_to_lab(hex_to_rgb(t.hex_color())),
        })
    return out


def public_palette() -> list[dict]:
    return [{k: v for k, v in t.items() if k != "lab"} for t in brother_palette()]


def match_thread(hex_color: str) -> dict:
    lab = rgb_to_lab(hex_to_rgb(hex_color))
    best = min(brother_palette(), key=lambda t: delta_e(lab, t["lab"]))
    return {k: v for k, v in best.items() if k != "lab"}


def thread_by_hex(hex_color: str) -> dict:
    """Return the palette thread with this exact hex, or the closest one."""
    hex_color = hex_color.lower()
    for t in brother_palette():
        if t["hex"] == hex_color:
            return {k: v for k, v in t.items() if k != "lab"}
    return match_thread(hex_color)
