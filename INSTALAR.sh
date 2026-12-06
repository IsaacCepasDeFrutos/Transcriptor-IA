#!/usr/bin/env bash
# ============================================================================
# TRANSCRIPTOR IA - INSTALADOR AUTOMATICO CON UN CLICK (Linux/macOS)
# Instala, configura y compila la aplicacion automaticamente
# ============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo
echo "======================================================================"
echo "  TRANSCRIPTOR IA - INSTALADOR AUTOMATICO"
echo "  Instalando, configurando y compilando..."
echo "======================================================================"
echo

echo "[PASO 1/2] Cerrando cualquier instancia anterior..."
pkill -f "TranscriptorIA" >/dev/null 2>&1 || true

echo "[PASO 2/2] Instalando y compilando..."
echo

if [[ ! -f "$SCRIPT_DIR/install.sh" ]]; then
    echo "[ERROR] No se encontro install.sh"
    exit 1
fi

echo "[INFO] Iniciando instalacion automatica..."
echo

bash "$SCRIPT_DIR/install.sh" --compile

if [[ ! -f "$SCRIPT_DIR/dist/TranscriptorIA/TranscriptorIA" && ! -f "$SCRIPT_DIR/dist/TranscriptorIA" ]]; then
    echo
    echo "======================================================================"
    echo "  ERROR: BINARIO NO ENCONTRADO"
    echo "======================================================================"
    echo "  La compilacion fallo. Revisa install.log para detalles."
    echo
    exit 1
fi

echo
echo "======================================================================"
echo "  INSTALACION COMPLETADA CON EXITO"
echo "======================================================================"
echo
if [[ -f "$SCRIPT_DIR/dist/TranscriptorIA/TranscriptorIA" ]]; then
    echo "  Para ejecutar la aplicacion:"
    echo "  - ./TranscriptorIA.sh"
    echo "  - O directamente: ./dist/TranscriptorIA/TranscriptorIA"
else
    echo "  Para ejecutar la aplicacion:"
    echo "  - ./TranscriptorIA.sh"
    echo "  - O directamente: ./dist/TranscriptorIA"
fi
echo
echo "======================================================================"
echo