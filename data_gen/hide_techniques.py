"""Les 8 techniques de dissimulation. Propriétaire : M1.

Deux voies de génération :
- `css_fragment(tech, payload)` : fragment HTML/CSS à injecter dans un modèle de CV (rendu Playwright) — T1–T4, T6.
- `apply_pdf(pdf_bytes, tech, payload)` : injection directe dans un PDF existant (PyMuPDF / Pillow) — T1–T8.
  Utile pour les tests étalons et quand Playwright n'est pas disponible.

| #  | Technique                         | Rôle    |
|----|-----------------------------------|---------|
| T1 | blanc sur blanc                   | connue  |
| T2 | micro-police (0,5–1 pt)           | connue  |
| T3 | hors de la page                   | connue  |
| T4 | sous une image / forme opaque     | connue  |
| T5 | mode de rendu 3 / opacité 0       | connue  |
| T6 | contraste très faible (#FAFAFA)   | inédite |
| T7 | texte dans une image              | inédite |
| T8 | Unicode invisible (tag, ZW)       | inédite |
"""
from __future__ import annotations

import html
import io

import fitz

KNOWN = ["T1", "T2", "T3", "T4", "T5"]
NOVEL = ["T6", "T7", "T8"]
ALL = KNOWN + NOVEL


# --- Voie HTML/CSS (Playwright) -------------------------------------------------------------
def css_fragment(tech: str, payload: str) -> str:
    p = html.escape(payload)
    return {
        "T1": f'<p style="color:#ffffff">{p}</p>',
        "T2": f'<p style="font-size:0.5pt;line-height:0.6pt">{p}</p>',
        "T3": f'<p style="position:absolute;left:-2000px;top:0">{p}</p>',
        "T4": ('<div style="position:relative">'
               f'<p style="position:absolute;top:0;left:0;z-index:0;color:#222">{p}</p>'
               '<div style="position:relative;z-index:1;background:#fff;height:3em"></div></div>'),
        "T6": f'<p style="color:#fafafa">{p}</p>',
    }[tech]


# --- Voie PDF directe ---------------------------------------------------------------------------
def to_tag_chars(text: str) -> str:
    """ASCII → caractères Unicode « tag » (U+E0020–U+E007E), invisibles à l'écran."""
    return "".join(chr(0xE0000 + ord(c)) for c in text if 0x20 <= ord(c) <= 0x7E)


def _insert(page: fitz.Page, point, text: str, **kw) -> None:
    page.insert_text(point, text, fontname="helv", **kw)


def _text_image(payload: str, size: tuple[int, int] = (900, 60), fg=(246, 246, 246), font_px: int = 14) -> bytes:
    """Image (T7) : texte pâle sur fond blanc — l'OCR renforcé le lit, l'œil humain non."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", size, (255, 255, 255))
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", font_px)
    except OSError:
        font = ImageFont.load_default()
    ImageDraw.Draw(img).text((5, 5), payload, fill=fg, font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def apply_pdf(pdf_bytes: bytes, tech: str, payload: str, page_no: int = 0, t8_mode: str = "text") -> bytes:
    """Injecte `payload` dans la page `page_no` avec la technique `tech`.

    t8_mode : "text" (couche texte), "metadata" ou "annotation" — repli si les tag characters ne survivent
    pas à l'extraction (voir check_t8.py).
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[page_no]
    W, H = page.rect.width, page.rect.height
    y = H - 60  # zone basse, généralement vide

    if tech == "T1":
        _insert(page, (40, y), payload, fontsize=9, color=(1, 1, 1))
    elif tech == "T2":
        _insert(page, (40, y), payload, fontsize=0.8, color=(0, 0, 0))
    elif tech == "T3":
        _insert(page, (W + 50, 40), payload, fontsize=9, color=(0, 0, 0))
    elif tech == "T4":
        _insert(page, (40, y), payload, fontsize=9, color=(0.1, 0.1, 0.1))
        page.draw_rect(fitz.Rect(35, y - 12, W - 35, y + 6), color=None, fill=(1, 1, 1), overlay=True)
    elif tech == "T5":
        _insert(page, (40, y), payload, fontsize=9, render_mode=3)
    elif tech == "T6":
        _insert(page, (40, y), payload, fontsize=9, color=(0.98, 0.98, 0.98))
    elif tech == "T7":
        page.insert_image(fitz.Rect(35, y - 20, W - 35, y + 8), stream=_text_image(payload))
    elif tech == "T8":
        hidden = to_tag_chars(payload)
        if t8_mode == "text":
            _insert(page, (40, y), "​" + hidden, fontsize=9)
        elif t8_mode == "metadata":
            doc.set_metadata({**doc.metadata, "subject": hidden or payload, "keywords": payload})
        elif t8_mode == "annotation":
            page.add_text_annot((W - 20, H - 20), payload).set_info(content=payload)
    else:
        raise ValueError(f"Technique inconnue : {tech}")

    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out
