"""Document generation: styled DOCX, themed PPTX, and clean PDF.

Uses python-docx / python-pptx / pypdf. Fixes WinAnsi/cp1252 mojibake on Uzbek
apostrophes (ʻ, ʼ) and builds visually polished academic documents & slides.
"""
from pathlib import Path
import re

from app.services.ai.base import AIResult


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Split generated text into (heading, body) by markdown headings or blank lines."""
    parts = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    sections: list[tuple[str, str]] = []
    for p in parts:
        lines = p.split("\n", 1)
        head = lines[0].strip()
        if head.startswith("#"):
            clean_head = head.lstrip("#").strip()
            body = lines[1].strip() if len(lines) == 2 else ""
            sections.append((clean_head, body))
        elif len(lines) == 2 and len(head) < 85:
            sections.append((head.strip("* "), lines[1].strip()))
        else:
            sections.append(("", p))
    return sections or [("", text)]


def _add_rich_paragraph(doc, text: str, font_size_pt: int = 12) -> None:
    from docx.shared import Pt
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        is_bullet = line.startswith(("- ", "• ", "* ")) and not line.startswith("**")
        if is_bullet:
            para = doc.add_paragraph(style="List Bullet")
            line = line[2:].strip()
        else:
            para = doc.add_paragraph()
            para.paragraph_format.space_after = Pt(6)
            para.paragraph_format.line_spacing = 1.25
        # Handle **bold** inline segments cleanly
        tokens = re.split(r"(\*\*[^*]+\*\*)", line)
        for tok in tokens:
            if not tok:
                continue
            if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
                run = para.add_run(tok[2:-2])
                run.bold = True
            else:
                run = para.add_run(tok)
            run.font.size = Pt(font_size_pt)
            run.font.name = "Calibri"


def build_docx(title: str, ai: AIResult, dest: Path, meta: dict) -> dict:
    info = {"format": "docx", "fallback": False}
    try:
        from docx import Document as DocxDocument
        from docx.shared import Pt, RGBColor, Inches
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = DocxDocument()
        for sec in doc.sections:
            sec.top_margin = Inches(0.85)
            sec.bottom_margin = Inches(0.85)
            sec.left_margin = Inches(1.0)
            sec.right_margin = Inches(0.85)

        brand = doc.add_paragraph("ZIYO+ AKADEMIK STUDIYA")
        brand.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if brand.runs:
            brand.runs[0].font.size = Pt(9)
            brand.runs[0].font.bold = True
            brand.runs[0].font.color.rgb = RGBColor(0x0D, 0x94, 0x88)

        h = doc.add_heading(title, level=0)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in h.runs:
            run.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
            run.font.bold = True

        p = doc.add_paragraph(
            f"Fan: {meta.get('subject') or 'Umumiy'}  ·  Ish turi: {meta.get('work_type') or 'referat'}  ·  "
            f"Hajm: {meta.get('volume_pages') or '—'} bet"
        )
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in p.runs:
            run.font.size = Pt(10)
            run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

        doc.add_paragraph("─" * 48).alignment = WD_ALIGN_PARAGRAPH.CENTER

        for heading, body in _split_sections(ai.text):
            if heading:
                hd = doc.add_heading(heading, level=1)
                for run in hd.runs:
                    run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)
                    run.font.size = Pt(14)
            if body:
                _add_rich_paragraph(doc, body, font_size_pt=12)

        foot = doc.add_paragraph(f"\nZIYO+ · {ai.provider} ({ai.ai_mode})")
        foot.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for run in foot.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)

        doc.save(str(dest))
        info["word_count"] = len(ai.text.split())
        return info
    except Exception:
        dest.write_text(f"{title}\n\n{ai.text}", encoding="utf-8")
        info["fallback"] = True
        info["word_count"] = len(ai.text.split())
        return info


def _normalize_uzbek_latin(text: str) -> str:
    """Normalize Uzbek Unicode modifiers and dashes so WinAnsi PDFs don't show '?'."""
    replacements = {
        "ʻ": "'", "ʼ": "'", "’": "'", "‘": "'", "`": "'", "´": "'",
        "—": "-", "–": "-", "•": "*", "·": "|", "✅": "[OK]", "❌": "[X]",
        "«": '"', "»": '"', "“": '"', "”": '"',
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text


def _escape_pdf_text(text: str) -> bytes:
    clean = _normalize_uzbek_latin(text)
    raw = clean.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def build_pdf(title: str, ai: AIResult, dest: Path, meta: dict) -> dict:
    info = {"format": "pdf", "fallback": False}
    try:
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        lines = [title, "", f"Fan: {meta.get('subject') or '-'}", ""] + ai.text.split("\n")
        wrapped: list[str] = []
        for line in lines:
            wrapped.extend(_wrap(line, 78))
        per_page = 45
        pages_lines = [wrapped[i:i + per_page] for i in range(0, len(wrapped), per_page)] or [[""]]

        def _font(base: str) -> DictionaryObject:
            font = DictionaryObject()
            font.update({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject(f"/{base}"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            })
            return font

        writer = PdfWriter()
        for page_index, page_lines in enumerate(pages_lines):
            page = writer.add_blank_page(width=595, height=842)
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = _font("Helvetica")
            fonts[NameObject("/F2")] = _font("Helvetica-Bold")
            resources = DictionaryObject()
            resources[NameObject("/Font")] = fonts
            page[NameObject("/Resources")] = resources

            if page_index == 0:
                stream = bytearray(b"BT\n/F2 16 Tf\n20 TL\n60 775 Td\n")
            else:
                stream = bytearray(b"BT\n/F1 11 Tf\n14 TL\n60 775 Td\n")
            for i, line in enumerate(page_lines):
                if i > 0:
                    stream += b"T*\n"
                    if page_index == 0 and i == 1:
                        stream += b"/F1 11 Tf\n14 TL\n"
                stream += b"(" + _escape_pdf_text(line) + b") Tj\n"
            stream += b"ET\n"
            content = DecodedStreamObject()
            content.set_data(bytes(stream))
            page[NameObject("/Contents")] = writer._add_object(content)

        with open(dest, "wb") as fh:
            writer.write(fh)
        info["page_count"] = len(pages_lines)
        info["word_count"] = len(ai.text.split())
        return info
    except Exception:
        dest.write_text(f"{title}\n\n{ai.text}", encoding="utf-8")
        info["fallback"] = True
        info["word_count"] = len(ai.text.split())
        return info


def _wrap(line: str, width: int) -> list[str]:
    if len(line) <= width:
        return [line]
    out = []
    while line:
        out.append(line[:width])
        line = line[width:]
    return out


_SLIDE_PALETTES = {
    "obsidian": {"bg": (0x0C, 0x13, 0x22), "accent": (0x14, 0xB8, 0xA6), "title": (0xF8, 0xFA, 0xFC), "body": (0xCB, 0xD5, 0xE1), "gold": (0xF5, 0x9E, 0x0B)},
    "clinical": {"bg": (0xF8, 0xFA, 0xFC), "accent": (0x0D, 0x94, 0x88), "title": (0x0F, 0x17, 0x2A), "body": (0x33, 0x41, 0x55), "gold": (0xE1, 0x1D, 0x48)},
    "legal": {"bg": (0x11, 0x16, 0x25), "accent": (0xD9, 0x77, 0x06), "title": (0xFB, 0xF8, 0xF1), "body": (0xD6, 0xD3, 0xD1), "gold": (0xF5, 0x9E, 0x0B)},
    "default": {"bg": (0x0F, 0x17, 0x2A), "accent": (0x14, 0xB8, 0xA6), "title": (0xF8, 0xFA, 0xFC), "body": (0xE2, 0xE8, 0xF0), "gold": (0xF5, 0x9E, 0x0B)},
}


def build_pptx(title: str, slides: list[dict], ai: AIResult, dest: Path, template: str = "default") -> dict:
    info = {"format": "pptx", "fallback": False, "slides_count": len(slides)}
    try:
        from pptx import Presentation as PptxPresentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches, Pt

        pal = _SLIDE_PALETTES.get(template, _SLIDE_PALETTES["default"])
        prs = PptxPresentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        def _style_bg(slide):
            bg = slide.background
            fill = bg.fill
            fill.solid()
            fill.fore_color.rgb = RGBColor(*pal["bg"])

        # Title slide
        s0 = prs.slides.add_slide(blank)
        _style_bg(s0)
        bar = s0.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.4), Inches(1.4), Inches(0.08))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(*pal["accent"])
        bar.line.fill.background()

        tb = s0.shapes.add_textbox(Inches(0.8), Inches(1.8), Inches(11.5), Inches(2.8))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(40)
        p.font.bold = True
        p.font.color.rgb = RGBColor(*pal["title"])

        sub = s0.shapes.add_textbox(Inches(0.8), Inches(5.1), Inches(11.0), Inches(1.0))
        stf = sub.text_frame
        sp = stf.paragraphs[0]
        sp.text = f"ZIYO+ Akademik Taqdimot  ·  {ai.provider} ({ai.ai_mode})"
        sp.font.size = Pt(16)
        sp.font.color.rgb = RGBColor(*pal["gold"])

        # Content slides
        for idx, s in enumerate(slides, start=1):
            sl = prs.slides.add_slide(blank)
            _style_bg(sl)
            side = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.18), Inches(7.5))
            side.fill.solid()
            side.fill.fore_color.rgb = RGBColor(*pal["accent"])
            side.line.fill.background()

            num_box = sl.shapes.add_textbox(Inches(11.8), Inches(0.4), Inches(1.0), Inches(0.5))
            np = num_box.text_frame.paragraphs[0]
            np.text = f"{idx:02d}"
            np.font.size = Pt(18)
            np.font.bold = True
            np.font.color.rgb = RGBColor(*pal["gold"])

            t_box = sl.shapes.add_textbox(Inches(0.8), Inches(0.55), Inches(10.8), Inches(1.1))
            ttf = t_box.text_frame
            ttf.word_wrap = True
            tp = ttf.paragraphs[0]
            tp.text = str(s.get("title") or f"Slayd {idx}")
            tp.font.size = Pt(28)
            tp.font.bold = True
            tp.font.color.rgb = RGBColor(*pal["title"])

            rule = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.65), Inches(11.5), Inches(0.03))
            rule.fill.solid()
            rule.fill.fore_color.rgb = RGBColor(*pal["accent"])
            rule.line.fill.background()

            b_box = sl.shapes.add_textbox(Inches(0.9), Inches(2.0), Inches(11.4), Inches(4.9))
            btf = b_box.text_frame
            btf.word_wrap = True
            for b_idx, bullet in enumerate(s.get("bullets", [])):
                bp = btf.paragraphs[0] if b_idx == 0 else btf.add_paragraph()
                bp.text = f"▸  {bullet}"
                bp.font.size = Pt(20)
                bp.font.color.rgb = RGBColor(*pal["body"])
                bp.space_after = Pt(14)

        prs.save(str(dest))
        return info
    except Exception:
        lines = [title, ""]
        for s in slides:
            lines.append(f"## {s.get('title','')}")
            lines += [f"- {b}" for b in s.get("bullets", [])]
            lines.append("")
        dest.write_text("\n".join(lines), encoding="utf-8")
        info["fallback"] = True
        return info


def slides_from_text(text: str, slides_count: int) -> list[dict]:
    """Turn generated text into slide dicts (title + bullets)."""
    sections = _split_sections(text)
    slides: list[dict] = []
    for i in range(slides_count):
        if i < len(sections):
            heading, body = sections[i]
            bullets = [b.strip(" -•▸*") for b in body.split("\n") if b.strip()][:5]
            if not bullets and body:
                bullets = [body[:180]]
            slides.append({"title": heading or f"Slayd {i+1}", "bullets": bullets or ["—"]})
        else:
            slides.append({"title": f"Slayd {i+1}", "bullets": ["—"]})
    return slides
