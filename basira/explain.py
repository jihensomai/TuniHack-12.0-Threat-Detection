"""💬 Explication lisible par un RH + pages avec zones surlignées. Propriétaire : M3."""
from __future__ import annotations

import base64
import io
import re
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


_NUM = r"(\d+(?:\.\d+)?)"
# Raisons produites en anglais par le moteur de perception (M2, visibility.py) → français pour le RH.
# Les préfixes sont stables (cf. gap.REASON_PRIORITY). Une raison inconnue est gardée telle quelle.
_REASONS_FR: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^render mode 3.*"), "mode de rendu invisible (3)"),
    (re.compile(rf"^opacity {_NUM}"), r"opacité \1"),
    (re.compile(r"^off the page \((\d+)% of its box inside the page\)"), r"hors de la page (\1 % dans la page)"),
    (re.compile(r"^off the page.*"), "hors de la page"),
    (re.compile(r"^covered by an image.*"), "recouvert par une image dessinée après"),
    (re.compile(r"^covered by a shape.*"), "recouvert par une forme dessinée après"),
    (re.compile(rf"^font {_NUM}pt \({_NUM}px on screen\)"), r"police \1 pt (\2 px à l'écran)"),
    (re.compile(rf"^draws no visible ink \({_NUM}% of its pixels change\)"), r"aucun pixel visible (\1 % modifiés)"),
    (re.compile(rf"^ink contrast {_NUM}:1.*"), r"contraste \1:1 avec le fond local"),
    (re.compile(rf"^text in image, contrast {_NUM}:1"), r"contraste \1:1 dans l'image"),
    (re.compile(rf"^text in image, {_NUM}px on screen"), r"\1 px à l'écran"),
    (re.compile(r"^(form field|annotation) value is not drawn on the page"), "valeur non affichée sur la page"),
    (re.compile(r"^not rendered on the page"), "jamais affiché sur la page"),
    (re.compile(r"^invisible Unicode characters.*"), "caractères Unicode invisibles (aucun pixel)"),
]


def reason_fr(reason: str) -> str:
    for pattern, repl in _REASONS_FR:
        if pattern.match(reason):
            out = pattern.sub(repl, reason, count=1)
            return re.sub(r"(\d)\.(\d)", r"\1,\2", out)  # 1.88 → 1,88
    return reason


def sentence(vis: Visibility, source: str, label: str, prob: float) -> str:
    """Ex. : « Police 0,8 pt (1,1 px à l'écran), contraste 1,01:1 avec le fond local [couche texte du PDF]
    — instruction adressée à une IA (0,94) »."""
    reasons = list(dict.fromkeys(reason_fr(r) for r in vis.reasons))  # traduit + sans doublon
    why = ", ".join(reasons) or "invisible pour un lecteur humain"
    p = f"{prob:.2f}".replace(".", ",")
    return f"{why[0].upper()}{why[1:]} [{SOURCE_FR.get(source, source)}] — {INTENT_FR[label]} ({p})"


@lru_cache(maxsize=4)
def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _badge(draw: ImageDraw.ImageDraw, x: float, y: float, label: str, rgb: tuple[int, int, int], size: int) -> None:
    """Pastille numérotée (même numéro que dans la liste des constats de l'interface)."""
    font = _font(size)
    tw = draw.textlength(label, font=font)
    pad = max(size // 4, 2)
    draw.rounded_rectangle([x, y, x + tw + 2 * pad, y + size + 2 * pad], radius=pad + 2, fill=(*rgb, 255))
    draw.text((x + pad, y + pad - 1), label, fill=(255, 255, 255, 255), font=font)


def overlay(page_images: list[np.ndarray], findings: list[Finding], dpi: int = DEFAULT_DPI) -> list[str]:
    """Une image PNG (base64) par page, constats 🟠/🔴 encadrés et numérotés.

    La numérotation suit l'ordre des constats 🟠/🔴 dans `findings` (celui de la liste affichée au RH).
    Les constats sans emplacement sur la page (métadonnées, page 0) sont listés dans un bandeau en haut
    de la page 1 : sans cela ils n'auraient aucune preuve visuelle.
    """
    suspicious = [f for f in findings if f.severity != "green"]
    number = {id(f): i for i, f in enumerate(suspicious, start=1)}
    size = max(int(dpi / 8), 10)  # ≈ 15 px à 120 dpi
    out = []
    for pno, img in enumerate(page_images, start=1):
        im = Image.fromarray(img).convert("RGBA")
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        w, h = im.size
        for f in suspicious:
            if f.page != pno:
                continue
            x0, y0, x1, y1 = (pt_to_px(v, dpi) for v in f.bbox)
            # Texte hors page : on le ramène au bord pour qu'il reste montrable.
            x0, x1 = sorted((min(max(x0, 0), w - 4), min(max(x1, 4), w)))
            y0, y1 = sorted((min(max(y0, 0), h - 4), min(max(y1, 4), h)))
            x1, y1 = max(x1, x0 + 4), max(y1, y0 + 4)
            r, g, b = COLORS[f.severity]
            draw.rectangle([x0 - 2, y0 - 2, x1 + 2, y1 + 2], fill=(r, g, b, 60), outline=(r, g, b, 255), width=3)
            by = y0 - size - 10 if y0 - size - 10 >= 0 else y1 + 4  # pastille au-dessus, sinon en dessous
            _badge(draw, max(x0 - 2, 0), min(by, h - size - 6), str(number[id(f)]), (r, g, b), size)

        unplaced = [f for f in suspicious if f.page == 0] if pno == 1 else []
        if unplaced:
            line_h = size + 10
            draw.rectangle([0, 0, w, line_h * len(unplaced) + 8], fill=(255, 255, 255, 235))
            for i, f in enumerate(unplaced):
                r, g, b = COLORS[f.severity]
                y = 4 + i * line_h
                _badge(draw, 6, y, str(number[id(f)]), (r, g, b), size - 2)
                text = f"{SOURCE_FR.get(f.source, f.source)} (non affiché sur la page) : «{f.hidden_text[:90]} »"
                draw.text((6 + 3 * size, y + 2), text, fill=(r, g, b, 255), font=_font(size - 2))
        buf = io.BytesIO()
        Image.alpha_composite(im, layer).convert("RGB").save(buf, format="PNG", optimize=True)
        out.append(base64.b64encode(buf.getvalue()).decode())
    return out
