@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Тести без мікрофона.
if not exist .venv\Scripts\python.exe (
  echo Спершу встановіть бібліотеки: install_windows.bat
  pause
  exit /b 1
)
set PYTHONIOENCODING=utf-8
.venv\Scripts\python tests\test_bez_mikrofona.py
pause
