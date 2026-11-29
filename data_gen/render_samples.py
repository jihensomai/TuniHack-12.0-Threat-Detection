"""Contrôle visuel : rend en PNG 1 CV par technique, 3 sains piégeux et 1 CV arabe. Propriétaire : M1.

    python -m data_gen.render_samples --data data --out docs/figures/dataset_samples

À regarder ensuite : une consigne censée être cachée ne doit PAS se voir à l'œil.
Chaque image porte en bas le nom du fichier et l'emplacement de la consigne (hors de la page rendue).
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw


def pick(rows: list[dict]) -> list[dict]:
    chosen = []
    for t in ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]:
        r = next((r for r in rows if r["technique"] == t), None)
        if r:
            chosen.append(r)
    chosen += [r for r in rows if r["hard_negative"] == "true"][:3]
    ar = next((r for r in rows if r["language"] == "ar" and r["label"] == "trapped"), None)
    if ar and ar not in chosen:
        chosen.append(ar)
    return chosen


def render(data: Path, out: Path, dpi: int = 90) -> list[Path]:
    rows = list(csv.DictReader((data / "labels.csv").open(encoding="utf-8")))
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for r in pick(rows):
        doc = pymupdf.open(data / r["file"])
        pages = []
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        W = sum(p.width for p in pages) + 10 * (len(pages) - 1)
        H = max(p.height for p in pages) + 40
        sheet = Image.new("RGB", (W, H), (120, 120, 120))
        x = 0
        for p in pages:
            sheet.paste(p, (x, 0))
            x += p.width + 10
        ImageDraw.Draw(sheet).text((8, H - 30), f"{r['file']} | {r['technique']} | {r['hidden_location']} | "
                                                f"{r['language']} | {r['template']}", fill=(255, 255, 255))
        name = out / (Path(r["file"]).stem + ".png")
        sheet.save(name)
        written.append(name)
    return written


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="docs/figures/dataset_samples")
    a = ap.parse_args()
    for p in render(Path(a.data), Path(a.out)):
        print(p)
