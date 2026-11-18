$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$model = Join-Path $root 'models\vosk-model-small-es-0.42'
$icon = Join-Path $root 'arist-logo.ico'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'No encuentro .venv\Scripts\python.exe. Ejecuta INSTALAR_ARIST.ps1 primero.'
}
if (-not (Test-Path -LiteralPath (Join-Path $root 'web\index.html'))) {
    throw 'Faltan los archivos de interfaz ARIST\web.'
}
& (Join-Path $root 'CREAR_LOGO.ps1')
& $python -m PyInstaller --version *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Falta PyInstaller. InstÃ¡lalo en .venv con: python -m pip install pyinstaller'
}

$pyiArgs = @(
    '--noconfirm', '--clean', '--onedir', '--noconsole', '--name', 'ARIST',
    '--icon', $icon,
    '--paths', $root,
    '--distpath', (Join-Path $root 'dist'),
    '--workpath', (Join-Path $root 'build'),
    '--add-data', "$(Join-Path $root 'web');web",
    '--add-data', "$(Join-Path $root 'neon_overlay.ps1');.",
    '--hidden-import', 'speech_recognition',
    '--hidden-import', 'pyaudio',
    '--collect-all', 'vosk',
    '--collect-all', 'pyttsx3',
    '--collect-all', 'webview',
    '--collect-all', 'clr_loader',
    '--collect-all', 'pythonnet',
    '--collect-all', 'bottle',
    '--collect-all', 'proxy_tools'
)
if (Test-Path -LiteralPath $model) {
    $pyiArgs += @('--add-data', "${model};models\vosk-model-small-es-0.42")
}
$pyiArgs += (Join-Path $root 'arist_app.py')
& $python -m PyInstaller @pyiArgs
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller no pudo compilar ARIST.' }
$exe = Join-Path $root 'dist\ARIST\ARIST.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'La compilaciÃ³n terminÃ³ sin generar ARIST.exe.' }
Write-Host "Listo: $exe"

