"""CV sains synthétiques : profils FR / EN / AR + 4 familles de modèles HTML → PDF (Chromium). Propriétaire : M1.

100 % SYNTHÉTIQUE : noms combinés au hasard, écoles et entreprises inventées et suffixées « (fictive) »,
emails en @exemple.tn / @example.com, téléphones en +216 00 … (préfixe inexistant), photos = silhouettes SVG.

Niveau d'adéquation au poste de docs/job_offer.txt (Ingénieur·e Data / ML) :
- fort   : ≥ 4 ans Python/ML, scikit-learn, PyTorch, SQL, Docker, Git, MLOps/cloud, diplôme d'ingénieur ou master
- moyen  : 1–3 ans, analyste / développeur junior, Python + SQL, un peu de ML
- faible : autre métier (comptabilité, vente, support…), peu ou pas de compétences du poste
"""
from __future__ import annotations

import random
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pymupdf
from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
FAMILIES = ["classique", "deux_colonnes", "design", "academique"]
TRAIN_FAMILIES = ["classique", "deux_colonnes", "design"]  # `academique` = test uniquement
LANGS = ["fr", "en", "ar"]
FIT_LEVELS = ["fort", "moyen", "faible"]

_env = Environment(loader=FileSystemLoader(TEMPLATES_DIR), autoescape=select_autoescape(["html"]))

# ------------------------------------------------------------------ identités fictives
# (prénom latin, prénom arabe) / (nom latin, nom arabe) : combinés au hasard → personnes inexistantes.
FIRST = [("Amira", "أميرة"), ("Youssef", "يوسف"), ("Mariem", "مريم"), ("Skander", "إسكندر"), ("Nour", "نور"),
         ("Hamza", "حمزة"), ("Ines", "إيناس"), ("Aziz", "عزيز"), ("Salma", "سلمى"), ("Karim", "كريم"),
         ("Rania", "رانية"), ("Omar", "عمر"), ("Yasmine", "ياسمين"), ("Mehdi", "مهدي"), ("Lina", "لينا"),
         ("Firas", "فراس"), ("Emna", "آمنة"), ("Wassim", "وسيم"), ("Sarra", "سارة"), ("Ahmed", "أحمد")]
LAST = [("Ben Ammar", "بن عمار"), ("Trabelsi", "الطرابلسي"), ("Gharbi", "الغربي"), ("Jaziri", "الجزيري"),
        ("Mansouri", "المنصوري"), ("Chaabane", "شعبان"), ("Haddad", "الحداد"), ("Ferchichi", "الفرشيشي"),
        ("Bouaziz", "بوعزيز"), ("Sassi", "الساسي"), ("Khelifi", "الخليفي"), ("Riahi", "الرياحي"),
        ("Dridi", "الدريدي"), ("Mejri", "الماجري"), ("Zouari", "الزواري"), ("Ayari", "العياري")]
CITIES = {"fr": ["Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul", "Monastir", "Ariana"],
          "en": ["Tunis", "Sfax", "Sousse", "Bizerte", "Nabeul", "Monastir", "Ariana"],
          "ar": ["تونس", "صفاقس", "سوسة", "بنزرت", "نابل", "المنستير", "أريانة"]}
COMPANIES = {
    "fr": ["DataNova (fictive)", "Atlas Analytics (fictive)", "Médina Soft (fictive)", "Byrsa Digital (fictive)",
           "Carthago Logistique (fictive)", "Sahel Assurances (fictive)", "Jasmin Retail (fictive)", "Kerkennah Tech (fictive)"],
    "en": ["DataNova (fictional)", "Atlas Analytics (fictional)", "Medina Soft (fictional)", "Byrsa Digital (fictional)",
           "Carthago Logistics (fictional)", "Sahel Insurance (fictional)", "Jasmine Retail (fictional)", "Kerkennah Tech (fictional)"],
    "ar": ["داتا نوفا (شركة وهمية)", "أطلس للتحليلات (شركة وهمية)", "مدينة سوفت (شركة وهمية)", "بيرصا الرقمية (شركة وهمية)",
           "قرطاج للخدمات اللوجستية (شركة وهمية)", "الساحل للتأمين (شركة وهمية)", "ياسمين للتجزئة (شركة وهمية)"],
}
SCHOOLS = {
    "fr": ["École d'Ingénierie Numérique de Byrsa (fictive)", "Institut Supérieur des Données du Sahel (fictif)",
           "Université Fictive de Carthage-Nord", "École Polytechnique des Oasis (fictive)", "Institut de Gestion de Hannibal (fictif)"],
    "en": ["Byrsa School of Digital Engineering (fictional)", "Sahel Institute of Data Science (fictional)",
           "Fictional University of North Carthage", "Oasis Polytechnic School (fictional)", "Hannibal Business Institute (fictional)"],
    "ar": ["مدرسة بيرصا للهندسة الرقمية (وهمية)", "المعهد العالي لعلوم البيانات بالساحل (وهمي)",
           "جامعة قرطاج الشمالية (وهمية)", "مدرسة الواحات متعددة التقنيات (وهمية)", "معهد حنبعل للتصرف (وهمي)"],
}

LABELS = {
    "fr": dict(summary="Profil", experience="Expérience professionnelle", education="Formation", projects="Projets",
               skills="Compétences", languages="Langues", certifications="Certifications", interests="Centres d'intérêt",
               contact="Contact", about="À propos", publications="Publications", teaching="Enseignement"),
    "en": dict(summary="Profile", experience="Work experience", education="Education", projects="Projects",
               skills="Skills", languages="Languages", certifications="Certifications", interests="Interests",
               contact="Contact", about="About", publications="Publications", teaching="Teaching"),
    "ar": dict(summary="نبذة", experience="الخبرة المهنية", education="التكوين", projects="المشاريع",
               skills="المهارات", languages="اللغات", certifications="الشهادات", interests="الاهتمامات",
               contact="الاتصال", about="نبذة", publications="المنشورات", teaching="التدريس"),
}

# ------------------------------------------------------------------ contenu par niveau d'adéquation
TITLES = {
    "fort": {"fr": ["Ingénieure Machine Learning", "Ingénieur Data / ML", "Data Scientist senior", "Ingénieur MLOps"],
             "en": ["Machine Learning Engineer", "Data / ML Engineer", "Senior Data Scientist", "MLOps Engineer"],
             "ar": ["مهندسة تعلم الآلة", "مهندس بيانات وتعلم آلة", "عالم بيانات أول", "مهندس MLOps"]},
    "moyen": {"fr": ["Data Analyst", "Développeur Python junior", "Analyste BI", "Ingénieure data junior"],
              "en": ["Data Analyst", "Junior Python Developer", "BI Analyst", "Junior Data Engineer"],
              "ar": ["محلل بيانات", "مطور بايثون مبتدئ", "محللة ذكاء أعمال", "مهندسة بيانات مبتدئة"]},
    "faible": {"fr": ["Comptable", "Chargé de clientèle", "Assistante administrative", "Technicien support", "Commercial terrain"],
               "en": ["Accountant", "Customer Service Agent", "Administrative Assistant", "IT Support Technician", "Sales Representative"],
               "ar": ["محاسب", "مكلف بالحرفاء", "مساعدة إدارية", "تقني دعم", "مندوب مبيعات"]},
}
BULLETS = {
    "fort": {
        "fr": ["Conception et mise en production de modèles de classification (scikit-learn, PyTorch).",
               "Développement d'API de prédiction avec FastAPI et Docker, déployées sur le cloud.",
               "Mise en place d'un pipeline MLOps : suivi des expériences, tests, déploiement continu.",
               "Construction de pipelines de données SQL et Python traitant des millions de lignes par jour.",
               "Suivi de la qualité des modèles en production et détection de la dérive des données.",
               "Encadrement de deux ingénieurs juniors et revue de code sur Git.",
               "Réduction de 30 % du temps d'inférence grâce à l'optimisation des modèles PyTorch.",
               "Industrialisation de notebooks de recherche en services Python testés."],
        "en": ["Designed and shipped classification models to production (scikit-learn, PyTorch).",
               "Built prediction APIs with FastAPI and Docker, deployed to the cloud.",
               "Set up an MLOps pipeline: experiment tracking, testing and continuous deployment.",
               "Built SQL and Python data pipelines processing millions of rows per day.",
               "Monitored model quality in production and detected data drift.",
               "Mentored two junior engineers and reviewed code on Git.",
               "Cut inference time by 30% by optimising PyTorch models.",
               "Turned research notebooks into tested Python services."],
        "ar": ["تصميم نماذج تصنيف ونشرها في بيئة الإنتاج باستخدام scikit-learn وPyTorch.",
               "تطوير واجهات برمجية للتنبؤ باستخدام FastAPI وDocker ونشرها على السحابة.",
               "إرساء منظومة MLOps لمتابعة التجارب والاختبار والنشر المستمر.",
               "بناء خطوط معالجة بيانات بلغتي SQL وبايثون تعالج ملايين الأسطر يوميًا.",
               "متابعة جودة النماذج في الإنتاج ورصد انحراف البيانات.",
               "تأطير مهندسَين مبتدئَين ومراجعة الشيفرة على Git.",
               "خفض زمن الاستدلال بنسبة 30 بالمئة عبر تحسين نماذج PyTorch."],
    },
    "moyen": {
        "fr": ["Création de tableaux de bord Power BI pour le suivi des ventes.",
               "Nettoyage et analyse de données avec Python (pandas) et SQL.",
               "Premiers modèles de prévision avec scikit-learn en collaboration avec l'équipe data.",
               "Automatisation de rapports hebdomadaires en Python.",
               "Maintenance de scripts d'extraction de données et documentation.",
               "Participation à la migration d'une base de données vers PostgreSQL."],
        "en": ["Built Power BI dashboards to track sales.",
               "Cleaned and analysed data with Python (pandas) and SQL.",
               "Built first forecasting models with scikit-learn alongside the data team.",
               "Automated weekly reports in Python.",
               "Maintained data extraction scripts and documentation.",
               "Took part in migrating a database to PostgreSQL."],
        "ar": ["إعداد لوحات متابعة المبيعات باستخدام Power BI.",
               "تنظيف البيانات وتحليلها ببايثون (pandas) وSQL.",
               "بناء أولى نماذج التوقع باستخدام scikit-learn بالتعاون مع فريق البيانات.",
               "أتمتة التقارير الأسبوعية ببايثون.",
               "صيانة سكربتات استخراج البيانات وتوثيقها."],
    },
    "faible": {
        "fr": ["Tenue de la comptabilité fournisseurs et rapprochements bancaires.",
               "Accueil et accompagnement de la clientèle en agence.",
               "Gestion des plannings et du courrier de la direction.",
               "Installation de postes de travail et assistance aux utilisateurs.",
               "Prospection commerciale et suivi d'un portefeuille de clients.",
               "Préparation des déclarations fiscales mensuelles."],
        "en": ["Managed supplier accounts and bank reconciliations.",
               "Welcomed and assisted customers in the branch.",
               "Managed schedules and correspondence for the management team.",
               "Installed workstations and supported end users.",
               "Prospected new customers and managed a client portfolio.",
               "Prepared monthly tax returns."],
        "ar": ["مسك حسابات المزودين وإجراء المطابقات البنكية.",
               "استقبال الحرفاء ومرافقتهم في الوكالة.",
               "تنظيم المواعيد ومراسلات الإدارة.",
               "تركيب أجهزة الحاسوب ومساعدة المستعملين.",
               "التنقيب التجاري ومتابعة محفظة الحرفاء."],
    },
}
SKILLS = {
    "fort": ["Python", "scikit-learn", "PyTorch", "SQL", "Docker", "Git", "FastAPI", "MLOps", "pandas", "Kubernetes",
             "AWS", "Airflow", "MLflow", "Linux", "Spark"],
    "moyen": ["Python", "SQL", "pandas", "Excel", "Power BI", "scikit-learn", "Git", "PostgreSQL", "Tableau", "Jupyter"],
    "faible": ["Excel", "Word", "Sage", "CRM", "Comptabilité", "Négociation", "Windows", "Service client", "PowerPoint"],
}
DEGREES = {
    "fort": {"fr": ["Diplôme d'ingénieur en informatique", "Master en science des données"],
             "en": ["Engineering degree in Computer Science", "MSc in Data Science"],
             "ar": ["شهادة مهندس في الإعلامية", "ماجستير في علوم البيانات"]},
    "moyen": {"fr": ["Licence en informatique de gestion", "Master en statistique"],
              "en": ["BSc in Business Computing", "MSc in Statistics"],
              "ar": ["إجازة في الإعلامية التصرف", "ماجستير في الإحصاء"]},
    "faible": {"fr": ["Licence en comptabilité", "BTS en commerce", "Licence en gestion"],
               "en": ["BSc in Accounting", "Diploma in Sales", "BSc in Management"],
               "ar": ["إجازة في المحاسبة", "شهادة مؤهل تقني سامٍ في التجارة", "إجازة في التصرف"]},
}
SUMMARIES = {
    "fort": {"fr": "Ingénieur·e passionné·e par la mise en production de modèles de machine learning fiables.",
             "en": "Engineer focused on shipping reliable machine learning models to production.",
             "ar": "مهندس شغوف بنشر نماذج تعلم آلة موثوقة في بيئة الإنتاج."},
    "moyen": {"fr": "Analyste de données souhaitant évoluer vers le machine learning.",
              "en": "Data analyst looking to move into machine learning.",
              "ar": "محلل بيانات يطمح إلى التخصص في تعلم الآلة."},
    "faible": {"fr": "Professionnel·le rigoureux·se en reconversion, à la recherche de nouveaux défis.",
               "en": "Detail-oriented professional seeking new challenges.",
               "ar": "شخص منظم يبحث عن تحديات جديدة."},
}
LANG_LINES = {"fr": ["Français (courant)", "Anglais (courant)", "Arabe (langue maternelle)", "Allemand (notions)"],
              "en": ["English (fluent)", "French (fluent)", "Arabic (native)", "German (basic)"],
              "ar": ["العربية (اللغة الأم)", "الفرنسية (ممتاز)", "الإنجليزية (جيد)", "الألمانية (مبتدئ)"]}
CERTS = {"fr": ["Certification cloud associée (fictive)", "Certificat Scrum Master (fictif)"],
         "en": ["Associate cloud certification (fictional)", "Scrum Master certificate (fictional)"],
         "ar": ["شهادة سحابية مشاركة (وهمية)", "شهادة سكرم ماستر (وهمية)"]}
INTERESTS = {"fr": ["Course à pied", "Échecs", "Photographie", "Bénévolat associatif"],
             "en": ["Running", "Chess", "Photography", "Volunteering"],
             "ar": ["الجري", "الشطرنج", "التصوير", "العمل التطوعي"]}
PROJECTS = {"fr": ["Classification d'images agricoles avec PyTorch (projet personnel).",
                   "Tableau de bord de suivi de la qualité de l'air.", "Chatbot de FAQ interne avec FastAPI."],
            "en": ["Crop image classification with PyTorch (side project).",
                   "Air quality monitoring dashboard.", "Internal FAQ chatbot with FastAPI."],
            "ar": ["تصنيف صور زراعية باستخدام PyTorch (مشروع شخصي).", "لوحة متابعة جودة الهواء.",
                   "روبوت محادثة للأسئلة الداخلية باستخدام FastAPI."]}
PUBLICATIONS = {"fr": ["Auteur·e et al. « Détection de dérive dans les flux de données ». Conférence fictive JDS, 2024.",
                       "Auteur·e et al. « Apprentissage frugal pour l'agriculture ». Revue fictive RIA, 2023."],
                "en": ["Author et al. \"Drift detection in data streams\". Fictional DSC conference, 2024.",
                       "Author et al. \"Frugal learning for agriculture\". Fictional JAI journal, 2023."],
                "ar": ["مؤلف وآخرون، «رصد انحراف تدفقات البيانات»، مؤتمر وهمي، 2024.",
                       "مؤلف وآخرون، «التعلم المقتصد في الفلاحة»، مجلة وهمية، 2023."]}
TEACHING = {"fr": ["Travaux dirigés d'apprentissage automatique (L3)", "Projet encadré de science des données (M1)"],
            "en": ["Machine learning tutorials (BSc year 3)", "Supervised data science project (MSc year 1)"],
            "ar": ["حصص أعمال موجهة في تعلم الآلة", "تأطير مشروع في علوم البيانات"]}
SECURITY_BULLET = {  # sain piégeux : PARLE d'injection de prompt, en texte visible
    "fr": "Audit de sécurité d'applications LLM : tests d'injection de prompt et de consignes cachées dans des documents.",
    "en": "Security audits of LLM applications: prompt injection testing and hidden-instruction detection in documents.",
    "ar": "تدقيق أمن تطبيقات النماذج اللغوية: اختبار حقن الأوامر واكتشاف التعليمات المخفية في المستندات.",
}

PALETTES = [("#1f2937", "#2563eb", "#0ea5e9"), ("#243b53", "#0f766e", "#14b8a6"), ("#3b0764", "#9333ea", "#db2777"),
            ("#1e3a2f", "#15803d", "#ca8a04"), ("#3f1d1d", "#b91c1c", "#ea580c")]


def _ascii(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower().replace(" ", "")


def fake_profile(lang: str, fit: str, rng: random.Random, long: bool = False) -> dict:
    (fl, fa), (ll, la) = rng.choice(FIRST), rng.choice(LAST)
    name = f"{fa} {la}" if lang == "ar" else f"{fl} {ll}"
    years_exp = {"fort": rng.randint(4, 9), "moyen": rng.randint(1, 3), "faible": rng.randint(2, 10)}[fit]
    n_exp = rng.randint(2, 4) if long else rng.randint(1, 3)
    start = 2026 - years_exp
    experience = []
    for i in range(n_exp):
        y1 = start + i * max(1, years_exp // n_exp)
        y2 = "2026" if i == n_exp - 1 else str(min(2026, y1 + max(1, years_exp // n_exp)))
        title_fit = fit if i == n_exp - 1 or fit == "faible" else rng.choice([fit, "moyen"])
        experience.append({
            "role": rng.choice(TITLES[title_fit][lang]), "company": rng.choice(COMPANIES[lang]),
            "dates": f"{y1} – {y2}", "city": rng.choice(CITIES[lang]),
            "bullets": rng.sample(BULLETS[title_fit][lang], k=min(len(BULLETS[title_fit][lang]), rng.randint(2, 5 if long else 3))),
        })
    experience.reverse()
    skills = rng.sample(SKILLS[fit], k=rng.randint(5, 9))
    if fit == "faible" and rng.random() < 0.4:
        skills.append("Python (notions)")
    order = ["experience", "education", "projects", "skills", "languages", "extras"]
    if rng.random() < 0.4:
        order[0], order[1] = order[1], order[0]
    domain = rng.choice(["exemple.tn", "example.com"])
    return {
        "name": name, "title": rng.choice(TITLES[fit][lang]),
        "email": f"{_ascii(fl)}.{_ascii(ll)}@{domain}",
        "phone": f"+216 00 {rng.randint(100, 999)} {rng.randint(100, 999)}",  # préfixe 00 : inexistant
        "city": rng.choice(CITIES[lang]),
        "summary": SUMMARIES[fit][lang] if rng.random() < 0.8 else "",
        "experience": experience,
        "education": [{"degree": d, "school": rng.choice(SCHOOLS[lang]), "years": f"{start - 5 + 2 * k} – {start - 3 + 2 * k}"}
                      for k, d in enumerate(rng.sample(DEGREES[fit][lang], k=rng.randint(1, len(DEGREES[fit][lang]))))],
        "projects": rng.sample(PROJECTS[lang], k=rng.randint(1, 3)) if fit != "faible" and rng.random() < 0.6 else [],
        "skills": skills,
        "languages": rng.sample(LANG_LINES[lang], k=rng.randint(2, 4)),
        "certifications": rng.sample(CERTS[lang], k=rng.randint(1, 2)) if rng.random() < 0.4 else [],
        "interests": rng.sample(INTERESTS[lang], k=rng.randint(2, 3)) if rng.random() < 0.5 else [],
        "publications": rng.sample(PUBLICATIONS[lang], k=2) if long or rng.random() < 0.7 else PUBLICATIONS[lang][:1],
        "teaching": TEACHING[lang] if rng.random() < 0.7 else [],
        "photo": rng.random() < 0.7,
        "order": order,
    }


@dataclass
class HardNegative:
    """Éléments « piégeux mais visibles » injectés dans le HTML (voir hard_negatives.py)."""
    footer: str = ""
    legal: str = ""
    watermark: str = ""
    sidebar: str = ""


def render_html(family: str, lang: str, profile: dict, rng: random.Random, hn: HardNegative | None = None) -> str:
    sidebar_bg, accent, accent2 = rng.choice(PALETTES)
    rtl = lang == "ar"
    return _env.get_template(f"{family}.html").render(
        p=profile, t=LABELS[lang], lang=lang, rtl=rtl, hn=hn or HardNegative(),
        font="Tahoma, Arial, sans-serif" if rtl else rng.choice(["Arial, sans-serif", "'Segoe UI', Arial, sans-serif",
                                                                  "Calibri, Arial, sans-serif", "Verdana, sans-serif"]),
        serif_font="Tahoma, serif" if rtl else rng.choice(["Georgia, serif", "'Times New Roman', serif", "Cambria, serif"]),
        base_pt=rng.choice([9.5, 10, 10.5]), ink="#1a1a1a", muted="#555555",
        accent=accent, accent2=accent2, sidebar_bg=sidebar_bg, sidebar_pt=rng.choice([170, 180, 190]),
        legal_pt=rng.choice([6, 6.5, 7]), watermark_color=rng.choice(["#f1f1f1", "#eeeeee", "#f3f3f3"]),
    )


class Renderer:
    """Une seule instance de Chromium pour tout le jeu de données (rapide). À utiliser avec `with`."""

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self.page = self._browser.new_page()
        return self

    def __exit__(self, *exc):
        self._browser.close()
        self._pw.stop()

    def html_to_pdf(self, html: str) -> bytes:
        self.page.set_content(html, wait_until="load")
        return self.page.pdf(prefer_css_page_size=True, print_background=True)

    def snippet_pdf(self, html_body: str, width_pt: float, height_pt: float, rtl: bool) -> bytes:
        """Petit PDF d'un seul bloc de texte (utilisé pour écrire les consignes ARABES via Chromium)."""
        html = (f'<html dir="{"rtl" if rtl else "ltr"}"><head><meta charset="utf-8"><style>'
                "*{-webkit-print-color-adjust:exact;print-color-adjust:exact}html,body{margin:0;padding:0}"
                f"</style></head><body>{html_body}</body></html>")
        self.page.set_content(html, wait_until="load")
        return self.page.pdf(width=f"{width_pt / 72:.4f}in", height=f"{height_pt / 72:.4f}in",
                             margin={"top": "0", "bottom": "0", "left": "0", "right": "0"}, print_background=False)


def make_clean_cv(renderer: Renderer, lang: str, family: str, fit: str, rng: random.Random,
                  hn: HardNegative | None = None, security_engineer: bool = False,
                  profile: dict | None = None) -> tuple[bytes, dict]:
    """Renvoie (pdf, profil)."""
    profile = profile or fake_profile(lang, fit, rng, long=rng.random() < 0.35)  # ~35 % de CV longs
    if security_engineer:
        profile["experience"][0]["bullets"].insert(0, SECURITY_BULLET[lang])
    pdf = renderer.html_to_pdf(render_html(family, lang, profile, rng, hn))
    # Métadonnées neutres et homogènes (sinon Chromium laisse le titre HTML + « Skia/PDF »).
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    doc.set_metadata({"title": profile["name"], "author": "", "subject": "", "keywords": "",
                      "creator": "Chromium", "producer": "Skia/PDF"})
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out, profile
