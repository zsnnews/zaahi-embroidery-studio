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


def read(data: bytes) -> dict:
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
        if flags & 0x20:
            trims += 1
        elif flags & 0x10:
            jumps += 1
        else:
            stitches += 1
            if first_stitch is None:
                first_stitch = (x, y)
            # The sewn area is defined by needle penetrations.
            minx = x if minx is None else min(minx, x)
            maxx = x if maxx is None else max(maxx, x)
            miny = y if miny is None else min(miny, y)
            maxy = y if maxy is None else max(maxy, y)

    if minx is None:
        minx = maxx = miny = maxy = 0
    return {
        "ended": ended,
        "header_w_mm": header_w / 10, "header_h_mm": header_h / 10,
        "min_x_mm": minx / 10, "max_x_mm": maxx / 10, "min_y_mm": miny / 10, "max_y_mm": maxy / 10,
        "width_mm": round((maxx - minx) / 10, 2), "height_mm": round((maxy - miny) / 10, 2),
        "center_mm": [round((minx + maxx) / 20, 2), round((miny + maxy) / 20, 2)],
        "stitches": stitches, "jumps": jumps, "trims": trims,
        "color_changes": changes, "colors_in_header": colors_in_header,
    }
