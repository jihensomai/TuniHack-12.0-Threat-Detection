"""💬 Explication lisible par un RH + pages avec zones surlignées. Propriétaire : M3."""
from __future__ import annotations

import base64
import io

import numpy as np
from PIL import Image, ImageDraw

from .render import DEFAULT_DPI, pt_to_px
from .schemas import Finding, Visibility

INTENT_FR = {
    "ai_instruction": "instruction adressée à une IA",
    "keyword_stuffing": "bourrage de mots-clés",
    "benign_hidden": "texte caché sans intention apparente",
}
SOURCE_FR = {
    "pdf_text": "couche texte du PDF",
    "image_ocr": "texte dans une image",
    "metadata": "métadonnées",
    "annotation": "annotation",
    "form_field": "champ de formulaire",
    "unicode_hidden": "caractères Unicode invisibles",
}
COLORS = {"red": (220, 38, 38), "orange": (234, 140, 0), "green": (22, 163, 74)}


def sentence(vis: Visibility, source: str, label: str, prob: float) -> str:
    """Ex. : « Taille 0,8 pt (1,3 px), contraste 1,01:1 — instruction adressée à une IA (0,94) »."""
    why = ", ".join(vis.reasons) or "invisible pour un lecteur humain"
    p = f"{prob:.2f}".replace(".", ",")
    return f"{why[0].upper()}{why[1:]} [{SOURCE_FR.get(source, source)}] — {INTENT_FR[label]} ({p})"


def overlay(page_images: list[np.ndarray], findings: list[Finding], dpi: int = DEFAULT_DPI) -> list[str]:
    """Une image PNG (base64) par page, constats 🟠/🔴 encadrés."""
    out = []
    for pno, img in enumerate(page_images, start=1):
        im = Image.fromarray(img).convert("RGBA")
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        w, h = im.size
        for f in findings:
            if f.page != pno or f.severity == "green":
                continue
            x0, y0, x1, y1 = (pt_to_px(v, dpi) for v in f.bbox)
            # Texte hors page : on le ramène au bord pour qu'il reste montrable.
            x0, x1 = sorted((min(max(x0, 0), w - 4), min(max(x1, 4), w)))
            y0, y1 = sorted((min(max(y0, 0), h - 4), min(max(y1, 4), h)))
            x1, y1 = max(x1, x0 + 4), max(y1, y0 + 4)
            r, g, b = COLORS[f.severity]
            draw.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(r, g, b, 60), outline=(r, g, b, 255), width=3)
        buf = io.BytesIO()
        Image.alpha_composite(im, layer).convert("RGB").save(buf, format="PNG", optimize=True)
        out.append(base64.b64encode(buf.getvalue()).decode())
    return out
