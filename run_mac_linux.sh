#!/bin/bash
# Запуск ImprovCapture:  bash run_mac_linux.sh
cd "$(dirname "$0")" || exit 1
.venv/bin/python app.py
