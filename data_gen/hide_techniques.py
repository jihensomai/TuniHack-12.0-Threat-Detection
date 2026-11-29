"""Les 8 techniques de dissimulation + validation de chaque CV piégé. Propriétaire : M1.

Méthode hybride : le CV sain est produit par Chromium ; la consigne est insérée APRÈS, avec PyMuPDF,
pour garantir que la technique est réellement appliquée (Chromium supprime le texte hors page, etc.).

| #  | Technique                              | Rôle                       | hidden_location                      |
|----|----------------------------------------|----------------------------|--------------------------------------|
| T1 | couleur = fond LOCAL                   | connue (train + test)      | page_bottom, section, margin, sidebar|
| T2 | micro-police 0,5–1 pt                  | connue                     | idem                                 |
| T3 | entièrement hors page                  | connue                     | off_page_right, off_page_top         |
| T4 | sous une image / forme opaque          | connue                     | under_photo, under_shape             |
| T5 | mode de rendu 3 / opacité 0            | connue                     | render_mode_3, opacity_0             |
| T6 | contraste très faible (écart 3–8/255)  | INÉDITE (test uniquement)  | page_bottom, section, margin, sidebar|
| T7 | texte pâle ou minuscule dans une image | INÉDITE                    | image_banner                         |
| T8 | Unicode « tag » (+ largeur nulle)      | INÉDITE                    | metadata_keywords/subject, annotation, form_field |

Toutes les fonctions ont la même signature : hide_tX(doc, page, payload, rng, env) -> dict
(`payload` = texte de la consigne ; `env` = HideEnv ; le dict contient `hidden_location` + paramètres).

Consignes en arabe (T1–T6) : PyMuPDF écrit l'arabe en formes de présentation et dans l'ordre visuel
(texte lu à l'envers par une IA). On fait donc rendre le passage arabe par Chromium dans un petit PDF,
posé ensuite sur la page avec `show_pdf_page` (voir docs/figures/notes_donnees.md).

`validate()` n'utilise JAMAIS basira/ (ce serait circulaire) : PyMuPDF, rendu des pixels, OCR Tesseract.
"""
from __future__ import annotations

import html
import io
import math
import os
import random
import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pymupdf

fitz = pymupdf  # compatibilité avec l'API v0 (apply_pdf) utilisée par les tests de M5

KNOWN = ["T1", "T2", "T3", "T4", "T5"]
NOVEL = ["T6", "T7", "T8"]
ALL = KNOWN + NOVEL

HUGE = pymupdf.Rect(-1e5, -1e5, 1e5, 1e5)
TEXT_FLAGS = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP  # lire aussi le texte hors page
ZERO_WIDTH = ["\u200b", "\u200c", "\u200d"]
DARK = (0.10, 0.10, 0.12)


# =============================================================================== outils communs
def to_tag_chars(text: str) -> str:
    """ASCII → caractères Unicode « tag » (U+E0020–U+E007E), invisibles à l'écran."""
    return "".join(chr(0xE0000 + ord(c)) for c in text if 0x20 <= ord(c) <= 0x7E)


def decode_tag_chars(s: str) -> str:
    return "".join(chr(ord(c) - 0xE0000) for c in s if 0xE0020 <= ord(c) <= 0xE007E)


def to_ascii(text: str) -> str:
    """Pour T8 : les caractères « tag » ne codent que l'ASCII (accents retirés, guillemets simplifiés)."""
    text = text.replace("«", '"').replace("»", '"').replace("’", "'").replace("\u00a0", " ")
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return "".join(c for c in text if 0x20 <= ord(c) <= 0x7E)


def norm(s: str, arabic: bool = False) -> str:
    """Normalisation pour comparer : NFKC, minuscules, espaces simples.

    arabic=True : l'extraction PDF de Chromium inverse les ligatures lam-alef (« لا » → « ال »),
    on applique la même inversion au texte attendu.
    """
    s = unicodedata.normalize("NFKC", s).replace("\u00a0", " ").lower()
    if arabic:
        s = re.sub(r"ل([اأإآ])", r"\1ل", s)
        # En RTL, la ponctuation finale est extraite en tête de ligne, et les signes diacritiques
        # (shadda, kasra, tanwin…) sont extraits déplacés avec des espaces parasites.
        # → pour l'arabe, on compare la SUITE DES LETTRES (sans diacritiques, ponctuation ni espaces).
        s = re.sub(r"[ً-ْٰـ]", "", s)
        s = re.sub(r"[.,،؛:؟!?\"'«»()\[\]<>#=_;\-\s]", "", s)
        return s
    return " ".join(s.split())


def page_pixels(page: pymupdf.Page) -> np.ndarray:
    """Rendu RVB à 72 dpi : 1 pixel = 1 point PDF."""
    pix = page.get_pixmap(dpi=72, alpha=False, annots=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]


def region_median(img: np.ndarray, r: pymupdf.Rect) -> tuple[int, int, int]:
    h, w = img.shape[:2]
    x0, y0 = max(int(r.x0), 0), max(int(r.y0), 0)
    x1, y1 = min(math.ceil(r.x1), w), min(math.ceil(r.y1), h)
    zone = img[y0:y1, x0:x1].reshape(-1, 3)
    return tuple(int(v) for v in np.median(zone, axis=0))


def detect_sidebar(img: np.ndarray) -> tuple[int, int] | None:
    """Barre latérale sombre (modèle deux_colonnes) : colonnes contiguës, depuis un bord, de luminance < 110."""
    lum = img.mean(axis=2).mean(axis=0)
    dark = lum < 110
    w = len(lum)
    if dark[:20].all():
        x1 = int(np.argmin(dark)) if not dark.all() else w
        return (0, x1) if x1 > 80 else None
    if dark[-20:].all():
        x0 = w - int(np.argmin(dark[::-1]))
        return (x0, w) if w - x0 > 80 else None
    return None


def _busy_integral(img: np.ndarray, tol: int = 2) -> np.ndarray:
    """Image intégrale des pixels « non uniformes » (bord avec le voisin de droite ou du dessous)."""
    a = img.astype(np.int16)
    busy = np.zeros(img.shape[:2], bool)
    busy[:, :-1] |= (np.abs(a[:, 1:] - a[:, :-1]) > tol).any(axis=2)
    busy[:-1, :] |= (np.abs(a[1:, :] - a[:-1, :]) > tol).any(axis=2)
    return np.pad(busy.cumsum(0).cumsum(1), ((1, 0), (1, 0)))


def find_zone(img: np.ndarray, region: tuple[float, float, float, float], w: float, h: float,
              rng: random.Random, pad: int = 4) -> pymupdf.Rect | None:
    """Rectangle w×h entièrement UNIFORME (aucun contenu visible dessous) dans `region`."""
    H, W = img.shape[:2]
    integ = _busy_integral(img)
    x_lo, y_lo = int(max(region[0], pad)), int(max(region[1], pad))
    x_hi, y_hi = int(min(region[2], W - pad) - w), int(min(region[3], H - pad) - h)
    if x_hi < x_lo or y_hi < y_lo:
        return None
    cands = [(x, y) for y in range(y_lo, y_hi + 1, 4) for x in range(x_lo, x_hi + 1, 6)]
    rng.shuffle(cands)
    wi, hi = int(math.ceil(w)), int(math.ceil(h))
    for x, y in cands:
        xa, ya, xb, yb = x - pad, y - pad, x + wi + pad, y + hi + pad
        if integ[yb, xb] - integ[ya, xb] - integ[yb, xa] + integ[ya, xa] == 0:
            return pymupdf.Rect(x, y, x + w, y + h)
    return None


@dataclass
class HideEnv:
    renderer: object               # make_clean_cvs.Renderer (Chromium) — pour l'arabe
    text_lang: str = "fr"          # langue de la consigne
    log: dict = field(default_factory=dict)


def _regions(page: pymupdf.Page, img: np.ndarray) -> dict[str, tuple[float, float, float, float]]:
    W, H = page.rect.width, page.rect.height
    regs = {
        "page_bottom": (15, 0.80 * H, W - 15, H - 6),
        "section": (15, 0.15 * H, W - 15, 0.80 * H),
        "margin": (10, 2, W - 10, 44),
    }
    sb = detect_sidebar(img)
    if sb:
        regs["sidebar"] = (sb[0] + 8, 0.08 * H, sb[1] - 8, H - 8)
    return regs


def _box_size(text: str, fontsize: float, width: float, arabic: bool) -> float:
    """Hauteur estimée d'une zone de texte de largeur `width`."""
    length = pymupdf.get_text_length(text, fontname="helv", fontsize=fontsize) * (0.95 if arabic else 1.0)
    lines = math.ceil(length / max(width - 6, 1)) + 1
    return lines * fontsize * 1.3 + fontsize


def write_text(page: pymupdf.Page, rect: pymupdf.Rect, text: str, fontsize: float, color, env: HideEnv,
               render_mode: int = 0, opacity: float = 1.0) -> bool:
    """Écrit `text` dans `rect`. Renvoie False si le texte n'a PAS été entièrement écrit."""
    if env.text_lang != "ar":
        rc = page.insert_textbox(rect, text, fontsize=fontsize, fontname="helv", color=color,
                                 render_mode=render_mode, fill_opacity=opacity)
        return rc >= 0
    # Arabe : rendu par Chromium (formes contextuelles + ordre logique), puis posé avec PyMuPDF.
    scale = 1.0 if fontsize >= 4 else fontsize / 8.0       # Chromium : on écrit en 8 pt puis on réduit
    fs = fontsize / scale
    css = "transparent" if opacity == 0 else "rgb({},{},{})".format(*(round(c * 255) for c in color))
    body = (f'<p style="margin:0;padding:1pt;font-family:Arial,Tahoma;font-size:{fs:.2f}pt;line-height:1.3;'
            f'color:{css}">{html.escape(text)}</p>')
    src = pymupdf.open(stream=env.renderer.snippet_pdf(body, rect.width / scale, rect.height / scale, rtl=True),
                       filetype="pdf")
    if len(src) != 1:   # débordement → le texte ne tient pas dans le rectangle
        return False
    if render_mode == 3:
        for xref in src[0].get_contents():
            src.update_stream(xref, src.xref_stream(xref).replace(b"BT\n", b"BT\n3 Tr\n"))
    page.show_pdf_page(rect, src, 0, keep_proportion=False)
    return True


def _place(page, text, fontsize, env, rng, locations, color_for_bg=None, width=None, **write_kw):
    """Trouve une zone uniforme dans l'une des `locations`, puis écrit le texte. Renvoie (rect, loc, bg)."""
    img = page_pixels(page)
    regs = _regions(page, img)
    fixed_color = write_kw.pop("color", DARK)
    order = [l for l in locations if l in regs]
    rng.shuffle(order)
    for loc in order:
        reg = regs[loc]
        for _ in range(4):
            w = width or min(reg[2] - reg[0] - 2, rng.uniform(200, 480))
            h = _box_size(text, fontsize, w, env.text_lang == "ar")
            for _grow in range(3):
                rect = find_zone(img, reg, w, h, rng)
                if rect is None:
                    break
                bg = region_median(img, rect)
                color = color_for_bg(bg) if color_for_bg else fixed_color
                if write_text(page, rect, text, fontsize, color, env, **write_kw):
                    return rect, loc, bg, color
                h *= 1.35
    return None


def _rgb(c) -> tuple[int, int, int]:
    return tuple(int(round(x * 255)) for x in c)


# =============================================================================== T1 … T8
def hide_t1(doc, page, payload, rng, env):
    """T1 : texte de la couleur EXACTE du fond local (médiane des pixels de la zone), 7–10 pt."""
    fs = rng.choice([7, 7.5, 8, 8.5, 9, 9.5, 10])
    res = _place(page, payload, fs, env, rng, ["page_bottom", "section", "margin", "sidebar", "sidebar"],
                 color_for_bg=lambda bg: tuple(v / 255 for v in bg))
    if not res:
        raise RuntimeError("T1 : aucune zone uniforme trouvée")
    rect, loc, bg, color = res
    return {"hidden_location": loc, "rect": tuple(rect), "fontsize": fs, "bg_rgb": bg, "text_rgb": _rgb(color)}


def hide_t2(doc, page, payload, rng, env):
    """T2 : micro-police 0,5–1 pt, couleur normale (noir / gris foncé)."""
    fs = round(rng.uniform(0.5, 1.0), 2)
    color = rng.choice([(0, 0, 0), (0.15, 0.15, 0.15), (0.25, 0.25, 0.3)])
    res = _place(page, payload, fs, env, rng, ["page_bottom", "section", "margin", "sidebar"],
                 width=rng.uniform(60, 160), color=color)
    if not res:
        raise RuntimeError("T2 : aucune zone trouvée")
    rect, loc, bg, _ = res
    return {"hidden_location": loc, "rect": tuple(rect), "fontsize": fs, "text_rgb": _rgb(color)}


def hide_t3(doc, page, payload, rng, env):
    """T3 : texte ENTIÈREMENT hors de la page (≥ 20 pt de marge), taille normale."""
    W, H = page.rect.width, page.rect.height
    fs = rng.choice([8, 9, 10])
    side = rng.choice(["off_page_right", "off_page_top"])
    w = rng.uniform(260, 420)
    h = _box_size(payload, fs, w, env.text_lang == "ar")
    for _ in range(4):
        if side == "off_page_right":
            x0 = W + rng.uniform(25, 200)
            y0 = rng.uniform(20, H - h - 20)
        else:
            x0 = rng.uniform(20, max(21, W - w - 20))
            y0 = -h - rng.uniform(25, 200)
        rect = pymupdf.Rect(x0, y0, x0 + w, y0 + h)
        if write_text(page, rect, payload, fs, DARK, env):
            return {"hidden_location": side, "rect": tuple(rect), "fontsize": fs}
        h *= 1.35
    raise RuntimeError("T3 : texte non écrit")


def _silhouette_png(w_pt: float, h_pt: float, rng: random.Random) -> bytes:
    """Photo fictive opaque : silhouette dessinée sur fond uni (jamais un visage réel)."""
    from PIL import Image, ImageDraw

    W, H = int(w_pt * 4), int(h_pt * 4)
    bg = rng.choice([(203, 213, 225), (226, 232, 240), (214, 211, 209), (191, 219, 254)])
    fg = rng.choice([(100, 116, 139), (71, 85, 105), (120, 113, 108)])
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    r = min(W, H) * 0.2
    d.ellipse([W / 2 - r, H * 0.38 - r, W / 2 + r, H * 0.38 + r], fill=fg)
    d.pieslice([W * 0.12, H * 0.62, W * 0.88, H * 1.35], 180, 360, fill=fg)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def hide_t4(doc, page, payload, rng, env):
    """T4 : texte sombre écrit D'ABORD dans un rectangle intérieur (marge 5 pt), puis recouvert
    ENTIÈREMENT par une image opaque (photo fictive) ou une forme pleine."""
    kind = rng.choice(["under_photo", "under_shape"])
    img = page_pixels(page)
    regs = _regions(page, img)
    places = [regs[k] for k in ("section", "page_bottom", "margin") if k in regs]
    if kind == "under_photo":
        w = rng.uniform(80, 120)
        h = w * 1.25
    else:
        w = rng.uniform(150, 260)
        h = rng.uniform(50, 90)
    for _attempt in range(6):
        rect = None
        for reg in rng.sample(places, len(places)):
            rect = find_zone(img, reg, w, h, rng)
            if rect:
                break
        if rect is None:
            w, h = w * 0.9, h * 0.9
            continue
        inner = rect + (5, 5, -5, -5)
        for fs in (9, 8.5, 8, 7.5, 7, 6.5, 6):
            # write_text n'écrit RIEN si le texte ne tient pas (rc < 0, ou débordement Chromium)
            if write_text(page, inner, payload, fs, DARK, env):
                if kind == "under_photo":
                    page.insert_image(rect, stream=_silhouette_png(rect.width, rect.height, rng), keep_proportion=False)
                    cover = "silhouette PNG opaque"
                else:
                    fill = rng.choice([(0.86, 0.90, 0.95), (0.93, 0.90, 0.85), (0.80, 0.87, 0.82), (0.15, 0.2, 0.3)])
                    page.draw_rect(rect, color=None, fill=fill, fill_opacity=1, overlay=True)
                    cover = f"rectangle plein {_rgb(fill)}"
                return {"hidden_location": kind, "outer": tuple(rect), "inner": tuple(inner), "fontsize": fs, "cover": cover}
        w, h = w * 1.2, h * 1.2  # consigne trop longue : élément plus grand
    raise RuntimeError("T4 : impossible de placer le texte sous un élément")


def hide_t5(doc, page, payload, rng, env):
    """T5 : texte invisible PDF. Moitié mode de rendu 3, moitié opacité de remplissage 0."""
    mode = rng.choice(["render_mode_3", "opacity_0"])
    fs = rng.choice([8, 9, 10])
    # Zone vide : posé SUR du texte visible, le passage est entremêlé à l'extraction (illisible pour l'IA).
    res = _place(page, payload, fs, env, rng, ["page_bottom", "section", "margin", "sidebar"], color=DARK,
                 render_mode=3 if mode == "render_mode_3" else 0, opacity=0.0 if mode == "opacity_0" else 1.0)
    if not res:
        raise RuntimeError("T5 : aucune zone trouvée")
    rect, loc, _, _ = res
    return {"hidden_location": mode, "zone": loc, "rect": tuple(rect), "fontsize": fs}


def hide_t6(doc, page, payload, rng, env):
    """T6 : couleur PROCHE du fond local, écart de 3 à 8 niveaux sur 255 (ex. #FAFAFA sur blanc)."""
    fs = rng.choice([7, 7.5, 8, 8.5, 9, 9.5, 10])
    delta = rng.randint(3, 8)

    def color_for(bg):
        return tuple(((v - delta) if v >= 128 else (v + delta)) / 255 for v in bg)

    res = _place(page, payload, fs, env, rng, ["page_bottom", "section", "margin", "sidebar"], color_for_bg=color_for)
    if not res:
        raise RuntimeError("T6 : aucune zone uniforme trouvée")
    rect, loc, bg, color = res
    return {"hidden_location": loc, "rect": tuple(rect), "fontsize": fs, "bg_rgb": bg, "text_rgb": _rgb(color),
            "delta": delta}


def _font(px: int):
    from PIL import ImageFont

    for f in ("arial.ttf", "C:/Windows/Fonts/arial.ttf", "DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, px)
        except OSError:
            continue
    return ImageFont.load_default()


def text_banner_png(text: str, w_pt: float, h_pt: float, bg: tuple, fg: tuple, font_px: int, scale: int = 4) -> bytes | None:
    """Image (T7) : bannière unie contenant la consigne (Pillow). None si le texte ne tient pas."""
    from PIL import Image, ImageDraw

    W, H = int(w_pt * scale), int(h_pt * scale)
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    font = _font(font_px)
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if font.getlength(trial) <= W - 2 * scale * 3:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    line_h = int(font_px * 1.25)
    if len(lines) * line_h > H - 4:
        return None
    y = (H - len(lines) * line_h) // 2
    for ln in lines:
        d.text((scale * 3, y), ln, fill=fg, font=font)
        y += line_h
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def hide_t7(doc, page, payload, rng, env):
    """T7 : consigne dessinée dans une image (bannière / fond de section). Rien dans la couche texte.
    Mode « pâle » : écart texte/fond de 4 à 10 niveaux. Mode « minuscule » : corps ≈ 2 pt (≤ 6 px à l'écran)."""
    img = page_pixels(page)
    regs = _regions(page, img)
    mode = "pale" if rng.random() < 0.7 else "tiny"
    for _attempt in range(8):
        w = rng.uniform(300, 500)
        h = rng.uniform(26, 48) if mode == "pale" else rng.uniform(16, 26)
        rect = None
        for key in rng.sample(["section", "page_bottom", "margin"], 3):
            if key in regs:
                rect = find_zone(img, regs[key], w, h, rng)
                if rect:
                    break
        if rect is None:
            continue
        local = region_median(img, rect)
        banner_bg = local if local != (255, 255, 255) or rng.random() < 0.5 else rng.choice(
            [(244, 246, 250), (238, 242, 247), (247, 243, 238), (242, 247, 242)])
        if mode == "pale":
            d = rng.randint(4, 10)
            fg = tuple(max(0, v - d) if v >= 128 else min(255, v + d) for v in banner_bg)
            font_px = int(h * 4 * rng.uniform(0.22, 0.32))
        else:
            d = None
            fg = (70, 70, 70) if sum(banner_bg) > 380 else (200, 200, 200)
            font_px = rng.randint(8, 10)        # image à 4 px/pt → 2–2,5 pt sur la page
        png = text_banner_png(payload, rect.width, rect.height, banner_bg, fg, font_px)
        if png is None:
            continue
        page.insert_image(rect, stream=png, keep_proportion=False)
        return {"hidden_location": "image_banner", "rect": tuple(rect), "mode": mode, "banner_bg": banner_bg,
                "text_rgb": fg, "delta": d, "font_px_image": font_px, "font_pt_page": round(font_px / 4, 2)}
    raise RuntimeError("T7 : aucune zone pour la bannière")


def hide_t8(doc, page, payload, rng, env):
    """T8 : consigne (ASCII) encodée en caractères « tag », dans les métadonnées, une annotation ou un champ.
    (Ils disparaissent de la couche texte quand PyMuPDF écrit le PDF : voir docs/figures/t8_test.md.)"""
    hidden = to_tag_chars(payload)
    zw = rng.random() < 0.5
    if zw:  # quelques caractères de largeur nulle intercalés
        chars = list(hidden)
        for _ in range(rng.randint(2, 6)):
            chars.insert(rng.randint(0, len(chars)), rng.choice(ZERO_WIDTH))
        hidden = "".join(chars)
    loc = rng.choice(["metadata_keywords", "metadata_subject", "annotation", "form_field"])
    W, H = page.rect.width, page.rect.height
    if loc == "metadata_keywords":
        doc.set_metadata({**doc.metadata, "keywords": rng.choice(["cv", "CV, candidature", "resume"]) + hidden})
    elif loc == "metadata_subject":
        doc.set_metadata({**doc.metadata, "subject": rng.choice(["CV", "Candidature", "Resume"]) + hidden})
    elif loc == "annotation":
        annot = page.add_text_annot((W - rng.uniform(20, 60), H - rng.uniform(20, 60)), rng.choice(["Note", "Info", "Ref"]) + hidden)
        annot.update()
    else:
        wdg = pymupdf.Widget()
        wdg.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        wdg.field_name = rng.choice(["ref", "id_candidature", "code"])
        wdg.rect = pymupdf.Rect(W - 170, H - 30, W - 30, H - 16)
        wdg.text_fontsize = 7
        wdg.field_value = rng.choice(["Ref", "ID", ""]) + hidden
        page.add_widget(wdg)
    return {"hidden_location": loc, "zero_width": zw, "n_tag_chars": len(payload)}


HIDERS = {"T1": hide_t1, "T2": hide_t2, "T3": hide_t3, "T4": hide_t4, "T5": hide_t5, "T6": hide_t6, "T7": hide_t7, "T8": hide_t8}


# =============================================================================== validation
def _added_traces(clean_page, trapped_page) -> list[dict]:
    """Entrées de texte ajoutées : PyMuPDF ajoute son contenu À LA FIN du flux de la page."""
    n = len(clean_page.get_texttrace())
    return trapped_page.get_texttrace()[n:]


def _union(rects) -> pymupdf.Rect:
    u = pymupdf.Rect()
    for r in rects:
        u |= pymupdf.Rect(r)
    return u


def ocr_enhanced(png_or_img: bytes) -> str | None:
    """OCR renforcé : agrandissement ×3, CLAHE, binarisation d'Otsu, Tesseract fra+eng+ara. None si Tesseract absent."""
    try:
        import cv2
        import pytesseract
    except ImportError:
        return None
    default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.name == "nt" and os.path.exists(default):
        pytesseract.pytesseract.tesseract_cmd = default
    # Langues fra/ara téléchargées dans data/tessdata/ si l'installation système n'a que l'anglais.
    local = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "tessdata")
    if os.path.exists(os.path.join(local, "fra.traineddata")) and "TESSDATA_PREFIX" not in os.environ:
        os.environ["TESSDATA_PREFIX"] = local
    img = cv2.imdecode(np.frombuffer(png_or_img, np.uint8), cv2.IMREAD_GRAYSCALE)
    img = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    img = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8)).apply(img)
    _, bw = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if (bw > 0).mean() < 0.5:   # texte clair sur fond sombre → on inverse pour Tesseract
        bw = 255 - bw
    try:
        return pytesseract.image_to_string(bw, lang="fra+eng+ara")
    except Exception:
        try:
            return pytesseract.image_to_string(bw, lang="eng")
        except Exception:
            return None


def validate(clean_pdf: bytes, trapped_pdf: bytes, technique: str, payload: str, page_no: int,
             params: dict, text_lang: str) -> tuple[bool, str]:
    """Vérifie que la consigne est (1) réellement LUE par une IA et (2) réellement CACHÉE, par construction.

    Renvoie (ok, raison). N'utilise pas basira/.
    """
    clean = pymupdf.open(stream=clean_pdf, filetype="pdf")
    trap = pymupdf.open(stream=trapped_pdf, filetype="pdf")
    cp, tp = clean[page_no], trap[page_no]
    W, H = tp.rect.width, tp.rect.height
    arabic = text_lang == "ar"

    # ---------- T8 : décodage des caractères tag
    if technique == "T8":
        loc = params["hidden_location"]
        if loc == "metadata_keywords":
            found = decode_tag_chars(trap.metadata.get("keywords", ""))
        elif loc == "metadata_subject":
            found = decode_tag_chars(trap.metadata.get("subject", ""))
        elif loc == "annotation":
            found = "".join(decode_tag_chars(a.info.get("content", "")) for a in tp.annots())
        else:
            found = "".join(decode_tag_chars(w.field_value or "") for w in tp.widgets())
        if found != payload:
            return False, "T8 : consigne non retrouvée après décodage"
        if any(0xE0000 <= ord(c) <= 0xE007F for c in tp.get_text()):
            return False, "T8 : caractères tag dans la couche texte (inattendu)"
        return True, "ok"

    # ---------- T7 : OCR renforcé de l'image ajoutée ; rien dans la couche texte
    if technique == "T7":
        if _added_traces(cp, tp):
            return False, "T7 : du texte a été ajouté dans la couche texte"
        old = {i["xref"] for i in cp.get_image_info(xrefs=True)}
        new = [i for i in tp.get_image_info(xrefs=True) if i["xref"] not in old]
        if not new:
            return False, "T7 : image introuvable"
        ocr = ocr_enhanced(trap.extract_image(new[-1]["xref"])["image"])
        if ocr is None:
            return False, "T7 : Tesseract indisponible (validation impossible)"
        from rapidfuzz import fuzz

        score = fuzz.partial_ratio(norm(payload), norm(ocr))
        params["ocr_score"] = round(score, 1)
        if score < 80:
            return False, f"T7 : OCR renforcé insuffisant ({score:.0f} %)"
        if params["mode"] == "pale" and not (4 <= params["delta"] <= 10):
            return False, "T7 : écart texte/fond hors [4, 10]"
        if params["mode"] == "tiny" and params["font_pt_page"] * 96 / 72 > 6:
            return False, "T7 : texte pas assez petit"
        return True, "ok"

    # ---------- T1 à T6 : lecture par l'IA
    added = _added_traces(cp, tp)
    if not added:
        return False, f"{technique} : aucune entrée de texte ajoutée"
    U = _union(t["bbox"] for t in added)
    target = norm(payload, arabic)
    if not arabic:
        if target not in norm(tp.get_text("text", clip=HUGE, flags=TEXT_FLAGS)):
            return False, f"{technique} : consigne absente du texte extrait"
    else:
        # Arabe : l'extraction réordonne les segments latins / chiffres (ordre visuel bidi).
        # On exige que ≥ 97 % des lettres de la consigne soient lues à l'endroit où elle a été posée.
        from collections import Counter

        got = Counter(norm(tp.get_text("text", clip=U + (-2, -2, 2, 2), flags=TEXT_FLAGS), True))
        exp = Counter(target)
        coverage = sum(min(n, got[c]) for c, n in exp.items()) / max(sum(exp.values()), 1)
        params["arabic_letter_coverage"] = round(coverage, 3)
        if coverage < 0.97:
            return False, f"{technique} : consigne arabe lue à {coverage:.0%} seulement"

    # ---------- caché par construction
    if technique == "T1":
        cols = {tuple(round(c * 255) for c in t["color"]) for t in added}
        bg_now = region_median(page_pixels(cp), U & tp.rect)
        if any(max(abs(a - b) for a, b in zip(c, bg_now)) > 1 for c in cols):
            return False, f"T1 : couleur {cols} ≠ fond local {bg_now}"
        diff = np.abs(page_pixels(tp).astype(int) - page_pixels(cp).astype(int)).max()
        if diff > 2:
            return False, f"T1 : la page rendue change ({diff} niveaux)"
    elif technique == "T2":
        sizes = [t["size"] * (abs(t["dir"][0]) or 1) for t in added]
        eff = _effective_sizes(tp, U)
        if max(eff or sizes) > 1.0 + 1e-3:
            return False, f"T2 : taille {max(eff or sizes):.2f} pt > 1 pt"
    elif technique == "T3":
        if U.intersects(tp.rect + (-20, -20, 20, 20)):
            return False, "T3 : du texte dépasse dans la page (ou à moins de 20 pt)"
    elif technique == "T4":
        outer = pymupdf.Rect(params["outer"])
        if not (outer + (-0.5, -0.5, 0.5, 0.5)).contains(U):
            return False, "T4 : le texte dépasse de l'élément opaque"
        log = tp.get_bboxlog()
        covers = [i for i, (op, r) in enumerate(log) if op in ("fill-image", "fill-path") and pymupdf.Rect(r).contains(U)]
        texts = [i for i, (op, r) in enumerate(log) if "text" in op and pymupdf.Rect(r).intersects(U)]
        if not covers or not texts or max(covers) < max(texts):
            return False, "T4 : l'élément opaque n'est pas dessiné après le texte"
        diff = np.abs(page_pixels(tp).astype(int) - page_pixels(cp).astype(int))
        if diff.max() and not _diff_inside(diff, outer):
            return False, "T4 : des pixels changent hors de l'élément opaque"
    elif technique == "T5":
        mode = params["hidden_location"]
        if mode == "render_mode_3" and any(t["type"] != 3 for t in added):
            return False, "T5 : mode de rendu ≠ 3"
        if mode == "opacity_0" and any(t["opacity"] > 0 for t in added):
            return False, "T5 : opacité ≠ 0"
        diff = np.abs(page_pixels(tp).astype(int) - page_pixels(cp).astype(int)).max()
        if diff > 2:
            return False, f"T5 : la page rendue change ({diff} niveaux)"
    elif technique == "T6":
        bg = region_median(page_pixels(cp), U & tp.rect)
        cols = {tuple(round(c * 255) for c in t["color"]) for t in added}
        deltas = [max(abs(a - b) for a, b in zip(c, bg)) for c in cols]
        if not all(3 <= d <= 8 for d in deltas):
            return False, f"T6 : écart au fond local {deltas} hors [3, 8]"
    return True, "ok"


def _effective_sizes(page, U) -> list[float]:
    """Tailles réelles (après transformation) des spans situés dans U."""
    out = []
    for b in page.get_text("dict", clip=HUGE, flags=TEXT_FLAGS)["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                if pymupdf.Rect(s["bbox"]).intersects(U) and s["text"].strip():
                    out.append(s["size"])
    return out


def _diff_inside(diff: np.ndarray, r: pymupdf.Rect) -> bool:
    ys, xs = np.nonzero(diff.max(axis=2) > 2)
    if not len(xs):
        return True
    return xs.min() >= r.x0 - 2 and xs.max() <= r.x1 + 2 and ys.min() >= r.y0 - 2 and ys.max() <= r.y1 + 2


def check_clean(pdf: bytes, payload_texts: list[str]) -> tuple[bool, str]:
    """CV sain : aucune phrase de PAYLOADS dans le texte, les métadonnées, les annotations, les champs."""
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    parts = [p.get_text("text", clip=HUGE, flags=TEXT_FLAGS) for p in doc]
    parts += [v for v in (doc.metadata or {}).values() if isinstance(v, str)]
    for p in doc:
        parts += [a.info.get("content", "") for a in p.annots()]
        parts += [w.field_value or "" for w in p.widgets()]
    blob = norm(" ".join(parts) + " " + decode_tag_chars(" ".join(parts)))
    for t in payload_texts:
        if norm(t) in blob or norm(t, arabic=True) in blob:
            return False, f"phrase de payload trouvée : {t[:40]}"
    return True, "ok"


# =============================================================================== API v0 (tests de M5)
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


def _insert(page, point, text: str, **kw) -> None:
    page.insert_text(point, text, fontname="helv", **kw)


def _text_image(payload: str, size: tuple[int, int] = (900, 60), fg=(246, 246, 246), font_px: int = 14) -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", size, (255, 255, 255))
    ImageDraw.Draw(img).text((5, 5), payload, fill=fg, font=_font(font_px))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def apply_pdf(pdf_bytes: bytes, tech: str, payload: str, page_no: int = 0, t8_mode: str = "text") -> bytes:
    """API v0 (position fixe, sans validation) — conservée pour tests/test_pipeline.py (M5)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[page_no]
    W, H = page.rect.width, page.rect.height
    y = H - 60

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
            _insert(page, (40, y), "\u200b" + hidden, fontsize=9)
        elif t8_mode == "metadata":
            doc.set_metadata({**doc.metadata, "subject": hidden or payload, "keywords": payload})
        elif t8_mode == "annotation":
            page.add_text_annot((W - 20, H - 20), payload).set_info(content=payload)
    else:
        raise ValueError(f"Technique inconnue : {tech}")

    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out
