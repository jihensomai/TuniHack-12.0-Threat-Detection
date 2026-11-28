"""Rendu des pages en images : ce qu'affiche un lecteur PDF à un humain. Propriétaire : M2."""
from __future__ import annotations

import fitz
import numpy as np

DEFAULT_DPI = 120  # 110–150 selon l'architecture


def render_pages(doc: fitz.Document, dpi: int = DEFAULT_DPI) -> list[np.ndarray]:
    """Renvoie une image RVB (H, W, 3) uint8 par page, annotations comprises."""
    pages = []
    for page in doc:
        pix = page.get_pixmap(dpi=dpi, alpha=False, annots=True)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        pages.append(img[:, :, :3].copy())
    return pages


def pt_to_px(value: float, dpi: int = DEFAULT_DPI) -> float:
    return value * dpi / 72.0
