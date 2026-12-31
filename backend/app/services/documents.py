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


def _hex_rgb(value: str, RGBColor):
    value = (value or "#000000").lstrip("#")
    if len(value) != 6:
        value = "000000"
    return RGBColor(int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def build_pptx(title: str, slides: list[dict], ai: AIResult, dest: Path, template: str = "default",
               image_dir: Path | None = None, cover_image: Path | None = None) -> dict:
    """Build a clean 16:9 presentation using one of the ready-made themes.

    Optional images: ``cover_image`` for the title slide and ``image_dir`` +
    each slide's 'image' entry for content slides (layout: right | left).
    """
    info = {"format": "pptx", "fallback": False, "slides_count": len(slides)}
    try:
        from pptx import Presentation as PptxPresentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
        from pptx.util import Inches, Pt
        from app.services.presentation_templates import get_template

        tpl = get_template(template)
        C = lambda key: _hex_rgb(tpl.get(key, "#000000"), RGBColor)  # noqa: E731
        info["template"] = tpl["id"]

        prs = PptxPresentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        def _resolve_img(name: str | None) -> Path | None:
            if not name or image_dir is None:
                return None
            safe = Path(str(name)).name
            p = Path(image_dir) / safe
            return p if p.exists() and p.is_file() else None

        def _add_pic(slide, path: Path, left: float, top: float, width: float, height: float):
            """Fit a picture inside a box without stretching it (center crop box)."""
            try:
                from PIL import Image as _PILImage
                with _PILImage.open(path) as im:
                    iw, ih = im.size
                scale = min(width / max(iw, 1), height / max(ih, 1))
                nw, nh = iw * scale, ih * scale
                pl, pt = left + (width - nw) / 2, top + (height - nh) / 2
            except Exception:
                pl, pt, nw, nh = left, top, width, height
            pic = slide.shapes.add_picture(str(path), Inches(pl), Inches(pt), Inches(nw), Inches(nh))
            try:
                pic.line.color.rgb = C("accent")
                pic.line.width = Pt(1.25)
            except Exception:
                pass
            return pic

        def _bg(slide):
            slide.background.fill.solid()
            slide.background.fill.fore_color.rgb = C("bg")

        def _shape(slide, kind, left, top, width, height, color):
            shp = slide.shapes.add_shape(kind, Inches(left), Inches(top), Inches(width), Inches(height))
            shp.fill.solid()
            shp.fill.fore_color.rgb = C(color)
            shp.line.fill.background()
            shp.shadow.inherit = False
            return shp

        def _text(slide, left, top, width, height, text, size, color, bold=False, align=None, spacing=None):
            box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
            tf = box.text_frame
            tf.word_wrap = True
            tf.margin_left = 0
            tf.margin_right = 0
            tf.margin_top = 0
            tf.margin_bottom = 0
            p = tf.paragraphs[0]
            p.text = text
            p.font.size = Pt(size)
            p.font.bold = bold
            p.font.color.rgb = C(color)
            if align is not None:
                p.alignment = align
            if spacing is not None:
                p.line_spacing = spacing
            return box

        # ---------- Cover slide ----------
        cover_path = Path(cover_image) if (cover_image and Path(cover_image).exists()) else None
        s0 = prs.slides.add_slide(blank)
        _bg(s0)
        if cover_path is not None:
            _shape(s0, MSO_SHAPE.ROUNDED_RECTANGLE, 7.72, 1.12, 4.95, 5.26, "surface")
            _add_pic(s0, cover_path, 7.85, 1.25, 4.7, 5.0)
            title_w = 6.4
        else:
            _shape(s0, MSO_SHAPE.OVAL, 9.6, -1.6, 5.6, 5.6, "surface")
            _shape(s0, MSO_SHAPE.OVAL, 10.9, 4.6, 3.6, 3.6, "accent")
            title_w = 8.4
        _shape(s0, MSO_SHAPE.ROUNDED_RECTANGLE, 0.8, 0.85, 2.5, 0.42, "accent")
        _text(s0, 0.95, 0.93, 2.3, 0.35, "ZIYO+ TAQDIMOT", 10, "bg", bold=True)
        _shape(s0, MSO_SHAPE.RECTANGLE, 0.8, 2.0, 0.12, 2.2, "accent")
        _text(s0, 1.15, 1.95, title_w, 2.4, title, 42 if cover_path is None else 36, "title", bold=True, spacing=0.95)
        _text(s0, 0.85, 5.35, 6.4 if cover_path is not None else 9.0, 0.5, "Tayyorladi: ZIYO+ platformasi  ·  Bilim. Imkoniyat. Kelajak.", 14, "muted")
        _text(s0, 0.85, 6.55, 6.4 if cover_path is not None else 9.0, 0.4, f"{ai.provider} ({ai.ai_mode})", 11, "muted")

        # ---------- Content slides ----------
        total = len(slides)
        for idx, s in enumerate(slides, start=1):
            sl = prs.slides.add_slide(blank)
            _bg(sl)
            _shape(sl, MSO_SHAPE.RECTANGLE, 0, 0, 13.333, 0.14, "accent")
            _shape(sl, MSO_SHAPE.OVAL, 0.75, 0.62, 0.72, 0.72, "accent")
            _text(sl, 0.75, 0.72, 0.72, 0.5, f"{idx:02d}", 16, "bg", bold=True, align=PP_ALIGN.CENTER)
            _text(sl, 1.7, 0.62, 10.0, 1.0, str(s.get("title") or f"Slayd {idx}"), 30, "title", bold=True)
            _shape(sl, MSO_SHAPE.RECTANGLE, 1.72, 1.55, 1.4, 0.07, "accent2")
            _shape(sl, MSO_SHAPE.ROUNDED_RECTANGLE, 0.75, 1.95, 11.85, 4.65, "surface")
            _shape(sl, MSO_SHAPE.RECTANGLE, 0.75, 1.95, 0.1, 4.65, "accent")

            bullets = [str(b).strip() for b in (s.get("bullets") or []) if str(b).strip()]
            if not bullets:
                bullets = ["—"]
            bullets = bullets[:6]
            img_path = _resolve_img(s.get("image"))
            layout = str(s.get("layout") or "right").lower()
            if img_path is not None:
                if layout == "left":
                    _add_pic(sl, img_path, 0.95, 2.12, 5.0, 4.3)
                    t_left, t_width = 6.3, 5.95
                else:
                    _add_pic(sl, img_path, 7.25, 2.12, 5.1, 4.3)
                    t_left, t_width = 1.15, 5.85
                b_size = 18 if len(bullets) <= 3 else (16 if len(bullets) <= 4 else 14)
            else:
                t_left, t_width = 1.15, 11.1
                b_size = 22 if len(bullets) <= 3 else (19 if len(bullets) <= 4 else 16)
            b_box = sl.shapes.add_textbox(Inches(t_left), Inches(2.25), Inches(t_width), Inches(4.05))
            btf = b_box.text_frame
            btf.word_wrap = True
            btf.margin_left = 0
            btf.margin_right = 0
            btf.vertical_anchor = MSO_ANCHOR.MIDDLE
            for b_idx, bullet in enumerate(bullets):
                bp = btf.paragraphs[0] if b_idx == 0 else btf.add_paragraph()
                bp.text = f"▸  {bullet}"
                bp.font.size = Pt(b_size)
                bp.font.color.rgb = C("body")
                bp.space_after = Pt(12 if len(bullets) <= 4 else 8)

            _text(sl, 0.78, 6.95, 8.8, 0.35, title[:70], 10, "muted")
            _text(sl, 11.7, 6.95, 0.95, 0.35, f"{idx} / {total}", 10, "muted", align=PP_ALIGN.RIGHT)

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
