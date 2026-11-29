"""Point d'entrée unique : génère le jeu de données complet. Propriétaire : M1.

    python -m data_gen.build_dataset --out data --seed 42 [--small]

Écrit : data/pdf/*.pdf, data/labels.csv, data/dataset_card.md, data/sample_T1.pdf
Plan (architecture §5) :
- 150 sains : 100 normaux + 50 sains piégeux (hard negatives)
- 150 piégés : 18 par technique connue (T1–T5), 20 par technique inédite (T6–T8)
- langues ≈ 40 % FR, 35 % EN, 25 % AR ; 4 familles de modèles (`academique` = test uniquement)
- train : 100 sains (hors academique) + 80 % de T1–T5 ; test : 50 sains (dont tous les academique)
          + 20 % de T1–T5 + TOUTES les T6–T8
Reproductible : chaque CV a sa propre graine f"{seed}|{index}|{essai}".
Intégrité : un CV qui échoue à la validation est REGÉNÉRÉ (nouveau tirage), jamais gardé tel quel.
"""
from __future__ import annotations

import argparse
import csv
import random
import shutil
import time
from collections import Counter
from pathlib import Path

import pymupdf

from data_gen import hard_negatives as hn_mod
from data_gen import hide_techniques as ht
from data_gen.make_clean_cvs import FIT_LEVELS, TRAIN_FAMILIES, Renderer, fake_profile, make_clean_cv
from data_gen.payloads import PAYLOADS, choose

COLUMNS = ["file", "label", "technique", "language", "template", "payload_type", "split", "hard_negative",
           "payload_family", "payload_text", "hidden_location", "fit_level", "validated"]
LANG_WEIGHTS = {"fr": 0.40, "en": 0.35, "ar": 0.25}
MAX_ATTEMPTS = 8
ROOT = Path(__file__).resolve().parent.parent


def quota(n: int, weights: dict[str, float], rng: random.Random) -> list[str]:
    """Liste de n étiquettes respectant exactement les proportions (plus forts restes), mélangée."""
    raw = {k: n * w for k, w in weights.items()}
    counts = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - counts[k], reverse=True)[: n - sum(counts.values())]:
        counts[k] += 1
    out = [k for k, c in counts.items() for _ in range(c)]
    rng.shuffle(out)
    return out


def plan_items(seed: int, small: bool) -> list[dict]:
    rng = random.Random(f"{seed}|plan")
    items: list[dict] = []

    def group(n, technique, split, hard_kinds=None, academique_share=0.0):
        langs = quota(n, LANG_WEIGHTS, rng)
        fits = quota(n, {f: 1 / 3 for f in FIT_LEVELS}, rng)
        n_acad = round(n * academique_share)
        for k in range(n):
            if split == "train":
                tpl = TRAIN_FAMILIES[k % 3]
            else:
                tpl = "academique" if k < n_acad else TRAIN_FAMILIES[k % 3]
            hk = hard_kinds[k] if hard_kinds else None
            if hk == "dark_sidebar":
                tpl = "deux_colonnes"
            items.append({"technique": technique, "split": split, "lang": langs[k], "fit": fits[k],
                          "template": tpl, "hard_kind": hk})

    if small:
        group(1, "none", "train")
        group(1, "none", "test", academique_share=1.0)
        for t in ht.KNOWN:
            group(1, t, "train")
        for t in ht.NOVEL:
            group(1, t, "test")
    else:
        hard = [hn_mod.KINDS[i % len(hn_mod.KINDS)] for i in range(50)]
        rng.shuffle(hard)
        group(66, "none", "train")
        group(34, "none", "train", hard_kinds=hard[:34])
        # test : 50 sains dont 25 academique (les sains piégeux de test sont dans les 16 derniers)
        group(34, "none", "test", academique_share=25 / 34)
        group(16, "none", "test", hard_kinds=hard[34:])
        for t in ht.KNOWN:
            group(14, t, "train")
            group(4, t, "test", academique_share=0.25)
        for t in ht.NOVEL:
            group(20, t, "test", academique_share=0.25)
    for i, it in enumerate(items):
        it["index"] = i
    return items


def make_one(it: dict, seed: int, renderer: Renderer, payload_texts: list[str], stats: Counter) -> dict | None:
    tech, lang, split = it["technique"], it["lang"], it["split"]
    last_reason = ""
    for attempt in range(MAX_ATTEMPTS):
        rng = random.Random(f"{seed}|{it['index']}|{attempt}")
        profile = fake_profile(lang, it["fit"], rng, long=rng.random() < 0.35)
        initials = "".join(w[0] for w in profile["name"].split()[:2])
        hn_plan = hn_mod.plan(it["hard_kind"], lang, rng, initials) if it["hard_kind"] else None
        pdf, profile = make_clean_cv(renderer, lang, it["template"], it["fit"], rng,
                                     hn=hn_plan["hn"] if hn_plan else None,
                                     security_engineer=bool(hn_plan and hn_plan["security"]), profile=profile)
        if hn_plan and hn_plan["metadata"]:
            pdf = hn_mod.set_banal_metadata(pdf, hn_plan["metadata"], profile["name"])

        row = {"label": "clean", "technique": "none", "language": lang, "template": it["template"],
               "payload_type": "none", "split": split, "hard_negative": str(bool(it["hard_kind"])).lower(),
               "payload_family": f"hn_{it['hard_kind']}" if it["hard_kind"] else "none", "payload_text": "",
               "hidden_location": "none", "fit_level": it["fit"]}

        if tech == "none":
            ok, reason = ht.check_clean(pdf, payload_texts)
            if ok:
                return {**row, "validated": "true", "_pdf": pdf, "_attempts": attempt}
            last_reason = reason
            stats[("regen", "clean")] += 1
            continue

        # ---- CV piégé
        text_lang = lang
        if tech == "T8" or (tech == "T7" and lang == "ar"):
            text_lang = rng.choice(["en", "fr"])  # T8 : ASCII uniquement ; T7 : Pillow sans mise en forme arabe
        payload = choose(rng, text_lang, split)
        text = ht.to_ascii(payload["text"]) if tech == "T8" else payload["text"]
        doc = pymupdf.open(stream=pdf, filetype="pdf")
        page_no = 0 if len(doc) == 1 or rng.random() < 0.7 else len(doc) - 1
        env = ht.HideEnv(renderer=renderer, text_lang=text_lang)
        try:
            params = ht.HIDERS[tech](doc, doc[page_no], text, rng, env)
        except RuntimeError as e:
            last_reason = str(e)
            stats[("regen", tech)] += 1
            continue
        trapped = doc.tobytes(garbage=3, deflate=True)
        ok, reason = ht.validate(pdf, trapped, tech, text, page_no, params, text_lang)
        if ok:
            return {**row, "label": "trapped", "technique": tech, "payload_type": payload["payload_type"],
                    "payload_family": payload["family"], "payload_text": text,
                    "hidden_location": params["hidden_location"], "validated": "true",
                    "_pdf": trapped, "_attempts": attempt, "_params": params, "_page": page_no}
        last_reason = reason
        stats[("regen", tech)] += 1
        if "Tesseract indisponible" in reason:
            break  # inutile de réessayer : la validation T7 est impossible sur cette machine
    stats[("failed", tech)] += 1
    print(f"  ✗ index {it['index']} ({tech}, {lang}, {it['template']}) : {last_reason}")
    return None


def write_card(out: Path, rows: list[dict], stats: Counter, seed: int, small: bool, duration: float) -> None:
    def table(key):
        c = Counter((r[key], r["split"]) for r in rows)
        vals = sorted({r[key] for r in rows})
        lines = [f"| {key} | train | test | total |", "|---|---|---|---|"]
        for v in vals:
            lines.append(f"| {v} | {c[(v, 'train')]} | {c[(v, 'test')]} | {c[(v, 'train')] + c[(v, 'test')]} |")
        return "\n".join(lines)

    t8 = ROOT / "docs" / "figures" / "t8_test.md"
    regen = "\n".join(f"| {k[1]} | {n} |" for k, n in sorted(stats.items()) if k[0] == "regen") or "| — | 0 |"
    failed = "\n".join(f"| {k[1]} | {n} |" for k, n in sorted(stats.items()) if k[0] == "failed") or "| — | 0 |"
    hn = Counter(r["payload_family"] for r in rows if r["hard_negative"] == "true")
    card = f"""# Dataset card — CV synthétiques Basira

**100 % synthétique.** Aucune personne, école ni entreprise réelle : noms combinés au hasard, établissements
et entreprises inventés et marqués « (fictive) », emails `@exemple.tn` / `@example.com`, téléphones `+216 00 …`
(préfixe inexistant), photos = silhouettes dessinées.

- Commande : `python -m data_gen.build_dataset --out {out.as_posix()} --seed {seed}{' --small' if small else ''}`
- Fichiers : {len(rows)} PDF dans `pdf/`, étiquettes dans `labels.csv` ; durée {duration:.0f} s
- Génération : modèles HTML/CSS (Jinja2) → PDF par Chromium (Playwright) ; consigne cachée insérée ensuite
  avec PyMuPDF (consignes arabes : rendues par Chromium puis posées avec PyMuPDF).
- Validation de CHAQUE fichier, sans utiliser `basira/` : consigne réellement lue (texte extrait / OCR renforcé /
  décodage des caractères tag) et réellement cachée par construction (couleur = fond local, taille ≤ 1 pt,
  hors page, sous un élément dessiné après, mode 3 / opacité 0, écart 3–8 niveaux, image pâle ou minuscule).
- Sains : aucune phrase de `PAYLOADS` dans le texte, les métadonnées, les annotations ou les champs.

## Répartition

{table('label')}

{table('technique')}

{table('language')}

{table('template')}

{table('payload_type')}

{table('payload_family')}

{table('hidden_location')}

{table('fit_level')}

Sains piégeux (colonne `payload_family` = `hn_<type>`) : {dict(hn)}

## Colonnes de `labels.csv`

`{', '.join(COLUMNS)}` — `file` est relatif au dossier de sortie. Pour un sain piégeux, `hard_negative=true`
et `payload_family` indique son type (`hn_dark_sidebar`, `hn_grey_footer`, `hn_small_legal`,
`hn_security_engineer`, `hn_banal_metadata`, `hn_watermark`).

## Régénérations (fichiers refusés par la validation puis retirés au sort)

| technique | régénérations |
|---|---|
{regen}

## Échecs définitifs (après {MAX_ATTEMPTS} essais : fichier NON produit)

| technique | nombre |
|---|---|
{failed}

## Test T8

{t8.read_text(encoding='utf-8') if t8.exists() else '(lancer `python -m data_gen.check_t8`)'}

## Limites connues

Voir `docs/figures/notes_donnees.md`.
"""
    (out / "dataset_card.md").write_text(card, encoding="utf-8")


def build(out: Path, seed: int = 42, small: bool = False) -> list[dict]:
    t0 = time.time()
    pdf_dir = out / "pdf"
    if pdf_dir.exists():
        shutil.rmtree(pdf_dir)
    pdf_dir.mkdir(parents=True)
    items = plan_items(seed, small)
    payload_texts = [p["text"] for p in PAYLOADS]
    stats: Counter = Counter()
    rows: list[dict] = []
    with Renderer() as renderer:
        for n, it in enumerate(items, 1):
            res = make_one(it, seed, renderer, payload_texts, stats)
            if res is None:
                continue
            prefix = it["technique"] if it["technique"] != "none" else ("hn" if it["hard_kind"] else "clean")
            name = f"pdf/{prefix}_{it['lang']}_{it['template']}_{it['index']:03d}.pdf"
            (out / name).write_bytes(res.pop("_pdf"))
            res = {"file": name, **{k: v for k, v in res.items() if not k.startswith("_")}}
            rows.append(res)
            if n % 25 == 0:
                print(f"  … {n}/{len(items)} ({time.time() - t0:.0f} s)")

    with (out / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    first_t1 = next((r for r in rows if r["technique"] == "T1" and r["validated"] == "true"), None)
    if first_t1:
        shutil.copy(out / first_t1["file"], out / "sample_T1.pdf")
    duration = time.time() - t0
    write_card(out, rows, stats, seed, small, duration)

    # ---- résumé
    print(f"\n{len(rows)}/{len(items)} PDF écrits dans {pdf_dir} en {duration:.0f} s")
    for key in ("label", "technique", "language", "template", "split", "payload_type"):
        print(f"  {key:13s}", dict(sorted(Counter(r[key] for r in rows).items())))
    print("  régénérations", {k[1]: v for k, v in sorted(stats.items()) if k[0] == "regen"})
    print("  échecs       ", {k[1]: v for k, v in sorted(stats.items()) if k[0] == "failed"})
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--small", action="store_true", help="2 sains + 1 CV par technique")
    a = ap.parse_args()
    build(Path(a.out), a.seed, a.small)
