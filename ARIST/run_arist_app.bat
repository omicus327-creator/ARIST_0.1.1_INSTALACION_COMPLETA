@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo No encuentro el entorno virtual. Ejecuta INSTALAR_ARIST.ps1 primero.
  pause
  exit /b 1
)
start "" /b "%~dp0.venv\Scripts\pythonw.exe" "%~dp0arist_app.py"
