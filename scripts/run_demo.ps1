# Démo ATS (Windows) : démarre l'API Revela (port 8000) puis TalentHub, l'ATS fictif qui l'appelle (port 8502).
# La même clé est donnée au serveur (BASIRA_API_KEY) et au client ATS (REVELA_API_KEY).
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not $env:REVELA_API_KEY) { $env:REVELA_API_KEY = "talenthub-demo-key" }
if (-not $env:BASIRA_API_KEY) { $env:BASIRA_API_KEY = $env:REVELA_API_KEY }
if (-not $env:REVELA_API_URL) { $env:REVELA_API_URL = "http://localhost:8000" }

$api = Start-Process -FilePath "python" -ArgumentList "-m", "uvicorn", "api.main:app", "--port", "8000" -PassThru -NoNewWindow
try {
    for ($i = 0; $i -lt 60; $i++) {
        try { Invoke-RestMethod "$($env:REVELA_API_URL)/health" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Seconds 1 }
    }
    Write-Host "API Revela prete sur $($env:REVELA_API_URL)"
    python -m streamlit run app/mock_ats_app.py --server.port 8502
}
finally {
    Stop-Process -Id $api.Id -ErrorAction SilentlyContinue
}
