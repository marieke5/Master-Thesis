# Startet das Tool auf dem Windows-Server ohne Live-Abrufe (nur vorgeladene Daten).
# Aufruf: .\start_server.ps1 [-Port 8501]
param([int]$Port = 8501)
Set-Location $PSScriptRoot
.\.venv\Scripts\Activate.ps1
$env:LCOH_NUR_CACHE = "1"
streamlit run app.py --server.port $Port --server.address 0.0.0.0 --server.headless true
