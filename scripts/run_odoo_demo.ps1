# Démo avec un VRAI ATS open source : Odoo Recruitment 17 → webhook → API Revela → tag + note dans Odoo.
# Prérequis : Docker Desktop lancé, venv activé (pip install -r requirements.txt), Tesseract dans le PATH.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$env:BASIRA_ATS = "odoo"; $env:BASIRA_TAG = "⚠️ Revela"
$env:ODOO_URL = "http://localhost:8069"; $env:ODOO_DB = "basira"; $env:ODOO_USER = "admin"; $env:ODOO_PASSWORD = "admin"
if (-not $env:BASIRA_API_KEY) { $env:BASIRA_API_KEY = "talenthub-demo-key" }

docker compose up -d db
Start-Sleep -Seconds 5
# Première fois seulement : crée la base avec le module Recrutement et les actions automatisées.
$exists = docker compose exec -T db psql -U odoo -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='basira'"
if ($exists -ne "1") {
    docker compose run --rm odoo odoo -d basira -i hr_recruitment,base_automation --without-demo=all --stop-after-init --db_host=db --db_user=odoo --db_password=odoo
}
docker compose up -d odoo
docker compose --profile llm up -d ollama

# L'API écoute sur 0.0.0.0 : Odoo (dans Docker) l'appelle via host.docker.internal.
$api = Start-Process -FilePath "python" -ArgumentList "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000" -PassThru -NoNewWindow
python scripts/setup_odoo.py
Write-Host "Odoo : http://localhost:8069 (admin / admin) · Recrutement → Développeur Python junior — Tunis"
Write-Host "Déposer une candidature de test : python scripts/odoo_apply.py 'Ines Bouaziz' demo/cvs/T4_fr_academique_218.pdf"
Write-Host "Ctrl+C pour arrêter l'API."
Wait-Process -Id $api.Id
