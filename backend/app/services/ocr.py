"""OCR adapter: PDF text extraction (pypdf) + Tesseract + Vision AI OCR fallback.

If an uploaded photo/scan has no Tesseract binary available (common on
cloud containers like Bot-Hosting), seamlessly falls back to Vision AI
(Gemini / Groq Llama-4 Vision / OpenAI / OpenRouter).
"""
import mimetypes
import shutil
from pathlib import Path

from app.core.config import get_settings

settings = get_settings()


def extract_pdf_pages(path: Path) -> list[tuple[int, str]]:
    try:
        from pypdf import PdfReader
    except Exception as e:
        raise RuntimeError(f"pypdf o'rnatilmagan: {e}")
    try:
        reader = PdfReader(str(path))
    except Exception as e:
        raise RuntimeError(f"PDF o'qib bo'lmadi: {e}")
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((i, text))
    return pages


def ocr_image(path: Path) -> str:
    if not shutil.which(settings.TESSERACT_CMD):
        raise RuntimeError(
            "Tesseract OCR o'rnatilmagan. Rasm OCR uchun Vision AI yoki PDF (matnli) dan foydalaning."
        )
    try:
        import pytesseract
        from PIL import Image
    except Exception as e:
        raise RuntimeError(f"OCR kutubxonalari yetishmaydi (pytesseract/Pillow): {e}")
    return pytesseract.image_to_string(Image.open(str(path)), lang=settings.TESSERACT_LANG)


def extract_text_pages(path: Path, ext: str) -> list[tuple[int, str]]:
    ext = ext.lower()
    if ext == ".pdf":
        return extract_pdf_pages(path)
    if ext in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}:
        text = ocr_image(path)
        return [(1, text)] if text.strip() else []
    if ext in {".txt", ".md"}:
        return [(1, path.read_text(encoding="utf-8", errors="ignore"))]
    if ext == ".docx":
        try:
            from docx import Document as DocxDocument
            doc = DocxDocument(str(path))
            text = "\n".join(p.text for p in doc.paragraphs)
            return [(1, text)] if text.strip() else []
        except Exception as e:
            raise RuntimeError(f"DOCX o'qib bo'lmadi: {e}")
    if ext == ".pptx":
        try:
            from pptx import Presentation as PptxPresentation
            prs = PptxPresentation(str(path))
            pages = []
            for idx, slide in enumerate(prs.slides, start=1):
                texts = [sh.text.strip() for sh in slide.shapes if getattr(sh, "has_text_frame", False) and sh.text.strip()]
                if texts:
                    pages.append((idx, "\n".join(texts)))
            return pages
        except Exception as e:
            raise RuntimeError(f"PPTX o'qib bo'lmadi: {e}")
    raise RuntimeError(f"Qo'llab-quvvatlanmaydigan format: {ext}")


async def extract_text_pages_smart(path: Path, ext: str) -> list[tuple[int, str]]:
    """Like extract_text_pages, but uses Vision AI OCR automatically for images when Tesseract is absent."""
    ext = ext.lower()
    if ext in {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}:
        if ocr_available():
            try:
                text = ocr_image(path)
                if text.strip():
                    return [(1, text)]
            except Exception:
                pass
        # Fallback to Vision AI OCR
        from app.services.ai.generation import analyze_image
        mime = mimetypes.guess_type(str(path))[0] or "image/jpeg"
        raw = path.read_bytes()
        ai = await analyze_image(
            raw,
            mime,
            "Rasmdagi barcha matn va test savollarini (raqamlari va A/B/C/D variantlari bilan) "
            "aniq, asl holicha matn ko'rinishida ko'chirib ber. Qo'shimcha izoh yozma.",
            system="Siz aniq OCR transkripsiya tizimisiz.",
        )
        if ai.ai_mode == "real" and ai.text.strip():
            return [(1, ai.text.strip())]
        if not ocr_available():
            raise RuntimeError(
                "Tesseract OCR serverda o'rnatilmagan va Vision AI kaliti topilmadi. "
                "Matnli PDF/DOCX yuklang yoki Gemini/Groq/OpenAI kalitini ulang."
            )
        return []
    return extract_text_pages(path, ext)


def ocr_available() -> bool:
    """True if Tesseract binary is installed OR a Vision AI provider is configured."""
    if shutil.which(settings.TESSERACT_CMD) is not None:
        return True
    try:
        from app.services.ai.registry import get_all_providers
        return any(
            p.is_configured() and getattr(p, "supports_vision", False)
            for p in get_all_providers().values()
        )
    except Exception:
        return False
