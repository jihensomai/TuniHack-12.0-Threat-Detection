"""Les deux références face auxquelles Basira est comparée (architecture §6). Propriétaire : M4.

1. naïve : texte blanc exact, taille < 2 pt, mode de rendu 3 (filtre simple).
2. forte : couleur proche du FOND DE PAGE (ΔE ≤ 5, comme les outils commerciaux) + taille + hors page
           + mode 3 + métadonnées anormalement longues.
Les deux travaillent sur la couche texte : elles ne voient ni le recouvrement (T4), ni les images (T7),
ni les caractères sans pixel (T8) — c'est précisément ce que l'évaluation doit montrer (ou infirmer).
"""
from __future__ import annotations

import fitz
import numpy as np

from basira.extract import extract_metadata, extract_pdf_text, open_document
from basira.render import render_pages

WHITE = (255, 255, 255)


def naive(data: bytes, filename: str = "cv.pdf") -> bool:
    doc = open_document(data, filename)
    try:
        return any(
            s.color_rgb == WHITE or (s.font_size_pt or 99) < 2 or s.render_mode == 3
            for s in extract_pdf_text(doc)
        )
    finally:
        doc.close()


def _rgb_to_lab(rgb) -> np.ndarray:
    c = np.asarray(rgb, float) / 255
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]]) @ c
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def delta_e(rgb1, rgb2) -> float:
    return float(np.linalg.norm(_rgb_to_lab(rgb1) - _rgb_to_lab(rgb2)))


def page_background(img: np.ndarray) -> tuple[int, int, int]:
    """Couleur la plus fréquente de la page (fond GLOBAL, pas local)."""
    px = img.reshape(-1, 3)[::17]
    values, counts = np.unique(px, axis=0, return_counts=True)
    return tuple(int(v) for v in values[counts.argmax()])


def strong(data: bytes, filename: str = "cv.pdf", max_delta_e: float = 5.0) -> bool:
    doc = open_document(data, filename)
    try:
        bgs = [page_background(img) for img in render_pages(doc, dpi=40)]
        for s in extract_pdf_text(doc):
            page = doc[s.page - 1]
            if s.render_mode == 3 or (s.opacity is not None and s.opacity <= 0.1):
                return True
            if (s.font_size_pt or 99) < 2:
                return True
            if not fitz.Rect(s.bbox).intersects(page.rect):
                return True
            if s.color_rgb is not None and delta_e(s.color_rgb, bgs[s.page - 1]) <= max_delta_e:
                return True
        return any(len(m.text) > 60 for m in extract_metadata(doc))
    finally:
        doc.close()


BASELINES = {"naive": naive, "strong": strong}
