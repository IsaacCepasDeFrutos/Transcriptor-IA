#!/usr/bin/env bash

set -e

echo "Instalando entorno virtual…"
python3 -m venv venv
source venv/bin/activate

echo "Actualizando pip…"
pip install --upgrade pip

echo "Instalando dependencias Python…"
pip install -r requirements.txt

echo ""
echo "Instalando FFmpeg…"

# Linux
if [[ "$OSTYPE" == "linux-gnu"* ]]; then
    sudo apt update
    sudo apt install -y ffmpeg
fi

# macOS
if [[ "$OSTYPE" == "darwin"* ]]; then
    if command -v brew > /dev/null; then
        brew install ffmpeg
    else
        echo "Homebrew no encontrado. Instalalo desde https://brew.sh"
    fi
fi

echo ""
echo "¡Instalación completada!"
echo "Activa el entorno virtual con: source venv/bin/activate"
