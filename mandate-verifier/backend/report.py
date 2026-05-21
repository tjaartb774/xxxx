import os, tempfile
from datetime import datetime
from pathlib import Path
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, Image
from reportlab.lib.enums import TA_LEFT, TA_CENTER

UPLOAD_DIR = Path(tempfile.gettempdir()) / "mandate_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

DARK = colors.HexColor("#111827")
MID = colors.HexColor("#6B7280")
LIGHT = colors.HexColor("#F9FAFB")
BORDER = colors.HexColor("#E5E7EB")
GREEN = colors.HexColor("#16A34A"); GREEN_BG = colors.HexColor("#F0FDF4")
RED = colors.HexColor("#DC2626");   RED_BG = colors.HexColor("#FEF2F2")
AMBER = colors.HexColor("#D97706"); AMBER_BG = colors.HexColor("#FFFBEB")


def vc(verdict):
    if verdict == "COMPLIANT": return GREEN, GREEN_BG
    if verdict == "NON-COMPLIANT": return RED, RED_BG
    return AMBER, AMBER_BG


def generate_pdf_report(data: dict, company: dict | None = None) -> str:
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"mandate_report_{timestamp}.pdf"
    out = str(UPLOAD_DIR / filename)
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    story = []

    brand_name = (company or {}).get("name", "Mandate Verifier")
    primary = (company or {}).get("primary_colour", "#111827")
    logo_bytes = (company or {}).get("logo_data")  # bytes or None

    # ── Header (logo + brand) ──
    title_para = Paragraph(
        f"<font color='{primary}'><b>{brand_name}</b></font><br/><font color='#6B7280' size='10'>Mandate Verification Report</font>",
        ParagraphStyle("h", fontSize=16, leading=20, alignment=TA_LEFT)
    )

    if logo_bytes:
        try:
            logo_buf = BytesIO(logo_bytes)
            logo_img = Image(logo_buf, width=2.4*cm, height=2.4*cm, kind="proportional")
            header_tbl = Table([[logo_img, title_para]], colWidths=[3*cm, None])
            header_tbl.setStyle(TableStyle([
                ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
                ("LEFTPADDING", (0,0), (-1,-1), 0),
                ("RIGHTPADDING", (0,0), (-1,-1), 0),
                ("TOPPADDING", (0,0), (-1,-1), 0),
                ("BOTTOMPADDING", (0,0), (-1,-1), 0),
            ]))
            story.append(header_tbl)
        except Exception:
            # Fall back to title-only header if image is corrupt or unsupported format
            story.append(title_para)
    else:
        story.append(title_para)

    story.append(Spacer(1, 0.3*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER))
    story.append(Spacer(1, 0.4*cm))

    source = data.get("source", "?").upper()
    fname = data.get("filename", "—")
    processed = data.get("processed_at", "")[:19].replace("T", " ")
    req_name = data.get("requirement_used") or "Default ruleset"

    meta = [["Source", source, "File", fname, "Processed", processed]]
    mt = Table(meta, colWidths=[1.8*cm, 2.3*cm, 1.2*cm, 5*cm, 2.3*cm, 4*cm])
    mt.setStyle(TableStyle([("FONTSIZE", (0,0), (-1,-1), 8), ("TEXTCOLOR", (0,0), (-1,-1), MID),
                            ("FONTNAME", (1,0), (1,0), "Helvetica-Bold"), ("TEXTCOLOR", (1,0), (1,0), DARK)]))
    story.append(mt)

    meta2 = [["Ruleset", req_name, "Verified by", data.get("verified_by", "—"), "Hash", data.get("file_hash", "—")]]
    mt2 = Table(meta2, colWidths=[1.8*cm, 4.5*cm, 2.5*cm, 4*cm, 1.5*cm, 2.5*cm])
    mt2.setStyle(TableStyle([("FONTSIZE", (0,0), (-1,-1), 8), ("TEXTCOLOR", (0,0), (-1,-1), MID),
                             ("FONTNAME", (1,0), (1,0), "Helvetica-Bold"), ("TEXTCOLOR", (1,0), (1,0), DARK),
                             ("FONTNAME", (3,0), (3,0), "Helvetica-Bold"), ("TEXTCOLOR", (3,0), (3,0), DARK),
                             ("FONTNAME", (5,0), (5,0), "Helvetica"), ("TEXTCOLOR", (5,0), (5,0), MID)]))
    story.append(mt2)
    story.append(Spacer(1, 0.6*cm))

    # ── Verdict banner ──
    verdict = data.get("overall_verdict", "?")
    score = data.get("compliance_score", 0)
    v_color, v_bg = vc(verdict)
    fields_present = data.get("fields_present", 0); fields_total = data.get("fields_total", 0)

    verdict_data = [[
        Paragraph(f"<b>{verdict}</b>", ParagraphStyle("v", fontSize=16, textColor=v_color)),
        Paragraph(f"Score: <b>{score}/100</b>", ParagraphStyle("s", fontSize=10, textColor=DARK)),
        Paragraph(f"Fields: <b>{fields_present}/{fields_total}</b>", ParagraphStyle("f", fontSize=10, textColor=DARK)),
    ]]
    vt = Table(verdict_data, colWidths=[6*cm, 5.5*cm, 5*cm])
    vt.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,-1), v_bg), ("TOPPADDING", (0,0), (-1,-1), 10),
                            ("BOTTOMPADDING", (0,0), (-1,-1), 10), ("LEFTPADDING", (0,0), (-1,-1), 14),
                            ("BOX", (0,0), (-1,-1), 0.5, v_color)]))
    story.append(vt)
    story.append(Spacer(1, 0.6*cm))

    summary = data.get("summary", "")
    if summary:
        story.append(Paragraph(summary, ParagraphStyle("sm", fontSize=9, leading=14, textColor=DARK, spaceAfter=12)))

    # ── Fields table ──
    fields_spec = data.get("fields_spec", [])
    fields = data.get("fields", {})
    if fields_spec:
        story.append(Paragraph("<b>Mandate fields</b>", ParagraphStyle("sh", fontSize=11, textColor=DARK, spaceAfter=6)))
        rows = [["Field", "Status", "Extracted value", "Confidence"]]
        for spec in fields_spec:
            f = fields.get(spec["key"], {})
            rows.append([spec["label"], "✓  Present" if f.get("present") else "✗  Missing",
                         f.get("value") or "—", f.get("confidence", "—")])
        ft = Table(rows, colWidths=[4.5*cm, 3*cm, 7*cm, 2.5*cm])
        fst = TableStyle([("BACKGROUND", (0,0), (-1,0), DARK), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                          ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 8.5),
                          ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, LIGHT]),
                          ("GRID", (0,0), (-1,-1), 0.3, BORDER), ("TOPPADDING", (0,0), (-1,-1), 6),
                          ("BOTTOMPADDING", (0,0), (-1,-1), 6), ("LEFTPADDING", (0,0), (-1,-1), 8)])
        for i, spec in enumerate(fields_spec, 1):
            f = fields.get(spec["key"], {})
            color = GREEN if f.get("present") else RED
            fst.add("TEXTCOLOR", (1,i), (1,i), color)
            fst.add("FONTNAME", (1,i), (1,i), "Helvetica-Bold")
        ft.setStyle(fst)
        story.append(ft)
        story.append(Spacer(1, 0.5*cm))

    # ── Checklist ──
    is_voice = data.get("source") == "voice"
    spec_key = "voice_checklist_spec" if is_voice else "written_checklist_spec"
    data_key = "voice_checklist" if is_voice else "written_checklist"
    spec = data.get(spec_key, []); items = data.get(data_key, {})
    if spec:
        story.append(Paragraph(f"<b>{'Voice' if is_voice else 'Written'} mandate checklist</b>",
                               ParagraphStyle("sh2", fontSize=11, textColor=DARK, spaceAfter=6)))
        rows = [["Item", "Status", "Note"]]
        for s in spec:
            it = items.get(s["key"], {})
            rows.append([s["label"], "✓  Present" if it.get("present") else "✗  Missing", it.get("note", "—")])
        wt = Table(rows, colWidths=[6*cm, 3*cm, 8*cm])
        wst = TableStyle([("BACKGROUND", (0,0), (-1,0), DARK), ("TEXTCOLOR", (0,0), (-1,0), colors.white),
                          ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTSIZE", (0,0), (-1,-1), 8.5),
                          ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, LIGHT]),
                          ("GRID", (0,0), (-1,-1), 0.3, BORDER), ("TOPPADDING", (0,0), (-1,-1), 6),
                          ("BOTTOMPADDING", (0,0), (-1,-1), 6), ("LEFTPADDING", (0,0), (-1,-1), 8)])
        for i, s in enumerate(spec, 1):
            it = items.get(s["key"], {})
            color = GREEN if it.get("present") else RED
            wst.add("TEXTCOLOR", (1,i), (1,i), color)
            wst.add("FONTNAME", (1,i), (1,i), "Helvetica-Bold")
        wt.setStyle(wst)
        story.append(wt)
        story.append(Spacer(1, 0.5*cm))

    # ── Flags ──
    flags = data.get("flags", [])
    if flags:
        story.append(Paragraph("<b>Flags</b>", ParagraphStyle("sh3", fontSize=11, textColor=DARK, spaceAfter=6)))
        for f in flags:
            story.append(Paragraph(f"• {f}", ParagraphStyle("flag", fontSize=9, leading=14, textColor=RED, leftIndent=10)))
        story.append(Spacer(1, 0.4*cm))

    story.append(Spacer(1, 0.5*cm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=BORDER))
    story.append(Spacer(1, 0.2*cm))
    story.append(Paragraph(
        f"Generated by {brand_name} Mandate Verifier &nbsp;|&nbsp; {datetime.utcnow().strftime('%d %B %Y %H:%M')} UTC &nbsp;|&nbsp; This report should be reviewed by a compliance officer.",
        ParagraphStyle("ft", fontSize=7, textColor=MID, alignment=TA_CENTER)
    ))

    doc.build(story)
    return out
