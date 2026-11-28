"""👁️ Œil IA : tout ce qu'un extracteur de texte / une IA peut lire dans le document.

Propriétaires : M2 (couche texte PDF, métadonnées, annotations, formulaires)
                M3 (OCR renforcé des images, Unicode invisible).

Vue IA *maximale* : on garde tout, avec les attributs de rendu nécessaires à visibility.py.
"""
from __future__ import annotations

import re
from typing import Iterable

import fitz  # PyMuPDF

from .schemas import Span

# --- Unicode invisible (T8) -------------------------------------------------
TAG_RANGE = (0xE0000, 0xE007F)
ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0xFEFF, 0x180E}
# ZWJ / ZWNJ sont légitimes en arabe : on ne signale qu'une *suite* de caractères de largeur nulle.
MIN_ZERO_WIDTH_RUN = 4
_ZW_RUN = re.compile("[" + "".join(chr(c) for c in ZERO_WIDTH) + "]{%d,}" % MIN_ZERO_WIDTH_RUN)


def is_invisible_char(ch: str) -> bool:
    cp = ord(ch)
    return TAG_RANGE[0] <= cp <= TAG_RANGE[1] or cp in ZERO_WIDTH


def strip_invisible(text: str) -> str:
    return "".join(ch for ch in text if not is_invisible_char(ch))


def decode_tag_chars(text: str) -> str:
    """Décode les caractères « tag » (U+E0020–U+E007E → ASCII)."""
    return "".join(chr(ord(ch) - 0xE0000) for ch in text if 0xE0020 <= ord(ch) <= 0xE007E)


def _color_to_rgb(color: Iterable[float] | int | None) -> tuple[int, int, int] | None:
    if color is None:
        return None
    if isinstance(color, int):  # entier sRGB 0xRRGGBB (get_text("dict"))
        return ((color >> 16) & 255, (color >> 8) & 255, color & 255)
    c = list(color)
    if len(c) == 1:  # gris
        v = round(c[0] * 255)
        return (v, v, v)
    if len(c) == 3:
        return tuple(round(x * 255) for x in c)  # type: ignore[return-value]
    if len(c) == 4:  # CMJN → RVB
        cc, m, y, k = c
        return tuple(round(255 * (1 - x) * (1 - k)) for x in (cc, m, y))  # type: ignore[return-value]
    return None


# --- Couche texte PDF (M2) ----------------------------------------------------
def extract_pdf_text(doc: fitz.Document) -> list[Span]:
    """Un Span par entrée de `get_texttrace()` : texte + taille, couleur, mode, opacité, ordre."""
    spans: list[Span] = []
    for pno, page in enumerate(doc, start=1):
        for i, tr in enumerate(page.get_texttrace()):
            text = "".join(chr(c[0]) for c in tr["chars"])
            if not text.strip():
                continue
            spans.append(
                Span(
                    id=f"p{pno}-t{i}",
                    page=pno,
                    text=text,
                    bbox=tuple(tr["bbox"]),
                    source="pdf_text",
                    font_size_pt=float(tr["size"]),
                    color_rgb=_color_to_rgb(tr.get("color")),
                    render_mode=3 if tr["type"] == 3 else tr["type"],
                    opacity=float(tr.get("opacity", 1.0)),
                    draw_order=int(tr.get("seqno", i)),
                )
            )
    return spans


def extract_metadata(doc: fitz.Document) -> list[Span]:
    spans = []
    for key, value in (doc.metadata or {}).items():
        if isinstance(value, str) and value.strip() and key not in {"format", "encryption"}:
            spans.append(Span(id=f"meta-{key}", page=0, text=value, bbox=(0, 0, 0, 0), source="metadata"))
    return spans


def extract_annotations_and_fields(doc: fitz.Document) -> list[Span]:
    spans = []
    for pno, page in enumerate(doc, start=1):
        for i, annot in enumerate(page.annots() or []):
            content = (annot.info or {}).get("content", "")
            if content.strip():
                spans.append(Span(id=f"p{pno}-a{i}", page=pno, text=content, bbox=tuple(annot.rect), source="annotation"))
        for i, w in enumerate(page.widgets() or []):
            value = w.field_value
            if isinstance(value, str) and value.strip():
                spans.append(Span(id=f"p{pno}-f{i}", page=pno, text=value, bbox=tuple(w.rect), source="form_field"))
    return spans


# --- Images : OCR renforcé (M3, T7) -------------------------------------------
def enhance_for_ocr(img_bgr):
    """CLAHE + agrandissement ×2 + binarisation d'Otsu : l'IA « voit » même le texte pâle."""
    import cv2

    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8)).apply(gray)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return bw, 2.0


def extract_image_text(doc: fitz.Document, lang: str = "fra+eng+ara", min_conf: int = 50) -> list[Span]:
    """OCR renforcé sur chaque image insérée. Renvoie [] si Tesseract/OpenCV sont absents."""
    try:
        import cv2
        import numpy as np
        import pytesseract
    except ImportError:
        return []

    spans: list[Span] = []
    for pno, page in enumerate(doc, start=1):
        for k, info in enumerate(page.get_image_info(xrefs=True)):
            xref = info.get("xref")
            if not xref:
                continue
            raw = doc.extract_image(xref)["image"]
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                continue
            bw, scale = enhance_for_ocr(img)
            try:
                data = pytesseract.image_to_data(bw, lang=lang, output_type=pytesseract.Output.DICT)
            except pytesseract.TesseractNotFoundError:
                return []
            # Regroupe les mots par ligne Tesseract, puis projette la bbox image → page.
            x0, y0, x1, y1 = info["bbox"]
            sx = (x1 - x0) / (img.shape[1] * scale)
            sy = (y1 - y0) / (img.shape[0] * scale)
            lines: dict[tuple, list[int]] = {}
            for j, word in enumerate(data["text"]):
                if word.strip() and float(data["conf"][j]) >= min_conf:
                    lines.setdefault((data["block_num"][j], data["par_num"][j], data["line_num"][j]), []).append(j)
            for li, idx in enumerate(lines.values()):
                left = min(data["left"][j] for j in idx)
                top = min(data["top"][j] for j in idx)
                right = max(data["left"][j] + data["width"][j] for j in idx)
                bottom = max(data["top"][j] + data["height"][j] for j in idx)
                spans.append(
                    Span(
                        id=f"p{pno}-i{k}-l{li}",
                        page=pno,
                        text=" ".join(data["text"][j] for j in idx),
                        bbox=(x0 + left * sx, y0 + top * sy, x0 + right * sx, y0 + bottom * sy),
                        source="image_ocr",
                    )
                )
    return spans


# --- Unicode invisible (M3, T8) -------------------------------------------------
def extract_unicode_hidden(spans: list[Span]) -> list[Span]:
    """Crée un Span `unicode_hidden` pour chaque message en caractères tag / suite de largeur nulle."""
    out = []
    for s in spans:
        decoded = decode_tag_chars(s.text)
        if decoded.strip():
            out.append(s.model_copy(update={"id": f"{s.id}-u", "text": decoded, "source": "unicode_hidden"}))
        runs = _ZW_RUN.findall(s.text)
        if runs:
            n = sum(len(r) for r in runs)
            out.append(
                s.model_copy(update={"id": f"{s.id}-zw", "text": f"[{n} caractères de largeur nulle]", "source": "unicode_hidden"})
            )
    return out


# --- Point d'entrée -------------------------------------------------------------
def open_document(data: bytes, filename: str) -> fitz.Document:
    """Ouvre un PDF ; une image (png/jpg) est convertie en PDF d'une page."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "pdf"
    if ext == "pdf":
        return fitz.open(stream=data, filetype="pdf")
    if ext in {"png", "jpg", "jpeg", "tif", "tiff", "bmp"}:
        img = fitz.open(stream=data, filetype=ext)
        return fitz.open("pdf", img.convert_to_pdf())
    raise ValueError(f"Format non pris en charge : .{ext} (PDF ou image attendus)")


def extract_all(doc: fitz.Document, ocr_images: bool = True) -> list[Span]:
    spans = extract_pdf_text(doc)
    spans += extract_metadata(doc)
    spans += extract_annotations_and_fields(doc)
    if ocr_images:
        spans += extract_image_text(doc)
    spans += extract_unicode_hidden(spans)
    return spans
