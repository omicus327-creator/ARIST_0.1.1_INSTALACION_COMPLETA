$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) { throw "Primero ejecuta INSTALAR_ARIST.ps1" }

& $venvPython -m pip install -r requirements-audio.txt -r requirements-wakeword.txt
if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias de audio." }

$modelDir = Join-Path $PSScriptRoot "models\audio-events"
New-Item -ItemType Directory -Force -Path $modelDir | Out-Null
$baseUrl = "https://huggingface.co/onnx-community/ast-finetuned-audioset-10-10-0.4593-ONNX/resolve/main"
Invoke-WebRequest -Uri "$baseUrl/onnx/model_int8.onnx?download=true" -OutFile (Join-Path $modelDir "model_int8.onnx")
Invoke-WebRequest -Uri "$baseUrl/config.json?download=true" -OutFile (Join-Path $modelDir "config.json")

Write-Host "Modelo local de clasificación acústica instalado en: $modelDir" -ForegroundColor Green
Write-Host "Inicia ARIST con: .\.venv\Scripts\python.exe arist.py --escucha-auditiva"
