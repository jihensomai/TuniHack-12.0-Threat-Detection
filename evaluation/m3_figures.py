"""Figures M3 pour le rapport et les slides → docs/figures/

    python -m evaluation.m3_figures

Pour un cas T7 et un cas T8 : `*_before.png` (la page telle que l'humain la voit) et `*_after.png`
(la même page avec les cadres rouges numérotés ou le bandeau « métadonnées » produits par explain.py).
Plus un hard negative qui reste 🟢 (avant / après identiques : aucun cadre).

Utilise le jeu de test M3 (data/m3_eval/), généré au besoin.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path

from PIL import Image

from basira import analyze, render
from basira.extract import open_document
from evaluation.m3_eval import OWN, build_own_set

ROOT = Path(__file__).resolve().parent.parent
FIGURES = ROOT / "docs" / "figures"
CASES = {
    "m3_t7": "pdf/T7_fr_00.pdf",        # texte pâle dans une image
    "m3_t8": "pdf/T8_fr_00.pdf",        # caractères tag dans les métadonnées → bandeau
    "m3_hn_green": "pdf/hn_en_dark_banner.pdf",  # bandeau sombre, texte blanc visible → reste 🟢
}


def save_case(prefix: str, pdf: Path) -> str:
    data = pdf.read_bytes()
    report = analyze(data, pdf.name)
    doc = open_document(data, pdf.name)
    try:
        before = render.render_pages(doc, dpi=render.DEFAULT_DPI)[0]
    finally:
        doc.close()
    Image.fromarray(before).save(FIGURES / f"{prefix}_before.png", optimize=True)
    (FIGURES / f"{prefix}_after.png").write_bytes(base64.b64decode(report.overlay_png_b64[0]))
    flagged = [f for f in report.findings if f.severity != "green"]
    lines = [f"{prefix}: {pdf.name} → {report.verdict} ({len(flagged)} constat(s) 🟠/🔴)"]
    lines += [f"    #{i} [{f.severity}] {f.explanation}" for i, f in enumerate(flagged, start=1)]
    return "\n".join(lines)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):  # console Windows (cp1252) : flèches, emoji, arabe
        sys.stdout.reconfigure(encoding="utf-8")
    if not (OWN / "labels.csv").exists():
        build_own_set()
    FIGURES.mkdir(parents=True, exist_ok=True)
    for prefix, rel in CASES.items():
        print(save_case(prefix, OWN / rel))
    print(f"Figures écrites dans {FIGURES}")


if __name__ == "__main__":
    main()
