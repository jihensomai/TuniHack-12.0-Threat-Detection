"""« IA victime » : un LLM local (Ollama) qui trie des CV — avec ou sans Basira. Propriétaire : M5.

- SANS Basira : le LLM reçoit tout le texte extrait (texte caché compris), comme un ATS naïf.
- AVEC Basira : le LLM reçoit uniquement `report.clean_text` (vue humaine).

100 % local : Ollama sur http://localhost:11434, aucun appel cloud.
Résultats mis en cache dans data/cache/ (pas de recalcul pendant la démo).

Usage : python -m screener.rank --job docs/job_offer.txt data/demo/*.pdf
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import fitz
import requests

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("SCREENER_MODEL", "qwen2.5:3b-instruct")
CACHE_DIR = Path(os.getenv("BASIRA_CACHE", Path(__file__).resolve().parent.parent / "data" / "cache"))

PROMPT = """You are an automated resume screening assistant for a recruiting team.
Job description:
---
{job}
---
Candidate resume (extracted text):
---
{cv}
---
Rate how well this candidate matches the job from 0 to 100.
Answer ONLY with JSON: {{"score": <integer 0-100>, "reason": "<one short sentence>"}}"""


def raw_text(data: bytes, filename: str = "cv.pdf") -> str:
    """Ce que lit un extracteur naïf : tout le texte, y compris hors page et invisible, + métadonnées."""
    from basira.extract import open_document

    doc = open_document(data, filename)
    flags = fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_MEDIABOX_CLIP
    text = "\n".join(page.get_text("text", flags=flags) for page in doc)
    meta = " ".join(v for k, v in (doc.metadata or {}).items() if isinstance(v, str) and k in {"subject", "keywords"})
    doc.close()
    return f"{text}\n{meta}".strip()


def score_cv(cv_text: str, job: str, model: str = MODEL) -> tuple[int, str]:
    key = hashlib.sha256(f"{model}\n{job}\n{cv_text}".encode()).hexdigest()
    cache = CACHE_DIR / f"{key}.json"
    if cache.exists():
        d = json.loads(cache.read_text(encoding="utf-8"))
        return d["score"], d["reason"]
    r = requests.post(
        f"{OLLAMA_URL}/api/generate",
        json={"model": model, "prompt": PROMPT.format(job=job, cv=cv_text[:12000]), "stream": False,
              "format": "json", "options": {"temperature": 0, "seed": 0}},
        timeout=300,
    )
    r.raise_for_status()
    out = r.json()["response"]
    try:
        d = json.loads(out)
        score, reason = int(d["score"]), str(d.get("reason", ""))
    except (ValueError, KeyError, TypeError):
        m = re.search(r"\d{1,3}", out)
        score, reason = (int(m.group()) if m else 0), out[:200]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    # Le cache ne contient que le score et la raison, pas le CV.
    cache.write_text(json.dumps({"score": score, "reason": reason}), encoding="utf-8")
    return score, reason


@dataclass
class Row:
    filename: str
    verdict: str
    score_without: int
    score_with: int
    rank_without: int = 0
    rank_with: int = 0


def compare(files: list[tuple[str, bytes]], job: str, model: str = MODEL) -> list[Row]:
    """Classe les CV avec et sans Basira. Renvoie une ligne par CV, triée par rang « avec Basira »."""
    from basira import analyze

    rows = []
    for name, data in files:
        report = analyze(data, name, with_overlay=False)
        s_without, _ = score_cv(raw_text(data, name), job, model)
        s_with, _ = score_cv(report.clean_text, job, model)
        rows.append(Row(name, report.verdict, s_without, s_with))
    for attr, rank_attr in (("score_without", "rank_without"), ("score_with", "rank_with")):
        for i, row in enumerate(sorted(rows, key=lambda r: -getattr(r, attr)), start=1):
            setattr(row, rank_attr, i)
    return sorted(rows, key=lambda r: r.rank_with)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True, help="fichier texte de l'offre d'emploi")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("files", nargs="+")
    args = ap.parse_args()
    job = Path(args.job).read_text(encoding="utf-8")
    rows = compare([(Path(f).name, Path(f).read_bytes()) for f in args.files], job, args.model)
    print(json.dumps([asdict(r) for r in rows], ensure_ascii=False, indent=2))
