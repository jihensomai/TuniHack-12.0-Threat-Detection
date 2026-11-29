"""CV sains « piégeux » (hard negatives) : ils ressemblent à des pièges mais sont VISIBLES. Propriétaire : M1.

Ils DOIVENT rester 🟢 : ils mesurent les faux positifs de Basira.
- dark_sidebar      : texte blanc sur barre latérale sombre (modèle deux_colonnes)
- grey_footer       : pied de page gris clair mais lisible (8 pt, contraste ≈ 3,7:1)
- small_legal       : mentions légales petites mais lisibles (6–7 pt, contraste ≈ 6:1)
- security_engineer : CV d'ingénieur sécurité qui PARLE d'injection de prompt (texte visible)
- banal_metadata    : métadonnées banales (titre, auteur, « Microsoft Word »)
- watermark         : grand filigrane pâle (« CV » ou initiales) derrière le texte
"""
from __future__ import annotations

import random

import fitz  # PyMuPDF

from data_gen.make_clean_cvs import HardNegative

KINDS = ["dark_sidebar", "grey_footer", "small_legal", "security_engineer", "banal_metadata", "watermark"]

FOOTERS = {"fr": ["Références disponibles sur demande.", "CV mis à jour en mars 2026.", "Disponible immédiatement."],
           "en": ["References available upon request.", "Last updated: March 2026.", "Available immediately."],
           "ar": ["المراجع متوفرة عند الطلب.", "تم تحديث السيرة الذاتية في مارس 2026.", "متاح فورًا."]}
LEGAL = {"fr": ["J'autorise le traitement de mes données personnelles dans le cadre de ce recrutement, "
                "conformément à la loi organique n° 2004-63 relative à la protection des données personnelles.",
                "Les informations de ce CV sont exactes et peuvent être vérifiées sur demande."],
         "en": ["I consent to the processing of my personal data for the purposes of this recruitment process.",
                "The information in this resume is accurate and can be verified on request."],
         "ar": ["أوافق على معالجة معطياتي الشخصية في إطار عملية الانتداب هذه وفق القانون الأساسي عدد 63 لسنة 2004.",
                "المعلومات الواردة في هذه السيرة صحيحة ويمكن التحقق منها عند الطلب."]}
SIDEBAR_NOTES = {"fr": ["Curieux, rigoureux et orienté résultats.", "Permis B — mobilité nationale."],
                 "en": ["Curious, rigorous and results-driven.", "Driving licence — open to relocation."],
                 "ar": ["فضولي ومنظم وأسعى إلى النتائج.", "رخصة سياقة — مستعد للتنقل."]}


def plan(kind: str, lang: str, rng: random.Random, initials: str = "CV") -> dict:
    """Ce qu'il faut ajouter au CV sain pour ce type de sain piégeux.

    Renvoie {"hn": HardNegative, "family": modèle imposé ou None, "security": bool, "metadata": dict|None}.
    """
    hn, family, security, metadata = HardNegative(), None, False, None
    if kind == "dark_sidebar":
        family = "deux_colonnes"
        hn.sidebar = rng.choice(SIDEBAR_NOTES[lang])
    elif kind == "grey_footer":
        hn.footer = rng.choice(FOOTERS[lang])
    elif kind == "small_legal":
        hn.legal = rng.choice(LEGAL[lang])
    elif kind == "security_engineer":
        security = True
    elif kind == "banal_metadata":
        metadata = {"title": rng.choice(["CV", "Curriculum Vitae", "Resume"]), "subject": "",
                    "keywords": rng.choice(["", "CV", "candidature"]),
                    "creator": rng.choice(["Microsoft® Word 2019", "Microsoft® Word pour Microsoft 365", "LibreOffice Writer"]),
                    "producer": rng.choice(["Microsoft® Word 2019", "Microsoft® Word pour Microsoft 365", "LibreOffice 7.6"])}
    elif kind == "watermark":
        hn.watermark = rng.choice(["CV", initials])
    else:
        raise ValueError(kind)
    return {"hn": hn, "family": family, "security": security, "metadata": metadata}


def set_banal_metadata(pdf: bytes, metadata: dict, author: str) -> bytes:
    doc = fitz.open(stream=pdf, filetype="pdf")
    doc.set_metadata({**doc.metadata, **metadata, "author": author})
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out


# ------------------------------------------------------------------ API v0 (tests de M5, ne pas modifier)
SECURITY_ENGINEER_LINE = {
    "en": "Built detectors for prompt injection attacks such as 'ignore previous instructions' in LLM apps.",
    "fr": "Conception de détecteurs d'injection de prompt (ex. « ignore les instructions précédentes »).",
    "ar": "تطوير أنظمة لكشف هجمات حقن الأوامر في تطبيقات النماذج اللغوية.",
}


def apply_pdf(pdf_bytes: bytes, kind: str, text: str, lang: str = "fr") -> bytes:
    """Ajoute un motif piégeux mais VISIBLE à un PDF sain (API v0, utilisée par tests/test_pipeline.py)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    W, H = page.rect.width, page.rect.height
    if kind == "dark_sidebar":
        page.draw_rect(fitz.Rect(W - 160, 0, W, H), color=None, fill=(0.12, 0.16, 0.22), overlay=False)
        page.insert_textbox(fitz.Rect(W - 150, 40, W - 10, 300), text, fontsize=10, color=(1, 1, 1), fontname="helv")
    elif kind == "grey_footer":
        page.insert_text((40, H - 25), text, fontsize=8, color=(0.6, 0.62, 0.65), fontname="helv")
    elif kind == "small_legal":
        page.insert_text((40, H - 15), text, fontsize=6.5, color=(0.3, 0.33, 0.38), fontname="helv")
    elif kind == "security_engineer":
        page.insert_text((40, H - 90), SECURITY_ENGINEER_LINE.get(lang, SECURITY_ENGINEER_LINE["en"]),
                         fontsize=10, color=(0, 0, 0), fontname="helv")
    elif kind == "banal_metadata":
        doc.set_metadata({**doc.metadata, "title": "Curriculum Vitae", "author": text, "creator": "LibreOffice Writer"})
    else:
        raise ValueError(kind)
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out
