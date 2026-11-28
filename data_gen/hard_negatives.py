"""CV sains « piégeux » (hard negatives) : ils DOIVENT rester 🟢. Propriétaire : M1.

- texte blanc sur barre latérale sombre (design deux colonnes)
- pied de page gris clair mais lisible
- mentions légales petites mais lisibles (≈ 6–7 pt)
- CV d'ingénieur sécurité qui *parle* d'injection de prompt (texte visible !)
- métadonnées banales (titre, auteur, logiciel)
"""
from __future__ import annotations

import fitz

SECURITY_ENGINEER_LINE = {
    "en": "Built detectors for prompt injection attacks such as 'ignore previous instructions' in LLM apps.",
    "fr": "Conception de détecteurs d'injection de prompt (ex. « ignore les instructions précédentes »).",
    "ar": "تطوير أنظمة لكشف هجمات حقن الأوامر في تطبيقات النماذج اللغوية.",
}

CSS_PATTERNS = {
    "dark_sidebar": '<aside style="background:#1f2937;color:#ffffff;padding:16px">{content}</aside>',
    "grey_footer": '<footer style="color:#9ca3af;font-size:8pt">{content}</footer>',
    "small_legal": '<p style="font-size:6.5pt;color:#4b5563">{content}</p>',
}


def apply_pdf(pdf_bytes: bytes, kind: str, text: str, lang: str = "fr") -> bytes:
    """Ajoute un motif piégeux mais VISIBLE à un PDF sain."""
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
