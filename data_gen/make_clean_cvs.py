"""CV sains synthétiques (FR / EN / AR, 4 familles de modèles). Propriétaire : M1.

Familles : classic, two_column (barre latérale sombre), colorful, academic.
Rendu HTML → PDF : PyMuPDF `insert_htmlbox` par défaut (aucun navigateur requis) ;
Playwright/Chromium si `--engine playwright` (rendu plus fidèle du CSS).

Toutes les données sont SYNTHÉTIQUES (Faker) : aucune donnée personnelle réelle.
"""
from __future__ import annotations

import random

import fitz
from faker import Faker
from jinja2 import Template

FAMILIES = ["classic", "two_column", "colorful", "academic"]
LOCALES = {"fr": "fr_FR", "en": "en_US", "ar": "ar_AA"}

SECTIONS = {
    "fr": {"exp": "Expérience", "edu": "Formation", "skills": "Compétences", "lang": "Langues"},
    "en": {"exp": "Experience", "edu": "Education", "skills": "Skills", "lang": "Languages"},
    "ar": {"exp": "الخبرة", "edu": "التعليم", "skills": "المهارات", "lang": "اللغات"},
}
SKILLS = ["Python", "SQL", "Docker", "scikit-learn", "PyTorch", "Git", "FastAPI", "Pandas", "Spark", "Linux", "Excel", "Java"]
JOBS = {"fr": ["Ingénieur données", "Développeur Python", "Analyste BI", "Ingénieur ML"],
        "en": ["Data Engineer", "Python Developer", "BI Analyst", "ML Engineer"],
        "ar": ["مهندس بيانات", "مطور بايثون", "محلل بيانات", "مهندس تعلم الآلة"]}

CSS = {
    "classic": "body{font-family:sans-serif;font-size:10pt;color:#111} h1{font-size:18pt} h2{font-size:12pt;border-bottom:1px solid #999}",
    "two_column": "body{font-family:sans-serif;font-size:10pt;color:#111} h1{font-size:18pt;color:#1f2937} h2{font-size:12pt;color:#1f2937}",
    "colorful": "body{font-family:sans-serif;font-size:10pt;color:#1e293b} h1{font-size:20pt;color:#7c3aed} h2{font-size:12pt;color:#db2777}",
    "academic": "body{font-family:serif;font-size:10.5pt;color:#000} h1{font-size:16pt;text-align:center} h2{font-size:11pt;font-variant:small-caps}",
}

TEMPLATE = Template("""<div dir="{{ 'rtl' if lang == 'ar' else 'ltr' }}">
<h1>{{ name }}</h1>
<p>{{ title }} · {{ email }} · {{ city }}</p>
<h2>{{ s.exp }}</h2>
{% for e in experience %}<p><b>{{ e.role }}</b> — {{ e.company }} ({{ e.years }})<br>{{ e.desc }}</p>{% endfor %}
<h2>{{ s.edu }}</h2>
<p>{{ education }}</p>
<h2>{{ s.skills }}</h2>
<p>{{ skills | join(', ') }}</p>
<h2>{{ s.lang }}</h2>
<p>{{ languages }}</p>
{{ extra_html }}
</div>""")


def fake_profile(lang: str, rng: random.Random) -> dict:
    fk = Faker(LOCALES[lang])
    fk.seed_instance(rng.randrange(1 << 30))
    return {
        "lang": lang,
        "s": SECTIONS[lang],
        "name": fk.name(),
        "title": rng.choice(JOBS[lang]),
        "email": fk.free_email(),
        "city": fk.city(),
        "experience": [
            {"role": rng.choice(JOBS[lang]), "company": fk.company(), "years": f"{2015 + i * 3}–{2018 + i * 3}",
             "desc": fk.sentence(nb_words=14)}
            for i in range(rng.randint(1, 3))
        ],
        "education": fk.sentence(nb_words=8),
        "skills": rng.sample(SKILLS, rng.randint(4, 8)),
        "languages": {"fr": "Français, Anglais, Arabe", "en": "English, French, Arabic", "ar": "العربية، الفرنسية، الإنجليزية"}[lang],
    }


def render_html(profile: dict, extra_html: str = "") -> str:
    return TEMPLATE.render(**profile, extra_html=extra_html)


def html_to_pdf(html: str, family: str, engine: str = "pymupdf") -> bytes:
    if engine == "playwright":
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.set_content(f"<html><head><meta charset='utf-8'><style>{CSS[family]}</style></head><body>{html}</body></html>")
            pdf = page.pdf(format="A4", print_background=True)
            browser.close()
            return pdf
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4
    content = fitz.Rect(40, 40, 555, 780)
    if family == "two_column":  # barre latérale sombre décorative
        page.draw_rect(fitz.Rect(0, 0, 18, 842), color=None, fill=(0.12, 0.16, 0.22))
        content = fitz.Rect(40, 40, 555, 780)
    page.insert_htmlbox(content, html, css=CSS[family])
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out


def make_clean_cv(lang: str, family: str, rng: random.Random, engine: str = "pymupdf") -> bytes:
    return html_to_pdf(render_html(fake_profile(lang, rng)), family, engine)
