"""Artwork analysis: color separation, background removal and object extraction.

Output is a list of embroidery objects. Each object is one connected region
of one thread color, stored as:
  * polygons  - exterior ring + holes, in analysis pixels
  * branches  - skeleton centerlines with local widths (used for satin and
                running stitches on narrow shapes)
  * metrics   - area, stroke width statistics, used to pick a stitch type
"""
from __future__ import annotations

import io
import math

import cv2
import networkx as nx
import numpy as np
from PIL import Image
from shapely.geometry import LineString, Polygon, MultiPolygon
from shapely.validation import make_valid
from skimage.morphology import skeletonize

from .threads import match_thread, rgb_to_hex


def _to_lab(rgb_u8: np.ndarray) -> np.ndarray:
    """rgb_u8: (N,3) uint8 -> (N,3) float32 Lab (OpenCV scaling undone)."""
    lab = cv2.cvtColor(rgb_u8.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    lab[:, 0] *= 100.0 / 255.0
    lab[:, 1] -= 128.0
    lab[:, 2] -= 128.0
    return lab


def _foreground_mask(img: np.ndarray, tolerance: float) -> tuple[np.ndarray, np.ndarray, str]:
    """Return (rgb composited on white, foreground mask, background mode)."""
    rgb = img[:, :, :3].astype(np.float32)
    alpha = img[:, :, 3].astype(np.float32) / 255.0
    comp = (rgb * alpha[..., None] + 255.0 * (1 - alpha[..., None])).astype(np.uint8)
    transparent_share = float((img[:, :, 3] < 128).mean())
    if transparent_share > 0.02:
        return comp, img[:, :, 3] >= 128, "transparent"

    h, w = comp.shape[:2]
    border = np.concatenate([comp[0, :], comp[-1, :], comp[:, 0], comp[:, -1]])
    blab = _to_lab(border)
    # Dominant border color = median of the most common coarse bucket.
    keys = (np.round(blab / 6.0)).astype(np.int32)
    _, inv, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    top = counts.argmax()
    if counts[top] / len(keys) < 0.5:
        return comp, np.ones((h, w), bool), "none"
    bg_lab = np.median(blab[inv.ravel() == top], axis=0)
    lab = _to_lab(comp.reshape(-1, 3)).reshape(h, w, 3)
    near_bg = (np.linalg.norm(lab - bg_lab, axis=2) < tolerance).astype(np.uint8)
    # Only background-colored pixels connected to the image border are removed;
    # enclosed areas of the same color stay as stitchable objects.
    n, labels = cv2.connectedComponents(near_bg, connectivity=4)
    edge_labels = set(np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))) - {0}
    bg = np.isin(labels, list(edge_labels)) & (near_bg > 0)
    return comp, ~bg, "border-color"


def _quantize(comp: np.ndarray, fg: np.ndarray, max_colors: int, merge_de: float):
    h, w = fg.shape
    pix = comp[fg]
    if len(pix) == 0:
        return np.full((h, w), 255, np.uint8), []
    lab = _to_lab(pix)
    rng = np.random.default_rng(7)
    sample = lab[rng.choice(len(lab), size=min(60000, len(lab)), replace=False)]
    k = max(1, min(max_colors + 2, len(np.unique(np.round(sample), axis=0))))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.5)
    _, _, centers = cv2.kmeans(sample, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)

    def assign(c):
        d = ((lab[:, None, :] - c[None, :, :]) ** 2).sum(axis=2)
        return d.argmin(axis=1)

    centers = list(centers)
    while True:
        lbl = assign(np.array(centers))
        counts = np.bincount(lbl, minlength=len(centers))
        # Merge the closest pair if they are visually the same color.
        best = None
        for i in range(len(centers)):
            for j in range(i + 1, len(centers)):
                d = float(np.linalg.norm(centers[i] - centers[j]))
                if d < merge_de and (best is None or d < best[0]):
                    best = (d, i, j)
        small = [i for i, c in enumerate(counts) if c < 0.004 * len(lab)]
        if best is not None:
            _, i, j = best
            wi, wj = max(counts[i], 1), max(counts[j], 1)
            centers[i] = (centers[i] * wi + centers[j] * wj) / (wi + wj)
            centers.pop(j)
        elif small and len(centers) > 1:
            centers.pop(small[0])
        elif len(centers) > max_colors:
            centers.pop(int(counts.argmin()))
        else:
            break
    lbl = assign(np.array(centers))
    # Use the real mean RGB of each cluster as its color.
    colors = []
    for i in range(len(centers)):
        sel = pix[lbl == i]
        colors.append(rgb_to_hex(np.median(sel, axis=0)) if len(sel) else "#000000")
    label_map = np.full((h, w), 255, np.uint8)
    label_map[fg] = lbl.astype(np.uint8)
    return label_map, colors


def _majority_clean(label_map: np.ndarray, n: int, k: int = 5) -> np.ndarray:
    """Majority vote in a k x k window: removes anti-aliasing speckles."""
    ids = list(range(n)) + [255]
    votes = np.stack([cv2.blur((label_map == i).astype(np.float32), (k, k)) for i in ids])
    return np.array(ids, np.uint8)[votes.argmax(axis=0)]


def _component_polygons(mask: np.ndarray, simplify_px: float):
    contours, hier = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is None:
        return None
    hier = hier[0]
    polys = []
    for i, c in enumerate(contours):
        if hier[i][3] != -1 or len(c) < 3:
            continue
        ext = c[:, 0, :].astype(float) + 0.5
        holes = []
        ch = hier[i][2]
        while ch != -1:
            hc = contours[ch]
            if len(hc) >= 3 and cv2.contourArea(hc) > 4:
                holes.append(hc[:, 0, :].astype(float) + 0.5)
            ch = hier[ch][0]
        p = Polygon(ext, holes)
        if not p.is_valid:
            p = make_valid(p)
        polys.append(p)
    geom = polys[0] if len(polys) == 1 else MultiPolygon([g for p in polys for g in getattr(p, "geoms", [p]) if g.geom_type == "Polygon"])
    geom = geom.buffer(0).simplify(simplify_px, preserve_topology=True)
    return geom


def _skeleton_branches(mask: np.ndarray, dt: np.ndarray):
    skel = skeletonize(mask > 0)
    ys, xs = np.nonzero(skel)
    if len(xs) == 0:
        return []
    g = nx.Graph()
    pts = set(zip(xs.tolist(), ys.tolist()))
    for x, y in pts:
        g.add_node((x, y))
        for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
            q = (x + dx, y + dy)
            if q in pts:
                g.add_edge((x, y), q)
    # Remove diagonal shortcuts that create tiny triangles.
    for x, y in list(pts):
        for dx, dy in ((1, 1), (1, -1)):
            q = (x + dx, y + dy)
            if g.has_edge((x, y), q) and ((x + dx, y) in pts or (x, y + dy) in pts):
                g.remove_edge((x, y), q)

    def width_at(p):
        return 2.0 * float(dt[p[1], p[0]])

    # Prune spurs shorter than the local stroke width (skeleton artifacts).
    for _ in range(2):
        for end in [n for n in list(g.nodes) if g.degree(n) == 1]:
            path = [end]
            cur, prev = end, None
            while True:
                nbrs = [n for n in g.neighbors(cur) if n != prev]
                if len(nbrs) != 1 or g.degree(cur) > 2:
                    break
                prev, cur = cur, nbrs[0]
                path.append(cur)
                if g.degree(cur) != 2:
                    break
            if g.degree(path[-1]) >= 3 and len(path) < max(3.0, 1.2 * width_at(path[-1])):
                g.remove_nodes_from(path[:-1])

    branches, seen = [], set()
    nodes = {n for n in g.nodes if g.degree(n) != 2}
    for s in nodes:
        for nb in g.neighbors(s):
            if (s, nb) in seen:
                continue
            path, prev, cur = [s], s, nb
            seen.add((s, nb)); seen.add((nb, s))
            while cur not in nodes:
                path.append(cur)
                nxt = [n for n in g.neighbors(cur) if n != prev]
                if not nxt:
                    break
                prev, cur = cur, nxt[0]
                seen.add((prev, cur)); seen.add((cur, prev))
            path.append(cur)
            branches.append((path, False))
    # Pure loops (e.g. the letter O).
    covered = {p for b, _ in branches for p in b}
    for comp in nx.connected_components(g):
        if comp & covered or len(comp) < 6:
            continue
        start = next(iter(comp))
        path, prev, cur = [start], None, start
        while True:
            nxt = [n for n in g.neighbors(cur) if n != prev and (n not in path or (n == start and len(path) > 3))]
            if not nxt or nxt[0] == start:
                break
            prev, cur = cur, nxt[0]
            path.append(cur)
        branches.append((path, True))

    out = []
    for path, closed in branches:
        if len(path) < 2:
            continue
        line = LineString([(x + 0.5, y + 0.5) for x, y in path])
        simp = line.simplify(0.75)
        coords = list(simp.coords)
        widths = [width_at((min(int(x), dt.shape[1] - 1), min(int(y), dt.shape[0] - 1))) for x, y in coords]
        out.append({"points": [[round(x, 2), round(y, 2)] for x, y in coords],
                    "widths": [round(w, 2) for w in widths], "closed": closed,
                    "length": round(line.length, 2)})
    return out


def _poly_to_json(geom):
    polys = [geom] if geom.geom_type == "Polygon" else [g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]
    out = []
    for p in polys:
        rings = [list(p.exterior.coords)] + [list(r.coords) for r in p.interiors]
        out.append([[[round(x, 2), round(y, 2)] for x, y in r] for r in rings])
    return out


def analyze(img: Image.Image, max_colors: int = 6, bg_tolerance: float = 12.0, detail: str = "standard") -> dict:
    arr = np.array(img.convert("RGBA"))
    h, w = arr.shape[:2]
    comp, fg, bg_mode = _foreground_mask(arr, bg_tolerance)
    label_map, colors = _quantize(comp, fg, max_colors=max_colors, merge_de=11.0)
    label_map = _majority_clean(label_map, len(colors), k=5 if detail != "fine" else 3)

    min_px = max(12, int({"fine": 0.00002, "standard": 0.00005, "simple": 0.00015}.get(detail, 0.00005) * w * h))
    objects = []
    for ci, hexc in enumerate(colors):
        mask = (label_map == ci).astype(np.uint8)
        if not mask.any():
            continue
        n, comps, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for k in range(1, n):
            area = int(stats[k, cv2.CC_STAT_AREA])
            if area < min_px:
                continue
            cm = (comps == k).astype(np.uint8)
            geom = _component_polygons(cm, simplify_px=0.6)
            if geom is None or geom.is_empty or geom.area < min_px * 0.5:
                continue
            dt = cv2.distanceTransform(cm, cv2.DIST_L2, 5)
            branches = _skeleton_branches(cm, dt)
            skel_w = [wv for b in branches for wv in b["widths"]] or [2.0 * float(dt.max())]
            skel_len = sum(b["length"] for b in branches) or 1.0
            minx, miny, maxx, maxy = geom.bounds
            objects.append({
                "color_index": ci,
                "source_hex": hexc,
                "polygons": _poly_to_json(geom),
                "branches": branches,
                "bbox": [round(minx, 2), round(miny, 2), round(maxx, 2), round(maxy, 2)],
                "metrics": {
                    "area_px": round(float(geom.area), 1),
                    "width_median_px": round(float(np.median(skel_w)), 2),
                    "width_p90_px": round(float(np.percentile(skel_w, 90)), 2),
                    "width_max_px": round(float(2 * dt.max()), 2),
                    "skeleton_len_px": round(float(skel_len), 1),
                    # How stroke-like the shape is: 1.0 for a perfect band.
                    "band_ratio": round(float(geom.area / max(1e-6, skel_len * max(np.median(skel_w), 1e-6))), 3),
                },
            })

    # Default sequence: colors with the largest stitched area first, then by position.
    color_area = {}
    for o in objects:
        color_area[o["color_index"]] = color_area.get(o["color_index"], 0) + o["metrics"]["area_px"]
    objects.sort(key=lambda o: (-color_area[o["color_index"]], o["color_index"], o["bbox"][1], o["bbox"][0]))

    palette = []
    for ci, hexc in enumerate(colors):
        if ci not in color_area:
            continue  # anti-aliasing color with no stitchable object
        palette.append({"index": ci, "source_hex": hexc, "thread": match_thread(hexc),
                        "area_px": round(color_area.get(ci, 0), 1)})
    for i, o in enumerate(objects):
        o["id"] = f"obj{i + 1}"
        o["name"] = f"{match_thread(o['source_hex'])['name']} {i + 1}"

    if objects:
        bx = [min(o["bbox"][0] for o in objects), min(o["bbox"][1] for o in objects),
              max(o["bbox"][2] for o in objects), max(o["bbox"][3] for o in objects)]
    else:
        bx = [0, 0, w, h]

    sep = np.zeros((h, w, 4), np.uint8)
    for ci, hexc in enumerate(colors):
        rgb = [int(hexc[i:i + 2], 16) for i in (1, 3, 5)]
        sel = label_map == ci
        sep[sel, :3] = rgb
        sep[sel, 3] = 255
    buf = io.BytesIO()
    Image.fromarray(sep).save(buf, "PNG")

    return {
        "image_size": [w, h],
        "background_mode": bg_mode,
        "art_bbox": [round(v, 2) for v in bx],
        "colors": palette,
        "objects": objects,
        "separation_png": buf.getvalue(),
    }
