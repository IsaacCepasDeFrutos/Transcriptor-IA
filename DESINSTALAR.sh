#!/usr/bin/env bash
# Wrapper simple para desinstalación en Linux/macOS

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -f "$SCRIPT_DIR/uninstall.sh" ]]; then
    echo "[ERROR] No se encontró uninstall.sh"
    exit 1
fi

chmod +x "$SCRIPT_DIR/uninstall.sh" 2>/dev/null || true
exec bash "$SCRIPT_DIR/uninstall.sh" "$@"
