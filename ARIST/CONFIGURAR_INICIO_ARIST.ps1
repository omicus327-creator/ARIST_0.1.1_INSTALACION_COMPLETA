param([switch]$Quitar)
$ErrorActionPreference = "Stop"
$startup = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startup 'ARIST.lnk'
if ($Quitar) {
    if (Test-Path -LiteralPath $shortcutPath) { Remove-Item -LiteralPath $shortcutPath }
    Write-Host 'ARIST ya no iniciará con Windows.'
    exit
}
$launcher = Join-Path $PSScriptRoot 'run_arist_app.bat'
if (-not (Test-Path -LiteralPath $launcher)) { throw "No se encontró $launcher" }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcher
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.Description = 'Inicia ARIST en segundo plano al iniciar Windows'
$shortcut.Save()
Write-Host "Acceso de inicio creado: $shortcutPath"
