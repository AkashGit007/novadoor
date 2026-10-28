# Run from the novadoor folder:  .\setup.ps1
$ErrorActionPreference = "Stop"

# 1. Find Python 3.11+
$py = $null
foreach ($v in @("3.12", "3.11", "3.13")) {
    try { & py -$v --version *> $null; if ($LASTEXITCODE -eq 0) { $py = "py -$v"; break } } catch {}
}
if (-not $py) { $py = "python" }
Write-Host "Using: $py"

# 2. Create the virtual environment
if (-not (Test-Path ".venv")) { Invoke-Expression "$py -m venv .venv" }
$venvPy = ".\.venv\Scripts\python.exe"

# 3. Install dependencies into the venv
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r requirements.txt
& $venvPy -m pip install -e . --no-deps

# 4. Download the YOLO model into models\
New-Item -ItemType Directory -Force models | Out-Null
if (-not (Test-Path "models\yolov8n.pt")) {
    Push-Location models
    & ..\.venv\Scripts\python.exe -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
    Pop-Location
}

# 5. Run tests
& $venvPy -m pytest -v

Write-Host ""
Write-Host "DONE. To run detection:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe scripts\run_detection.py"