# Basira — déploiement on-premise (aucun appel cloud)
FROM python:3.11-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-ara tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Playwright n'est utile que pour la génération des données : pas de navigateur dans l'image.
RUN pip install --no-cache-dir -r requirements.txt

COPY basira/ basira/
COPY api/ api/
COPY screener/ screener/
COPY app/ app/
COPY docs/job_offer.txt docs/job_offer.txt
COPY evaluation/ evaluation/
RUN mkdir -p models data/cache

# Utilisateur non-root
RUN useradd --create-home basira && chown -R basira /app
USER basira

EXPOSE 8000 8501
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
