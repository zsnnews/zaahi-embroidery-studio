"""Stitch geometry primitives (all units are millimetres).

These are the building blocks used by the native engine:
  row_fill      - tatami / underlay rows inside a polygon, split into
                  continuous sections so the needle does not cross gaps
  satin_path    - satin (or open zigzag) along a centerline with width
  run_path      - running / bean stitch along a polyline
"""
from __future__ import annotations

import math

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Point, Polygon, MultiPolygon, GeometryCollection


def _segments(geom):
    if geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom]
    if isinstance(geom, (MultiLineString, GeometryCollection)):
        return [g for g in geom.geoms if isinstance(g, LineString) and not g.is_empty]
    return []


def polygons_of(geom):
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, (MultiPolygon, GeometryCollection)):
        return [g for g in geom.geoms if isinstance(g, Polygon) and not g.is_empty]
    return []


def split_line(a, b, max_len):
    """Points after a (excluding a) up to b, each step <= max_len."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = float(np.linalg.norm(b - a))
    n = max(1, int(math.ceil(d / max_len - 1e-9)))
    return [tuple(a + (b - a) * (i / n)) for i in range(1, n + 1)]


def row_fill(poly, angle_deg, spacing, stitch_len, stagger=4, min_seg=0.25):
    """Return a list of sections; each section is a list of (x, y) points."""
    if poly.is_empty or poly.area < 0.05:
        return []
    rot = affinity.rotate(poly, -angle_deg, origin=(0, 0))
    minx, miny, maxx, maxy = rot.bounds
    ys = np.arange(miny + spacing / 2.0, maxy, spacing)
    rows = []
    for y in ys:
        inter = rot.intersection(LineString([(minx - 1, y), (maxx + 1, y)]))
        segs = sorted(((min(s.coords[0][0], s.coords[-1][0]), max(s.coords[0][0], s.coords[-1][0]))
                       for s in _segments(inter)), key=lambda s: s[0])
        rows.append([(x0, x1) for x0, x1 in segs if x1 - x0 >= min_seg])

    used = [[False] * len(r) for r in rows]
    sections = []
    for r0 in range(len(rows)):
        for s0 in range(len(rows[r0])):
            if used[r0][s0]:
                continue
            chain = [(r0, s0)]
            used[r0][s0] = True
            r, s = r0, s0
            while r + 1 < len(rows):
                cur = rows[r][s]
                best, best_ov = None, 0.0
                for j, nxt in enumerate(rows[r + 1]):
                    if used[r + 1][j]:
                        continue
                    ov = min(cur[1], nxt[1]) - max(cur[0], nxt[0])
                    if ov > best_ov:
                        best, best_ov = j, ov
                if best is None:
                    break
                r, s = r + 1, best
                used[r][s] = True
                chain.append((r, s))
            sections.append(chain)

    out = []
    for chain in sections:
        pts = []
        for k, (r, s) in enumerate(chain):
            x0, x1 = rows[r][s]
            y = ys[r]
            off = ((r % stagger) / stagger) * stitch_len if stagger > 1 else 0.0
            first = math.floor((x0 - off) / stitch_len) + 1
            inner = []
            x = first * stitch_len + off
            while x < x1:
                if x - x0 > stitch_len * 0.3 and x1 - x > stitch_len * 0.3:
                    inner.append(x)
                x += stitch_len
            xs = [x0] + inner + [x1]
            if k % 2 == 1:
                xs = xs[::-1]
            row_pts = [(xx, y) for xx in xs]
            if pts:
                # Connect rows; keep the connecting stitch short.
                pts.extend(split_line(pts[-1], row_pts[0], stitch_len)[:-1])
            pts.extend(row_pts)
        if len(pts) >= 2:
            back = affinity.rotate(LineString(pts), angle_deg, origin=(0, 0))
            out.append(list(back.coords))
    return out


def run_path(points, stitch_len, repeats=1, closed=False):
    """Running stitch along a polyline. repeats=3 gives a bean (triple) stitch."""
    pts = [tuple(p) for p in points]
    if closed and pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        out.extend(split_line(a, b, stitch_len))
    if repeats >= 3:
        bean = [out[0]]
        for a, b in zip(out, out[1:]):
            bean.extend([b, a, b])
        out = bean
    return out


def _interp_widths(line: LineString, widths, d):
    coords = list(line.coords)
    cum = [0.0]
    for a, b in zip(coords, coords[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    if len(widths) != len(coords):
        return float(np.median(widths)) if widths else 1.0
    return float(np.interp(d, cum, widths))


def satin_path(points, widths, spacing, pull_comp=0.2, closed=False, extend=True, max_width=10.0):
    """Satin / zigzag along a centerline. Returns (stitches, rails).

    spacing is peak-to-peak (same-side) distance, like Ink/Stitch's
    zigzag spacing. rails = (left_points, right_points) for underlay.
    """
    pts = [tuple(p) for p in points]
    if closed and pts[0] != pts[-1]:
        pts.append(pts[0])
    if len(pts) < 2:
        return [], ([], [])
    line = LineString(pts)
    if line.length < 0.3:
        return [], ([], [])
    ws = list(widths) if widths else [1.0] * len(pts)
    if closed and len(ws) == len(pts) - 1:
        ws.append(ws[0])
    if len(ws) >= 5:
        # Smooth skeleton width noise so satin edges stay clean.
        k = 5
        padded = np.pad(np.array(ws, float), k // 2, mode="wrap" if closed else "edge")
        ws = list(np.convolve(padded, np.ones(k) / k, mode="valid"))
    if extend and not closed:
        # Skeletons stop about half a width short of the shape's tips.
        a, b = np.array(pts[0]), np.array(pts[1])
        c, d = np.array(pts[-1]), np.array(pts[-2])
        e0 = min(ws[0] * 0.45, 2.0)
        e1 = min(ws[-1] * 0.45, 2.0)
        u0 = (a - b) / (np.linalg.norm(a - b) or 1)
        u1 = (c - d) / (np.linalg.norm(c - d) or 1)
        pts = [tuple(a + u0 * e0)] + pts + [tuple(c + u1 * e1)]
        ws = [ws[0]] + ws + [ws[-1]]
        line = LineString(pts)
    L = line.length
    step = spacing / 2.0
    n = max(2, int(L / step) + 1)
    ds = np.linspace(0, L, n)
    left, right, stitches = [], [], []
    for i, dd in enumerate(ds):
        p = np.array(line.interpolate(dd).coords[0])
        p0 = np.array(line.interpolate(max(0, dd - 0.6)).coords[0])
        p1 = np.array(line.interpolate(min(L, dd + 0.6)).coords[0])
        t = p1 - p0
        nt = np.linalg.norm(t)
        if nt < 1e-9:
            continue
        t /= nt
        nrm = np.array([-t[1], t[0]])
        w = min(max_width, _interp_widths(line, ws, dd)) + pull_comp
        lp, rp = tuple(p + nrm * w / 2), tuple(p - nrm * w / 2)
        left.append(lp)
        right.append(rp)
        stitches.append(lp if i % 2 == 0 else rp)
    return stitches, (left, right)


def offset_rail(rail_a, rail_b, frac):
    """Points between two rails: frac 0 -> rail_a, 1 -> rail_b."""
    return [tuple(np.array(a) * (1 - frac) + np.array(b) * frac) for a, b in zip(rail_a, rail_b)]


def tie(p, q, length=0.4):
    """Lock stitches at p, pointing toward q."""
    p, q = np.array(p, float), np.array(q, float)
    u = q - p
    n = np.linalg.norm(u)
    u = u / n if n > 1e-9 else np.array([1.0, 0.0])
    a = tuple(p + u * length)
    return [tuple(p), a, tuple(p), a, tuple(p)]


def path_inside(a, b, region, tol=0.3):
    if region is None:
        return False
    return region.buffer(tol).contains(LineString([a, b]))
