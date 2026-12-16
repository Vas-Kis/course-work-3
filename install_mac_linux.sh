#!/bin/bash
# Встановлення ImprovCapture (один раз). Запуск:  bash install_mac_linux.sh
cd "$(dirname "$0")" || exit 1
PY=python3.12
if ! command -v $PY >/dev/null 2>&1; then
  echo "Не знайдено python3.12. Встановіть Python 3.12 (див. INSTRUCTION.md, крок 1)."
  exit 1
fi
set -e
$PY -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-deps basic-pitch==0.4.0
.venv/bin/python -m pip install --no-deps tinysoundfont==0.3.7
echo
echo "=== Готово! Тепер запускайте:  bash run_mac_linux.sh ==="
