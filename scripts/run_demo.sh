#!/usr/bin/env bash
# Démo ATS : démarre l'API Revela (port 8000) puis TalentHub, l'ATS fictif qui l'appelle (port 8502).
# La même clé est donnée au serveur (BASIRA_API_KEY) et au client ATS (REVELA_API_KEY).
set -euo pipefail
cd "$(dirname "$0")/.."
export REVELA_API_KEY="${REVELA_API_KEY:-talenthub-demo-key}"
export BASIRA_API_KEY="${BASIRA_API_KEY:-$REVELA_API_KEY}"
export REVELA_API_URL="${REVELA_API_URL:-http://localhost:8000}"

uvicorn api.main:app --port 8000 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT

for _ in $(seq 1 60); do
  curl -fs "$REVELA_API_URL/health" >/dev/null 2>&1 && break
  sleep 1
done
echo "API Revela prête sur $REVELA_API_URL"
streamlit run app/mock_ats_app.py --server.port 8502
