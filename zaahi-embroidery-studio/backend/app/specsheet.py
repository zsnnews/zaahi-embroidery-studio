
"""Production specification sheet (PDF) for a validated design."""
from __future__ import annotations

import io
import time

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def build(project: dict, result: dict, render_png: bytes) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.55 * inch, bottomMargin=0.55 * inch,
                            title="Production specification", author="Zaahi Embroidery Studio")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, leading=22, alignment=0, spaceAfter=2)
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#555555"))
    h2 = ParagraphStyle("h2", parent=ss["Heading3"], fontSize=11.5, spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("b", parent=ss["Normal"], fontSize=9.5, leading=12)
    st, val = result["stats"], result["validation"]
    story = [Paragraph("Production specification", h1),
             Paragraph(f"Zaahi Embroidery Studio &middot; {project.get('filename', 'design')} &middot; "
                       f"generated {time.strftime('%B %d, %Y %H:%M UTC', time.gmtime())}", small), Spacer(1, 10)]

    from PIL import Image as PILImage
    im = PILImage.open(io.BytesIO(render_png))
    max_w, max_h = 3.3 * inch, 3.3 * inch
    r = min(max_w / im.width, max_h / im.height)
    pic = Image(io.BytesIO(render_png), width=im.width * r, height=im.height * r)

    facts = [
        ["Machine", "Brother SE600 (4 x 4 in field)"],
        ["File format", "PES (Brother), version 6"],
        ["Design size", f"{st['width_mm']} x {st['height_mm']} mm ({st['width_in']} x {st['height_in']} in)"],
        ["Stitch count", f"{st.get('machine_stitch_count', st['stitch_count']):,} (SE600 count; {st['stitch_count']:,} needle stitches)"],
        ["Thread colors", f"{len(st['threads'])} ({st['color_changes']} color changes)"],
        ["Jumps", f"{st['jump_count']} (SE600 has no auto trimmer; trim long jumps by hand)"],
        ["Estimated run time", f"{st['time_estimate_min']} min"],
        ["Stitch engine", "Ink/Stitch" if result["engine"] == "inkstitch" else "Zaahi native engine"],
        ["PES validation", "Passed" if val["valid"] else "FAILED"],
    ]
    ft = Table([[Paragraph(f"<b>{a}</b>", body), Paragraph(b, body)] for a, b in facts], colWidths=[1.25 * inch, 2.45 * inch])
    ft.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4)]))
    top = Table([[pic, ft]], colWidths=[3.5 * inch, 3.8 * inch])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [top, Paragraph(f"Time basis: {st['time_basis']}.", small)]

    story.append(Paragraph("Color sequence", h2))
    rows = [["Step", "", "Brother thread", "#", "Stitches", "Note"]]
    for t in st["threads"]:
        rows.append([str(t["step"]), "", t["name"], t["catalog"], f"{t['stitches']:,}",
                     ("Stop: " + t["label"]) if t["label"] else ""])
    ct = Table(rows, colWidths=[0.45 * inch, 0.35 * inch, 2.6 * inch, 0.6 * inch, 0.9 * inch, 2.3 * inch])
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
             ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, t in enumerate(st["threads"], start=1):
        style.append(("BACKGROUND", (1, i), (1, i), colors.HexColor(t["hex"])))
    ct.setStyle(TableStyle(style))
    story.append(ct)

    story.append(Paragraph("Objects", h2))
    orow = [["Object", "Stitch type", "Thread", "Key settings"]]
    for o in result["objects"]:
        s = o["settings"]
        key = ", ".join(f"{k.replace('_mm', '').replace('_', ' ')} {v:g}{' mm' if k.endswith('_mm') else ''}"
                        for k, v in s.items() if isinstance(v, (int, float)))
        orow.append([o["name"], o["kind"] + (" (auto)" if o["auto"] else ""), o["thread"]["name"], Paragraph(key, small)])
    ot = Table(orow, colWidths=[1.6 * inch, 1.2 * inch, 1.5 * inch, 2.9 * inch], repeatRows=1)
    ot.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9), ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#dddddd")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(ot)

    story.append(Paragraph("Validation checks", h2))
    for c in val["checks"]:
        mark = "PASS" if c["ok"] else ("WARN" if c["level"] == "warning" else "FAIL")
        story.append(Paragraph(f"<b>{mark}</b> &nbsp; {c['label']}{' &middot; ' + c['detail'] if c['detail'] else ''}", body))
    story.append(Spacer(1, 8))
    story.append(Paragraph("The picture above is drawn from the actual stitch coordinates in the PES file. "
                           "Always test-sew on scrap fabric of the same type with the same stabilizer before production.", small))
    doc.build(story)
    return buf.getvalue()
