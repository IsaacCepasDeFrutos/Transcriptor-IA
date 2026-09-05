#!/usr/bin/env bash
# uninstall.sh - Desinstalador completo Transcriptor IA para Linux/macOS
# Limpia entorno virtual, artefactos compilados, accesos directos, config/cache/modelos.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="$SCRIPT_DIR/uninstall.log"
START_TS="$(date +%s)"

ITEMS_REMOVED=()
ITEMS_FAILED=()

RED='\033[0;31m'; YELLOW='\033[1;33m'; GREEN='\033[0;32m'
CYAN='\033[0;36m'; MAGENTA='\033[0;35m'; RESET='\033[0m'

log() {
    local level="${1:-INFO}"
    local msg="$2"
    local ts; ts="$(date '+%Y-%m-%d %H:%M:%S')"
    local line="[$ts][$level] $msg"
    case "$level" in
        INFO)    echo -e "${CYAN}${line}${RESET}" ;;
        WARN)    echo -e "${YELLOW}${line}${RESET}" ;;
        ERROR)   echo -e "${RED}${line}${RESET}" ;;
        SUCCESS) echo -e "${GREEN}${line}${RESET}" ;;
        *)       echo -e "${line}" ;;
    esac
    echo "$line" >> "$LOG_FILE"
}

section() {
    echo -e "\n${MAGENTA}$(printf '=%.0s' {1..70})${RESET}"
    echo -e "${MAGENTA}  $1${RESET}"
    echo -e "${MAGENTA}$(printf '=%.0s' {1..70})${RESET}"
    log INFO "$1"
}

remove_path() {
    local path="$1"
    local label="$2"
    if [[ -e "$path" ]]; then
        if rm -rf "$path" 2>/dev/null; then
            log SUCCESS "Eliminado: $path"
            ITEMS_REMOVED+=("$label")
        else
            log WARN "No se pudo eliminar: $path"
            ITEMS_FAILED+=("$label")
        fi
    fi
}

remove_virtualenv() {
    section "ELIMINANDO ENTORNO VIRTUAL"
    remove_path "$SCRIPT_DIR/venv" "Entorno virtual (venv/)"
}

remove_local_ffmpeg() {
    section "ELIMINANDO FFMPEG LOCAL"
    remove_path "$SCRIPT_DIR/ffmpeg" "FFmpeg local (ffmpeg/)"
}

remove_build_artifacts() {
    section "ELIMINANDO ARTEFACTOS COMPILADOS"
    remove_path "$SCRIPT_DIR/dist" "Compilados (dist/)"
    remove_path "$SCRIPT_DIR/build" "Build temporal (build/)"
    remove_path "$SCRIPT_DIR/TranscriptorIA.spec" "Spec de PyInstaller"
    remove_path "$SCRIPT_DIR/TranscriptorIA.sh" "Lanzador local (TranscriptorIA.sh)"
    remove_path "$SCRIPT_DIR/Transcriptor IA.lnk" "Acceso directo Windows (.lnk)"
}

remove_project_config() {
    section "ELIMINANDO CONFIGURACION DEL PROYECTO"
    remove_path "$SCRIPT_DIR/.env" "Archivo .env"
    remove_path "$SCRIPT_DIR/user_config.json" "user_config.json local"
}

remove_linux_desktop_entries() {
    section "ELIMINANDO ACCESOS DIRECTOS LINUX"
    remove_path "$HOME/.local/share/applications/transcriptor-ia.desktop" "Entrada de menu (.desktop)"
    remove_path "$HOME/Desktop/TranscriptorIA.desktop" "Acceso directo en escritorio"
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
    fi
}

remove_user_data() {
    section "ELIMINANDO DATOS DE USUARIO"
    remove_path "$HOME/.local/share/TranscriptorIA" "Datos usuario (~/.local/share/TranscriptorIA)"
    remove_path "$HOME/.config/TranscriptorIA" "Config usuario (~/.config/TranscriptorIA)"
    remove_path "$HOME/Library/Application Support/TranscriptorIA" "Datos usuario macOS (~/Library/Application Support/TranscriptorIA)"
}

remove_caches_optional() {
    section "LIMPIEZA OPCIONAL DE CACHES"

    read -r -p "Eliminar modelos/caché de Whisper (~/.cache/whisper)? (S/N): " resp_whisper
    if [[ "$resp_whisper" =~ ^[Ss]$ ]]; then
        remove_path "$HOME/.cache/whisper" "Modelos Whisper (~/.cache/whisper)"
    else
        log INFO "Modelos Whisper conservados"
    fi

    read -r -p "Eliminar caché de pip? (S/N): " resp_pip
    if [[ "$resp_pip" =~ ^[Ss]$ ]]; then
        if command -v python >/dev/null 2>&1; then
            if python -m pip cache purge >/dev/null 2>&1; then
                log SUCCESS "Cache de pip eliminada"
                ITEMS_REMOVED+=("Cache de pip")
            else
                log WARN "No se pudo limpiar cache de pip"
                ITEMS_FAILED+=("Cache de pip")
            fi
        else
            log WARN "Python no disponible en PATH; se omite cache de pip"
        fi
    else
        log INFO "Cache de pip conservada"
    fi
}

remove_logs_and_temp() {
    section "ELIMINANDO LOGS Y TEMPORALES"
    remove_path "$SCRIPT_DIR/install.log" "Log de instalacion"
    remove_path "$SCRIPT_DIR/uninstall.log" "Log de desinstalacion"
    remove_path "$SCRIPT_DIR/temp_segment.wav" "Temporal temp_segment.wav"

    while IFS= read -r -d '' pyc; do
        remove_path "$pyc" "__pycache__"
    done < <(find "$SCRIPT_DIR" -type d -name '__pycache__' -print0 2>/dev/null || true)
}

show_summary() {
    local end_ts duration
    end_ts="$(date +%s)"
    duration=$((end_ts - START_TS))

    echo
    echo -e "${CYAN}$(printf '=%.0s' {1..70})${RESET}"
    if [[ ${#ITEMS_FAILED[@]} -eq 0 ]]; then
        echo -e "${GREEN}  DESINSTALACION COMPLETADA${RESET}"
    else
        echo -e "${YELLOW}  DESINSTALACION COMPLETADA CON ADVERTENCIAS${RESET}"
    fi
    echo -e "${CYAN}$(printf '=%.0s' {1..70})${RESET}"
    echo -e "${CYAN}Duracion: ${duration}s${RESET}"
    echo -e "${CYAN}Items eliminados: ${#ITEMS_REMOVED[@]}${RESET}"
    echo -e "${CYAN}Items con error: ${#ITEMS_FAILED[@]}${RESET}"

    if [[ ${#ITEMS_REMOVED[@]} -gt 0 ]]; then
        echo -e "\n${GREEN}ELIMINADOS:${RESET}"
        for item in "${ITEMS_REMOVED[@]}"; do
            echo "  - $item"
        done
    fi

    if [[ ${#ITEMS_FAILED[@]} -gt 0 ]]; then
        echo -e "\n${RED}NO ELIMINADOS:${RESET}"
        for item in "${ITEMS_FAILED[@]}"; do
            echo "  - $item"
        done
    fi

    log INFO "Log completo en: $LOG_FILE"
}

main() {
    {
        echo "$(printf '=%.0s' {1..70})"
        echo "  Transcriptor IA - Log de Desinstalacion Linux/macOS"
        echo "  Fecha: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "$(printf '=%.0s' {1..70})"
    } >> "$LOG_FILE"

    echo
    echo -e "${MAGENTA}$(printf '=%.0s' {1..70})${RESET}"
    echo -e "${MAGENTA}  TRANSCRIPTOR IA - DESINSTALADOR${RESET}"
    echo -e "${MAGENTA}  Linux/macOS${RESET}"
    echo -e "${MAGENTA}$(printf '=%.0s' {1..70})${RESET}"

    echo
    echo "ADVERTENCIA: Este script eliminará entorno, compilados, atajos, config y caches opcionales."
    read -r -p "Continuar con la desinstalación? (S/N): " confirmation
    if [[ ! "$confirmation" =~ ^[Ss]$ ]]; then
        log INFO "Desinstalación cancelada por el usuario"
        exit 0
    fi

    remove_virtualenv
    remove_local_ffmpeg
    remove_build_artifacts
    remove_project_config
    remove_linux_desktop_entries
    remove_user_data
    remove_logs_and_temp
    remove_caches_optional

    show_summary

    if [[ ${#ITEMS_FAILED[@]} -gt 0 ]]; then
        exit 1
    fi
}

main "$@"
