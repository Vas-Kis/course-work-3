@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Встановлення ImprovCapture (один раз) ===
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo Не знайдено Python 3.12. Встановіть його з python.org (див. ІНСТРУКЦІЯ.md, крок 1^).
  pause
  exit /b 1
)
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 goto fail
.venv\Scripts\python -m pip install --no-deps basic-pitch==0.4.0
if errorlevel 1 goto fail
.venv\Scripts\python -m pip install --no-deps tinysoundfont==0.3.7
if errorlevel 1 goto fail
echo.
echo === Готово! Тепер запускайте run_windows.bat ===
pause
exit /b 0
:fail
echo.
echo Щось пішло не так. Скопіюйте текст вище і надішліть Claude.
pause
exit /b 1
