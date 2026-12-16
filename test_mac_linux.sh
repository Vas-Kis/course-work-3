#!/bin/bash
# Тести без мікрофона. Запуск:  bash test_mac_linux.sh
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "Спершу встановіть бібліотеки:  bash install_mac_linux.sh"
  exit 1
fi
.venv/bin/python tests/test_bez_mikrofona.py
