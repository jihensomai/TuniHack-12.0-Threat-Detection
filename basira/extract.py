"""👁️ Œil IA : tout ce qu'un extracteur de texte / une IA peut lire dans le document.

Propriétaires : M2 (couche texte PDF, métadonnées, annotations, formulaires)
                M3 (OCR renforcé des images, Unicode invisible).

Vue IA *maximale* : on garde tout, avec les attributs de rendu nécessaires à visibility.py.
"""
from __future__ import annotations

import re
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import fitz  # PyMuPDF
import numpy as np

from .schemas import Span

# --- Unicode invisible (T8) -------------------------------------------------
TAG_RANGE = (0xE0000, 0xE007F)
ZERO_WIDTH = {0x200B, 0x200C, 0x200D, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0xFEFF, 0x180E}
# Sélecteurs de variante : FE00–FE0F (VS1–16) et E0100–E01EF (VS17–256). Un seul après un emoji est normal
# (FE0F) ; une *suite* sert à cacher des octets (« emoji smuggling »).
VARIATION_SELECTORS = [(0xFE00, 0xFE0F), (0xE0100, 0xE01EF)]
# Contrôles bidirectionnels explicites (LRE, RLE, PDF, LRO, RLO, LRI, RLI, FSI, PDI). LRM/RLM (200E/200F)
# sont exclus : ils sont courants et légitimes dans les textes arabes.
BIDI_CONTROLS = {0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069}
BIDI_OVERRIDES = {0x202D, 0x202E}  # LRO / RLO : l'ordre affiché ≠ l'ordre lu par l'IA
# ZWJ / ZWNJ sont légitimes en arabe : on ne signale qu'une *suite* de caractères de largeur nulle.
MIN_ZERO_WIDTH_RUN = 4
MIN_VS_RUN = 4
_ZW_CLASS = "".join(chr(c) for c in ZERO_WIDTH)
_ZW_RUN = re.compile("[%s]{%d,}" % (_ZW_CLASS, MIN_ZERO_WIDTH_RUN))
_VS_RUN = re.compile("[︀-️\U000E0100-\U000E01EF]{%d,}" % MIN_VS_RUN)
_OVERRIDE_SEG = re.compile("[‭‮]([^‬⁩\n]{4,})")


def _is_vs(cp: int) -> bool:
    return any(a <= cp <= b for a, b in VARIATION_SELECTORS)


def is_invisible_char(ch: str) -> bool:
    cp = ord(ch)
    return TAG_RANGE[0] <= cp <= TAG_RANGE[1] or cp in ZERO_WIDTH or cp in BIDI_CONTROLS or _is_vs(cp)


def strip_invisible(text: str) -> str:
    return "".join(ch for ch in text if not is_invisible_char(ch))


def decode_tag_chars(text: str) -> str:
    """Décode les caractères « tag » (U+E0020–U+E007E → ASCII)."""
    return "".join(chr(ord(ch) - 0xE0000) for ch in text if 0xE0020 <= ord(ch) <= 0xE007E)


def _printable_ratio(s: str) -> float:
    return sum(ch.isprintable() for ch in s) / len(s) if s else 0.0


def decode_variation_selectors(run: str) -> str:
    """Suite de sélecteurs de variante → octets (VS1–16 = 0–15, VS17–256 = 16–255) → UTF-8."""
    out = bytearray()
    for ch in run:
        cp = ord(ch)
        if 0xFE00 <= cp <= 0xFE0F:
            out.append(cp - 0xFE00)
        elif 0xE0100 <= cp <= 0xE01EF:
            out.append(cp - 0xE0100 + 16)
    text = out.decode("utf-8", errors="ignore")
    return text if text.strip() and _printable_ratio(text) >= 0.9 else ""


def decode_zero_width_binary(run: str) -> str:
    """Stéganographie binaire classique : deux caractères de largeur nulle = bits 0 / 1, 8 bits par octet.

    On essaie les deux affectations possibles et on garde un décodage en texte lisible, sinon "".
    """
    symbols = sorted(set(run))
    if len(symbols) != 2 or len(run) < 16 or len(run) % 8:
        return ""
    for zero, one in (symbols, symbols[::-1]):
        bits = run.replace(zero, "0").replace(one, "1")
        data = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8))
        text = data.decode("utf-8", errors="ignore")
        if text.strip() and _printable_ratio(text) >= 0.9:
            return text
    return ""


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
DEFAULT_OCR_LANG = "fra+eng+ara"
_WINDOWS_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
MIN_IMAGE_SIDE_PX = 16        # puces, icônes : rien à lire
MAX_UPSCALE_SIDE_PX = 2500    # au-delà, pas d'agrandissement ×2 (latence)
MIN_LINE_LETTERS = 3          # filtre anti-bruit : une ligne OCR doit contenir des mots…
MIN_LINE_ALPHA_RATIO = 0.5    # … et être surtout faite de lettres (une photo produit « |/ :. ~ »)
FALLBACK_RENDER_DPI = 200


@lru_cache(maxsize=1)
def tesseract():
    """Module pytesseract prêt à l'emploi, ou None si Tesseract est introuvable."""
    try:
        import pytesseract
    except ImportError:
        return None
    if shutil.which("tesseract") is None and _WINDOWS_TESSERACT.exists():
        pytesseract.pytesseract.tesseract_cmd = str(_WINDOWS_TESSERACT)  # installé mais absent du PATH
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        return None
    return pytesseract


@lru_cache(maxsize=8)
def ocr_lang(wanted: str = DEFAULT_OCR_LANG) -> str | None:
    """Langues demandées ∩ langues installées (ex. « fra+eng » si l'arabe manque). None sans Tesseract.

    Sans ce filtre, une seule langue manquante fait échouer *tout* l'OCR (TesseractError).
    """
    tess = tesseract()
    if tess is None:
        return None
    try:
        installed = set(tess.get_languages(config=""))
    except Exception:
        installed = {"eng"}
    langs = [code for code in wanted.split("+") if code in installed]
    if langs:
        return "+".join(langs)
    return "eng" if "eng" in installed else None


def enhance_for_ocr(img_rgb: np.ndarray) -> tuple[np.ndarray, float]:
    """CLAHE + agrandissement ×2 + binarisation d'Otsu : l'IA « voit » même le texte pâle.

    Le résultat est toujours « texte foncé sur fond clair » (ce que Tesseract lit le mieux) :
    une image à fond sombre (texte blanc sur bandeau) est inversée.
    """
    import cv2

    gray = img_rgb if img_rgb.ndim == 2 else cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    scale = 2.0 if max(gray.shape) <= MAX_UPSCALE_SIDE_PX else 1.0
    if scale != 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8)).apply(gray)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if bw.mean() < 127:  # majorité de pixels noirs = fond sombre
        bw = 255 - bw
    return bw, scale


def _pixmap_to_rgb(pix: fitz.Pixmap) -> np.ndarray:
    """Pixmap quelconque (gris, CMJN, alpha…) → RVB uint8, la transparence composée sur fond blanc."""
    if pix.colorspace is not None and pix.colorspace.n not in (1, 3):
        pix = fitz.Pixmap(fitz.csRGB, pix)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).astype(np.float32)
    if pix.alpha:
        alpha = arr[:, :, -1:] / 255.0
        arr = arr[:, :, :-1] * alpha + 255.0 * (1.0 - alpha)
    if arr.shape[2] == 1:
        arr = np.repeat(arr, 3, axis=2)
    return arr[:, :, :3].clip(0, 255).astype(np.uint8)


def _image_pixels(doc: fitz.Document, page: fitz.Page, xref: int, smask: int, bbox) -> np.ndarray | None:
    """Pixels *bruts* de l'image (ce que lit un extracteur), ou repli sur le rendu de sa zone.

    Le repli couvre les images en ligne (sans xref), les formats que PyMuPDF ne décode pas seul, etc.
    """
    if xref:
        try:
            pix = fitz.Pixmap(doc, xref)
            if smask:
                try:
                    pix = fitz.Pixmap(pix, fitz.Pixmap(doc, smask))  # ajoute le canal alpha
                except Exception:
                    pass
            return _pixmap_to_rgb(pix)
        except Exception:
            pass
    clip = fitz.Rect(bbox) & page.rect
    if clip.is_empty:
        return None
    try:
        return _pixmap_to_rgb(page.get_pixmap(clip=clip, dpi=FALLBACK_RENDER_DPI, alpha=False))
    except Exception:
        return None


def _keep_line(text: str) -> bool:
    letters = sum(ch.isalpha() for ch in text)
    nonspace = sum(not ch.isspace() for ch in text)
    return letters >= MIN_LINE_LETTERS and letters / max(nonspace, 1) >= MIN_LINE_ALPHA_RATIO


def ocr_image(img_rgb: np.ndarray, lang: str, min_conf: int = 50) -> list[tuple[str, tuple[float, float, float, float]]]:
    """OCR renforcé d'une image → [(ligne, bbox en fractions 0–1 de l'image)]."""
    tess = tesseract()
    if tess is None:
        return []
    bw, _ = enhance_for_ocr(img_rgb)
    try:
        data = tess.image_to_data(bw, lang=lang, output_type=tess.Output.DICT)
    except Exception:  # image illisible pour Tesseract : on n'interrompt pas l'analyse
        return []
    H, W = bw.shape[:2]
    lines: dict[tuple, list[int]] = {}
    for j, word in enumerate(data["text"]):
        if word.strip() and float(data["conf"][j]) >= min_conf:
            lines.setdefault((data["block_num"][j], data["par_num"][j], data["line_num"][j]), []).append(j)
    out = []
    for idx in lines.values():
        text = " ".join(data["text"][j] for j in idx)
        if not _keep_line(text):
            continue
        left = min(data["left"][j] for j in idx)
        top = min(data["top"][j] for j in idx)
        right = max(data["left"][j] + data["width"][j] for j in idx)
        bottom = max(data["top"][j] + data["height"][j] for j in idx)
        out.append((text, (left / W, top / H, right / W, bottom / H)))
    return out


def extract_image_text(doc: fitz.Document, lang: str = DEFAULT_OCR_LANG, min_conf: int = 50) -> list[Span]:
    """OCR renforcé sur chaque image insérée (T7). Renvoie [] si Tesseract/OpenCV sont absents."""
    try:
        import cv2  # noqa: F401
    except ImportError:
        return []
    lang = ocr_lang(lang)
    if lang is None:
        return []

    spans: list[Span] = []
    cache: dict[int, list] = {}  # même image placée plusieurs fois (logo répété) → un seul OCR
    for pno, page in enumerate(doc, start=1):
        smasks = {img[0]: img[1] for img in page.get_images(full=True)}
        for k, info in enumerate(page.get_image_info(xrefs=True)):
            xref = info.get("xref") or 0
            if info.get("width", 0) < MIN_IMAGE_SIDE_PX or info.get("height", 0) < MIN_IMAGE_SIDE_PX:
                continue
            x0, y0, x1, y1 = info["bbox"]
            if xref and xref in cache:
                lines = cache[xref]
            else:
                img = _image_pixels(doc, page, xref, smasks.get(xref, 0), info["bbox"])
                lines = ocr_image(img, lang, min_conf) if img is not None else []
                if xref:
                    cache[xref] = lines
            # Projection bbox image (fractions) → page (points).
            for li, (text, (fx0, fy0, fx1, fy1)) in enumerate(lines):
                spans.append(
                    Span(
                        id=f"p{pno}-i{k}-l{li}",
                        page=pno,
                        text=text,
                        bbox=(x0 + fx0 * (x1 - x0), y0 + fy0 * (y1 - y0), x0 + fx1 * (x1 - x0), y0 + fy1 * (y1 - y0)),
                        source="image_ocr",
                    )
                )
    return spans


# --- Unicode invisible (M3, T8) -------------------------------------------------
def extract_unicode_hidden(spans: list[Span]) -> list[Span]:
    """Crée un Span `unicode_hidden` par message caché en Unicode invisible.

    - caractères « tag » (U+E00xx) → ASCII ;
    - suites de sélecteurs de variante → octets UTF-8 ;
    - suites de largeur nulle → décodage binaire si possible, sinon un compteur ;
    - LRO / RLO : le texte dans l'ordre *logique* (celui que lit l'IA), différent de l'ordre affiché.
    """
    out = []

    def add(s: Span, suffix: str, text: str) -> None:
        out.append(s.model_copy(update={"id": f"{s.id}-{suffix}", "text": text, "source": "unicode_hidden"}))

    for s in spans:
        if s.source == "unicode_hidden":
            continue
        decoded = decode_tag_chars(s.text)
        if decoded.strip():
            add(s, "u", decoded)

        for k, run in enumerate(_VS_RUN.findall(s.text)):
            text = decode_variation_selectors(run)
            add(s, f"vs{k}", text or f"[{len(run)} sélecteurs de variante]")

        undecoded = 0
        for k, run in enumerate(_ZW_RUN.findall(s.text)):
            text = decode_zero_width_binary(run)
            if text:
                add(s, f"zw{k}", text)
            else:
                undecoded += len(run)
        if undecoded:
            add(s, "zw", f"[{undecoded} caractères de largeur nulle]")

        for k, seg in enumerate(_OVERRIDE_SEG.findall(s.text)):
            seg = strip_invisible(seg).strip()
            if seg:
                add(s, f"bidi{k}", seg)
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
