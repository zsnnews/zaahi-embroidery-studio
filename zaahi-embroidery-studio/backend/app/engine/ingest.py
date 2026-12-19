"""Artwork ingest: validate an upload and rasterize it to RGBA.

Every format is turned into one RGBA image whose longest side is
ANALYSIS_PX pixels. At a 4 x 4 inch (100 mm) design that is ~0.1 mm per
pixel, finer than a 0.4 mm stitch row, so no detail the machine can sew
is lost.
"""
from __future__ import annotations

import io
import re

from PIL import Image

ANALYSIS_PX = 1000
MAX_SOURCE_PIXELS = 50_000_000
Image.MAX_IMAGE_PIXELS = MAX_SOURCE_PIXELS

ALLOWED = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "svg": "image/svg+xml",
    "pdf": "application/pdf",
}


class ArtworkError(ValueError):
    """Raised when an upload is not acceptable artwork."""


def sniff_kind(data: bytes, filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED:
        raise ArtworkError("Unsupported file type. Upload PNG, JPG, SVG or PDF.")
    head = data[:1024]
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpg"
    elif data.startswith(b"%PDF-"):
        kind = "pdf"
    elif b"<svg" in data[:4096].lower() and (head.lstrip().startswith(b"<") or head.startswith(b"\xef\xbb\xbf")):
        kind = "svg"
    else:
        raise ArtworkError("The file contents do not match a PNG, JPG, SVG or PDF.")
    if {"jpeg": "jpg"}.get(ext, ext) != kind:
        raise ArtworkError(f"The file is named .{ext} but contains {kind.upper()} data.")
    return kind


_SVG_FORBIDDEN = [
    rb"<!ENTITY", rb"<!DOCTYPE[^>]*\[", rb"<script", rb"<foreignObject",
    rb"\bon[a-z]+\s*=", rb"xlink:href\s*=\s*[\"'](?!#|data:image/)",
    rb"\bhref\s*=\s*[\"'](?!#|data:image/)",
]


def _sanitize_svg(data: bytes) -> bytes:
    lowered = data
    for pat in _SVG_FORBIDDEN:
        if re.search(pat, lowered, flags=re.IGNORECASE):
            raise ArtworkError("This SVG contains scripts, entities or external links, which are not allowed.")
    return data


def _fit(img: Image.Image) -> Image.Image:
    img = img.convert("RGBA")
    w, h = img.size
    scale = ANALYSIS_PX / max(w, h)
    if abs(scale - 1) > 0.01:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    return img


def rasterize(data: bytes, kind: str) -> Image.Image:
    if kind in ("png", "jpg"):
        try:
            probe = Image.open(io.BytesIO(data))
            probe.verify()
            img = Image.open(io.BytesIO(data))
            img.load()
        except Image.DecompressionBombError as e:
            raise ArtworkError("Image is too large.") from e
        except Exception as e:
            raise ArtworkError("The image could not be read.") from e
        if img.mode == "P" and "transparency" in img.info:
            img = img.convert("RGBA")
        return _fit(img)

    if kind == "svg":
        import cairosvg
        clean = _sanitize_svg(data)
        try:
            # Render big enough, then fit (keeps aspect ratio).
            png = cairosvg.svg2png(bytestring=clean, output_width=ANALYSIS_PX * 2, unsafe=False)
        except Exception as e:
            raise ArtworkError("The SVG could not be rendered.") from e
        return _fit(Image.open(io.BytesIO(png)))

    if kind == "pdf":
        import pymupdf
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
            if doc.needs_pass:
                raise ArtworkError("Password-protected PDFs are not supported.")
            if doc.page_count < 1:
                raise ArtworkError("The PDF has no pages.")
            page = doc[0]
            rect = page.rect
            zoom = (ANALYSIS_PX * 2) / max(rect.width, rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=True)
            img = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
        except ArtworkError:
            raise
        except Exception as e:
            raise ArtworkError("The PDF could not be rendered.") from e
        return _fit(img)

    raise ArtworkError("Unsupported file type.")
