"""Independent, machine-view reader for PES files.

This does NOT use pyembroidery. It reads the PEC block the way a Brother
machine does (header size fields + the stitch byte stream) so the studio can
check the exact bytes a customer downloads against what was requested.

PEC layout used here (offsets from the PEC block start, given at PES bytes 8-11):
  0    "LA:" label ... 48: number of colors - 1 ... 512: stitch block header
  512  00 00 | 3-byte block length | 31 FF F0 | width u16 | height u16 | 0x1E0 | 0x1B0
  528  stitch stream (units 0.1 mm), ends with 0xFF; FE B0 xx = color change
Each move is an X value then a Y value. A value is either one byte (7-bit
signed, -64..63) or two bytes: 1fff nnnn nnnnnnnn with a 12-bit signed
value; flag bit 0x10 = jump, 0x20 = trim-jump. Brother-style files (and
pyembroidery) write the first move as a jump and later moves as trim-jumps;
machines without a cutter simply move. Both count as moves, not stitches.
"""
from __future__ import annotations

import struct


class PecError(ValueError):
    pass


def read(data: bytes, with_points: bool = False) -> dict:
    if data[:4] != b"#PES" or len(data) < 12:
        raise PecError("Not a PES file.")
    pec = struct.unpack("<I", data[8:12])[0]
    if not (0 < pec < len(data) - 532) or data[pec:pec + 3] != b"LA:":
        raise PecError("PEC block missing or misplaced.")
    colors_in_header = data[pec + 48] + 1
    g = pec + 512
    if data[g + 5:g + 8] != b"\x31\xff\xf0":
        raise PecError("PEC stitch block header is malformed.")
    header_w, header_h = struct.unpack("<HH", data[g + 8:g + 12])
    i = g + 16
    x = y = 0
    minx = miny = maxx = maxy = None
    stitches = jumps = trims = changes = 0
    first_stitch = None
    ended = False
    runs, cur = [], []

    def value():
        nonlocal i
        b = data[i]
        if b & 0x80:
            flags = b & 0x70
            n = ((b & 0x0F) << 8) | data[i + 1]
            if n > 0x7FF:
                n -= 0x1000
            i += 2
            return n, flags
        i += 1
        return (b - 0x80 if b > 0x3F else b), 0

    while i < len(data):
        b = data[i]
        if b == 0xFF:
            ended = True
            break
        if b == 0xFE:
            if i + 2 >= len(data) or data[i + 1] != 0xB0:
                raise PecError(f"Bad color-change code at byte {i}.")
            changes += 1
            i += 3
            continue
        if i + 1 >= len(data):
            break
        dx, fx = value()
        dy, fy = value()
        flags = fx | fy
        x += dx
        y += dy
        if flags & 0x30:
            if cur:
                runs.append(cur); cur = []
        if flags & 0x20:
            trims += 1
        elif flags & 0x10:
            jumps += 1
        else:
            stitches += 1
            if with_points:
                cur.append((x / 10, y / 10))
            if first_stitch is None:
                first_stitch = (x, y)
            # The sewn area is defined by needle penetrations.
            minx = x if minx is None else min(minx, x)
            maxx = x if maxx is None else max(maxx, x)
            miny = y if miny is None else min(miny, y)
            maxy = y if maxy is None else max(maxy, y)

    if minx is None:
        minx = maxx = miny = maxy = 0
    if cur:
        runs.append(cur)
    extra = {"runs": runs} if with_points else {}
    return {**extra,
        "ended": ended,
        "header_w_mm": header_w / 10, "header_h_mm": header_h / 10,
        "min_x_mm": minx / 10, "max_x_mm": maxx / 10, "min_y_mm": miny / 10, "max_y_mm": maxy / 10,
        "width_mm": round((maxx - minx) / 10, 2), "height_mm": round((maxy - miny) / 10, 2),
        "center_mm": [round((minx + maxx) / 20, 2), round((miny + maxy) / 20, 2)],
        "stitches": stitches, "jumps": jumps, "trims": trims,
        "color_changes": changes, "colors_in_header": colors_in_header,
    }


# ---------------------------------------------------------------------------
# PES section (CEmbOne / CSewSeg): the second copy of the stitches, used by the
# SE600's edit screen for size and placement. Brother-compatible files store
# it centered on the hoop: segment coordinates around 0, extents around the
# page center (1000, 1000 in 0.1 mm), translation (1000, 1000), and an
# offset/size record of (-w/2, +h/2, w, h).
# ---------------------------------------------------------------------------
PAGE_CENTER = 1000


def _seg_layout(data: bytes):
    """Locate the PES block fields in a PES v6 file written by pyembroidery."""
    i = data.find(b"CEmbOne")
    j = data.find(b"CSewSeg")
    if i < 0 or j < 0:
        return None
    k = i + 7
    return {"extents": k, "transform": k + 16, "record": k + 40, "segments": j + 7}


def iter_segments(data: bytes, layout: dict):
    """Yield (offset_of_points, flag, color, count) for each CSewSeg section."""
    j = layout["segments"]
    while True:
        flag, color, n = struct.unpack("<hhh", data[j:j + 6])
        yield j + 6, flag, color, n
        j += 6 + 4 * n
        if struct.unpack("<H", data[j:j + 2])[0] == 0x8003:
            j += 2
            continue
        break


def read_pes_section(data: bytes) -> dict | None:
    lay = _seg_layout(data)
    if not lay:
        return None
    ext = struct.unpack("<8h", data[lay["extents"]:lay["extents"] + 16])
    tr = struct.unpack("<6f", data[lay["transform"]:lay["transform"] + 24])
    rec = struct.unpack("<5h", data[lay["record"]:lay["record"] + 10])
    xs, ys = [], []
    for off, flag, color, n in iter_segments(data, lay):
        if flag == 0:
            for t in range(n):
                x, y = struct.unpack("<hh", data[off + 4 * t:off + 4 * t + 4])
                xs.append(x); ys.append(y)
    if not xs:
        xs = ys = [0]
    return {"extents": ext, "translate": (tr[4], tr[5]), "offset": (rec[1], rec[2]), "size": (rec[3], rec[4]),
            "min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys),
            "width_mm": (max(xs) - min(xs)) / 10, "height_mm": (max(ys) - min(ys)) / 10,
            "center_mm": [round((min(xs) + max(xs)) / 20, 2), round((min(ys) + max(ys)) / 20, 2)]}


def center_pes_section(data: bytes) -> bytes:
    """Rewrite pyembroidery's PES block so it is centered like Brother's files.

    pyembroidery writes segment coordinates from 0..w (x) and -h..0 (y) with
    zero extents; the SE600 treats them as centered and keeps only one
    quarter, which shows as half the width and half the height. Same byte
    layout is kept; only values change. The PEC block is not touched.
    """
    lay = _seg_layout(data)
    if not lay:
        return data
    buf = bytearray(data)
    xs, ys = [], []
    for off, flag, color, n in iter_segments(data, lay):
        for t in range(n):
            x, y = struct.unpack("<hh", data[off + 4 * t:off + 4 * t + 4])
            xs.append(x); ys.append(y)
    if not xs:
        return data
    # pyembroidery's frame: x in [0, w], y in [-h, 0]  ->  centered on 0.
    w = max(xs) - min(xs)
    h = max(ys) - min(ys)
    dx = -(min(xs) + max(xs)) / 2.0
    dy = -(min(ys) + max(ys)) / 2.0
    for off, flag, color, n in iter_segments(data, lay):
        for t in range(n):
            x, y = struct.unpack("<hh", data[off + 4 * t:off + 4 * t + 4])
            struct.pack_into("<hh", buf, off + 4 * t, int(round(x + dx)), int(round(y + dy)))
    left, top = int(round(-w / 2)), int(round(-h / 2))
    right, bottom = left + w, top + h
    c = PAGE_CENTER
    struct.pack_into("<8h", buf, lay["extents"], c + left, c + top, c + right, c + bottom,
                     c + left, c + top, c + right, c + bottom)
    struct.pack_into("<6f", buf, lay["transform"], 1.0, 0.0, 0.0, 1.0, float(c), float(c))
    struct.pack_into("<5h", buf, lay["record"], 1, left, bottom, w, h)
    return bytes(buf)
