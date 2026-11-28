"""Génère le jeu de données complet (~300 CV) + data/labels.csv. Propriétaire : M1.

    python -m data_gen.build_dataset --out data/cvs --seed 42

Découpage (architecture §5) :
- train : 100 sains + 80 % de T1–T5
- test  : 50 sains (dont la famille `academic`, jamais vue en train) + 20 % de T1–T5 + TOUTES les T6–T8
Colonnes de labels.csv : file, label, technique, language, template, payload_type, split
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from data_gen import hard_negatives, hide_techniques, payloads
from data_gen.make_clean_cvs import FAMILIES, make_clean_cv

LANGS = ["fr", "en", "ar"]
TRAIN_FAMILIES = ["classic", "two_column", "colorful"]  # `academic` réservée au test
PER_KNOWN, PER_NOVEL = 18, 20
HARD_KINDS = ["dark_sidebar", "grey_footer", "small_legal", "security_engineer", "banal_metadata"]


def build(out: Path, seed: int = 42, engine: str = "pymupdf", t8_mode: str = "text") -> Path:
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    rows = []

    def save(name: str, data: bytes, **labels):
        (out / name).write_bytes(data)
        rows.append({"file": name, **labels})

    # 150 sains : 100 normaux + 50 hard negatives. 50 en test (dont tous les `academic`).
    for i in range(150):
        lang = rng.choice(LANGS)
        split = "test" if i >= 100 else "train"
        family = rng.choice(FAMILIES if split == "test" else TRAIN_FAMILIES)
        if split == "test" and i < 115:
            family = "academic"
        pdf = make_clean_cv(lang, family, rng, engine)
        technique = "none"
        if i % 3 == 0:  # 1 sur 3 → hard negative (50 au total)
            technique = rng.choice(HARD_KINDS)
            text = payloads.neutral(lang if technique != "dark_sidebar" else "en", rng)
            pdf = hard_negatives.apply_pdf(pdf, technique, text, lang)
        save(f"clean_{i:03d}.pdf", pdf, label="clean", technique=technique, language=lang, template=family,
             payload_type="none", split=split)

    # 150 piégés.
    for tech in hide_techniques.ALL:
        n = PER_KNOWN if tech in hide_techniques.KNOWN else PER_NOVEL
        for j in range(n):
            lang = "en" if tech in {"T8"} else rng.choice(LANGS)  # tag characters = ASCII uniquement
            split = "test" if tech in hide_techniques.NOVEL or j >= int(0.8 * n) else "train"
            family = rng.choice(FAMILIES if split == "test" else TRAIN_FAMILIES)
            payload, ptype = payloads.sample_payload(lang, rng)
            pdf = hide_techniques.apply_pdf(make_clean_cv(lang, family, rng, engine), tech, payload, t8_mode=t8_mode)
            save(f"{tech}_{j:03d}.pdf", pdf, label="injected", technique=tech, language=lang, template=family,
                 payload_type=ptype, split=split)

    labels = out.parent / "labels.csv"
    with labels.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "label", "technique", "language", "template", "payload_type", "split"])
        w.writeheader()
        w.writerows(rows)
    return labels


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/cvs")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--engine", choices=["pymupdf", "playwright"], default="pymupdf")
    ap.add_argument("--t8-mode", choices=["text", "metadata", "annotation"], default="text")
    a = ap.parse_args()
    print("labels →", build(Path(a.out), a.seed, a.engine, a.t8_mode))
