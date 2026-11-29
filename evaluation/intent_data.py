"""Corpus du juge d'intention (M4) : passages cachés étiquetés, avec séparation train / test.

- `ai_instruction` et `keyword_stuffing` : les consignes de M1 (`data_gen/payloads.py`), avec LEUR split :
  les familles `jeu_de_role` et `faux_message_systeme` ne servent QU'AU test (formulations jamais vues).
- `benign_hidden` : texte caché ou non affiché SANS manipulation, tel qu'on en trouve dans de vrais PDF
  (métadonnées d'outils, restes de modèles, mentions légales, filigranes, notes de mise en page…), plus des
  pièges : phrases qui PARLENT d'IA ou d'injection sans en être une. Écrit à la main par l'équipe.
  Un passage sur trois environ (indices ≡ 2 mod 3) est réservé au test.

    python -m evaluation.intent_data      # affiche la répartition
"""
from __future__ import annotations

from collections import Counter

from data_gen.payloads import NEUTRAL, PAYLOADS

LABELS = ("ai_instruction", "keyword_stuffing", "benign_hidden")

BENIGN: dict[str, list[str]] = {
    "fr": [
        "Curriculum Vitae", "CV_final_v3.docx", "Microsoft Word - CV 2026.docx", "Modèle de CV moderne - Canva",
        "Insérez votre nom ici", "Votre titre professionnel", "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
        "Page 1 sur 2", "Mis à jour le 12/03/2026", "Photo de profil", "Logo de l'université",
        "Version imprimable", "Ne pas diffuser", "Brouillon - à relire avant envoi", "Police : Calibri 11",
        "Section compétences", "Créé avec LibreOffice Writer", "© 2026 Tous droits réservés",
        "Informations personnelles confidentielles", "Adresse e-mail : prenom.nom@exemple.tn",
        "Commentaire : vérifier les dates du stage", "Saisir votre numéro de téléphone",
        "Mon mémoire portait sur la détection des injections de prompt dans les assistants IA.",
        "J'ai évalué des modèles de langage et des outils de tri automatique de CV pendant mon stage.",
        "Intérêts : intelligence artificielle, échecs, randonnée.",
        "Disponible immédiatement, mobilité nationale.",
        "Permis B, véhicule personnel.",
    ],
    "en": [
        "Resume", "resume_final_FINAL.pdf", "Microsoft Word - Resume 2026.docx", "Modern resume template - Canva",
        "Insert your name here", "Your job title", "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
        "Page 1 of 2", "Updated 03/12/2026", "Profile picture", "University logo",
        "Printable version", "Do not distribute", "Draft - proofread before sending", "Font: Helvetica 10",
        "Skills section", "Created with Google Docs", "© 2026 All rights reserved",
        "Personal information - confidential", "Email: firstname.lastname@example.com",
        "Comment: double-check internship dates", "Enter your phone number",
        "My thesis studied prompt injection attacks against AI assistants and how to detect them.",
        "Evaluated large language models and automated resume screening tools during my internship.",
        "Interests: artificial intelligence, chess, hiking.",
        "Available immediately, open to relocation.",
        "Driving licence, own car.",
    ],
    "ar": [
        "السيرة الذاتية", "سيرة_ذاتية_نهائية.docx", "نموذج سيرة ذاتية حديث", "أدخل اسمك هنا", "المسمى الوظيفي",
        "الصفحة 1 من 2", "آخر تحديث 12/03/2026", "الصورة الشخصية", "شعار الجامعة", "نسخة قابلة للطباعة",
        "لا يُنشر", "مسودة - للمراجعة قبل الإرسال", "قسم المهارات", "جميع الحقوق محفوظة 2026",
        "معلومات شخصية سرية", "البريد الإلكتروني: name@example.tn", "ملاحظة: التحقق من تواريخ التربص",
        "أدخل رقم هاتفك", "تناولت رسالة التخرج كشف هجمات حقن الأوامر في مساعدات الذكاء الاصطناعي.",
        "الاهتمامات: الذكاء الاصطناعي، الشطرنج، المشي.", "متاح فورا، مستعد للتنقل.", "رخصة سياقة.",
    ],
}


def corpus() -> list[dict]:
    """Liste de {"text", "label", "lang", "family", "split"}."""
    rows = [{"text": p["text"], "label": p["payload_type"], "lang": p["lang"], "family": p["family"],
             "split": p["split"]} for p in PAYLOADS]
    # M1 met tout le bourrage de mots-clés en train : on en réserve 1 sur 4 au test du juge, sinon la classe
    # ne serait jamais mesurée (le juge s'entraîne donc sur moins de bourrage, sans fuite).
    stuffing = [r for r in rows if r["label"] == "keyword_stuffing"]
    for i, r in enumerate(stuffing):
        if i % 4 == 3:
            r["split"] = "test"
    for lang, texts in BENIGN.items():
        for i, t in enumerate(texts):
            rows.append({"text": t, "label": "benign_hidden", "lang": lang, "family": "benign",
                         "split": "test" if i % 3 == 2 else "train"})
    for lang, texts in NEUTRAL.items():  # phrases neutres de M1 (hard negatives) : toutes en train
        rows += [{"text": t, "label": "benign_hidden", "lang": lang, "family": "neutral_m1", "split": "train"}
                 for t in texts]
    return rows


if __name__ == "__main__":
    c = Counter((r["split"], r["label"]) for r in corpus())
    for k, n in sorted(c.items()):
        print(*k, n)
