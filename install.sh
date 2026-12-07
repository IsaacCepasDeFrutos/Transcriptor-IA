#!/usr/bin/env bash
# install.sh - Instalador Transcriptor IA para Linux/macOS
# Detecta hardware GPU, selecciona el wheel de PyTorch correcto,
# verifica CUDA con prueba real de tensor y cae a CPU si es necesario.
#
# Uso:
#   bash install.sh              # Instalacion normal
#   bash install.sh --compile    # Instalacion + compilacion con PyInstaller
#   bash install.sh --force      # Fuerza reinstalacion del venv
#   bash install.sh --cpu        # Fuerza uso de CPU aunque haya GPU
#   bash install.sh --compile-only [--onefile] [--console] [--clean]

set -euo pipefail

# ─────────────────────────────────────────
# PARAMETROS
# ─────────────────────────────────────────
FORCE_REINSTALL=false
FORCE_CPU=false
COMPILE=false
COMPILE_ONLY=false
ONEFILE=false
SHOW_CONSOLE=false
CLEAN_BUILD=false

for arg in "$@"; do
    case "$arg" in
        --force) FORCE_REINSTALL=true ;;
        --cpu)   FORCE_CPU=true ;;
        --compile) COMPILE=true ;;
        --compile-only) COMPILE_ONLY=true ;;
        --onefile) ONEFILE=true ;;
        --console) SHOW_CONSOLE=true ;;
        --clean) CLEAN_BUILD=true ;;
        --help)
            echo "Uso: bash install.sh [--force] [--cpu] [--compile]"
            echo "  --force   Eliminar y recrear el entorno virtual"
            echo "  --cpu     Forzar instalacion CPU aunque haya GPU/MPS"
            echo "  --compile Instalar y compilar con PyInstaller al finalizar"
            echo ""
            echo "Opciones de compilacion:"
            echo "  --compile-only  Solo compila (requiere venv ya instalado)"
            echo "  --onefile       Genera un binario unico (mas lento en arranque)"
            echo "  --console       Muestra consola en el binario compilado"
            echo "  --clean         Limpia build/ y dist/ antes de compilar"
            echo ""
            echo "Hardware soportado:"
            echo "  Linux  : GPU NVIDIA (cu128/cu124/cu121) o CPU"
            echo "  macOS  : Apple Silicon MPS (M1/M2/M3/M4), Mac Intel CPU"
            exit 0 ;;
    esac
done

if [[ "$COMPILE_ONLY" == true ]]; then
    COMPILE=true
fi

# ─────────────────────────────────────────
# RUTAS
# ─────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/venv"
LOG_FILE="$SCRIPT_DIR/install.log"

# La instalacion de la aplicacion y su entorno virtual debe pertenecer al
# usuario, no a root. sudo se usa mas abajo solo para dependencias del sistema.
if [[ "${EUID:-$(id -u)}" -eq 0 && -n "${SUDO_USER:-}" && "$SUDO_USER" != "root" ]]; then
    if ! command -v sudo &>/dev/null; then
        echo "[ERROR] No se puede volver al usuario $SUDO_USER: sudo no esta disponible."
        exit 1
    fi
    exec sudo -u "$SUDO_USER" -H -- \
        bash -lc 'exec "$@"' bash "$SCRIPT_DIR/install.sh" "$@"
fi

# Un intento previo con sudo puede haber dejado install.log propiedad de root.
# En ese caso conserva el log en el directorio de estado del usuario.
if ! (touch "$LOG_FILE") 2>/dev/null; then
    STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/TranscriptorIA"
    mkdir -p "$STATE_DIR"
    LOG_FILE="$STATE_DIR/install.log"
    if ! (touch "$LOG_FILE") 2>/dev/null; then
        echo "[ERROR] No se puede escribir el log de instalacion en $LOG_FILE."
        exit 1
    fi
    echo "[WARN] install.log no es escribible; se usara $LOG_FILE."
fi

if [[ "$OSTYPE" == "darwin"* ]]; then
    CONFIG_DIR="$HOME/Library/Application Support/TranscriptorIA"
else
    CONFIG_DIR="$HOME/.local/share/TranscriptorIA"
fi
CONFIG_FILE="$CONFIG_DIR/user_config.json"
ENV_FILE="$SCRIPT_DIR/.env"

# ─────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────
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

# ─────────────────────────────────────────
# UTILIDADES
# ─────────────────────────────────────────
retry() {
    local max="$1"; local delay="${2:-5}"; local name="$3"; shift 3
    for ((i=1; i<=max; i++)); do
        if "$@"; then return 0; fi
        if [[ $i -lt $max ]]; then
            log WARN "Intento $i/$max fallo ($name). Reintentando en ${delay}s..."
            sleep "$delay"
        fi
    done
    log ERROR "$name fallo despues de $max intentos"
    return 1
}

run_with_privileges() {
    if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
        "$@"
        return $?
    fi
    if command -v sudo &>/dev/null; then
        sudo "$@"
        return $?
    fi
    log ERROR "Se necesitan privilegios para ejecutar: $*"
    log INFO "Instala sudo o ejecuta este script como root para instalar dependencias del sistema."
    return 1
}

check_internet() {
    log INFO "Verificando conexion a Internet..."
    if ping -c 1 -W 3 8.8.8.8 &>/dev/null; then
        log SUCCESS "Conexion a Internet OK"
        return 0
    else
        log WARN "Sin conexion a Internet detectada. Algunas operaciones pueden fallar."
        return 1
    fi
}

# ─────────────────────────────────────────
# PYTHON
# ─────────────────────────────────────────
check_python() {
    section "VERIFICANDO PYTHON"

    # Preferir versiones con wheels amplios para PyTorch y Whisper.
    PYTHON_CMD=""
    for cmd in python3.11 python3.12 python3.13 python3.14 python3.10 python3.9 python3.8 python3; do
        if command -v "$cmd" &>/dev/null; then
            ver="$("$cmd" -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>/dev/null || true)"
            if [[ -z "$ver" ]]; then
                continue
            fi
            major="$(echo "$ver" | cut -d. -f1)"
            minor="$(echo "$ver" | cut -d. -f2)"
            if [[ "$major" -eq 3 && "$minor" -ge 8 && "$minor" -le 14 ]]; then
                PYTHON_CMD="$cmd"
                log SUCCESS "Python compatible encontrado: $cmd ($ver)"
                break
            fi
        fi
    done

    if [[ -z "$PYTHON_CMD" ]]; then
        log ERROR "No se encontro Python 3.8-3.14. Instala una version compatible, por ejemplo Python 3.11:"
        if [[ "$OSTYPE" == "linux-gnu"* ]]; then
            log INFO "  sudo apt install python3.11 python3.11-venv python3.11-dev"
        elif [[ "$OSTYPE" == "darwin"* ]]; then
            log INFO "  brew install python@3.11"
        fi
        exit 1
    fi
}

install_tkinter_support() {
    if "$PYTHON_CMD" -c "import tkinter" 2>/dev/null; then
        log SUCCESS "Tkinter disponible para $PYTHON_CMD"
        return 0
    fi

    if [[ "$OSTYPE" == "linux-gnu"* ]] && command -v apt-get &>/dev/null; then
        local python_version tk_package
        python_version="$("$PYTHON_CMD" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        tk_package="python${python_version}-tk"
        log INFO "Instalando soporte Tkinter para Python ${python_version}..."
        if ! run_with_privileges apt-get update -qq; then
            log ERROR "No se pudieron actualizar los indices de paquetes para instalar Tkinter."
            return 1
        fi
        if ! run_with_privileges apt-get install -y "$tk_package"; then
            log WARN "No se encontro $tk_package; intentando python3-tk..."
            run_with_privileges apt-get install -y python3-tk || {
                log ERROR "No se pudo instalar Tkinter. Instala $tk_package manualmente."
                return 1
            }
        fi
    else
        log ERROR "Tkinter no esta disponible para $PYTHON_CMD."
        if [[ "$OSTYPE" == "darwin"* ]]; then
            log INFO "Instala Python con soporte Tcl/Tk y vuelve a ejecutar el instalador."
        else
            log INFO "Instala el paquete Tk de la misma version de Python y vuelve a ejecutar."
        fi
        return 1
    fi

    if ! "$PYTHON_CMD" -c "import tkinter" 2>/dev/null; then
        log ERROR "Tkinter sigue sin estar disponible despues de instalar sus dependencias."
        return 1
    fi
    log SUCCESS "Tkinter instalado para Python ${python_version}"
}

# ─────────────────────────────────────────
# ENTORNO VIRTUAL
# ─────────────────────────────────────────
setup_venv() {
    section "CONFIGURANDO ENTORNO VIRTUAL"

    if [[ -d "$VENV_DIR" ]]; then
        if [[ "$FORCE_REINSTALL" == true ]]; then
            log WARN "Eliminando entorno virtual existente (--force)..."
            rm -rf "$VENV_DIR"
        elif [[ ! -x "$VENV_DIR/bin/python" ]]; then
            log WARN "Entorno virtual corrupto. Eliminando..."
            rm -rf "$VENV_DIR"
        else
            log INFO "Reutilizando entorno virtual existente"
            # shellcheck disable=SC1091
            source "$VENV_DIR/bin/activate"
            return 0
        fi
    fi

    log INFO "Creando entorno virtual en $VENV_DIR..."
    "$PYTHON_CMD" -m venv "$VENV_DIR"

    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
        log ERROR "No se pudo crear el entorno virtual."
        log INFO "Asegurate de tener instalado el modulo venv:"
        log INFO "  sudo apt install python3-venv  (Debian/Ubuntu)"
        exit 1
    fi

    log SUCCESS "Entorno virtual creado"
    # shellcheck disable=SC1091
    source "$VENV_DIR/bin/activate"
}

# ─────────────────────────────────────────
# PIP
# ─────────────────────────────────────────
update_pip() {
    section "ACTUALIZANDO HERRAMIENTAS PIP"
    log INFO "Actualizando pip, setuptools y wheel..."
    retry 3 5 "Actualizacion de pip" \
        # torch 2.12.1 requiere setuptools<82; evitar conflictos de dependencias.
        python -m pip install --upgrade pip "setuptools<82" wheel --quiet
    log SUCCESS "$(python -m pip --version)"
}

# ─────────────────────────────────────────
# DETECCION DE GPU NVIDIA
# ─────────────────────────────────────────
GPU_HAS=false
GPU_NAME=""
GPU_VRAM_MB=0
GPU_COMPUTE_CAP=""
GPU_DRIVER_VERSION=""
GPU_MAX_CUDA_VERSION=""

get_nvidia_gpu_info() {
    section "DETECTANDO HARDWARE"
    log INFO "Buscando GPUs NVIDIA..."

    if ! command -v nvidia-smi &>/dev/null; then
        log INFO "nvidia-smi no encontrado. Sin GPU NVIDIA o sin drivers."
        return 0
    fi

    # Obtener nombre, VRAM y compute capability
    local gpu_csv
    gpu_csv="$(nvidia-smi --query-gpu=name,memory.total,compute_cap \
               --format=csv,noheader,nounits 2>/dev/null || true)"

    if [[ -z "$gpu_csv" ]]; then
        log INFO "No se detectaron GPUs NVIDIA"
        return 0
    fi

    while IFS=, read -r name vram cap; do
        name="$(echo "$name" | xargs)"
        vram="$(echo "$vram" | xargs)"
        cap="$(echo  "$cap"  | xargs)"
        log SUCCESS "GPU detectada: $name (${vram} MB VRAM, compute $cap)"
        if [[ "$vram" -gt "$GPU_VRAM_MB" ]]; then
            GPU_HAS=true
            GPU_NAME="$name"
            GPU_VRAM_MB="$vram"
            GPU_COMPUTE_CAP="$cap"
        fi
    done <<< "$gpu_csv"

    # Driver y CUDA max soportada por el driver
    local smi_header
    smi_header="$(nvidia-smi 2>/dev/null | head -5 || true)"
    if [[ "$smi_header" =~ Driver\ Version:\ +([0-9.]+) ]]; then
        GPU_DRIVER_VERSION="${BASH_REMATCH[1]}"
        log INFO "Driver NVIDIA     : $GPU_DRIVER_VERSION"
    fi
    if [[ "$smi_header" =~ CUDA\ Version:\ +([0-9.]+) ]]; then
        GPU_MAX_CUDA_VERSION="${BASH_REMATCH[1]}"
        log INFO "CUDA max (driver) : $GPU_MAX_CUDA_VERSION"
    fi
}

# ─────────────────────────────────────────
# DETECCION DE CPU / APPLE SILICON
# ─────────────────────────────────────────
CPU_CORES=1
CPU_NAME=""
IS_APPLE_SILICON=false
APPLE_UNIFIED_MEM_GB=0
MACOS_VERSION=""

get_cpu_info() {
    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        CPU_CORES="$(nproc 2>/dev/null || echo 1)"
        CPU_NAME="$(grep -m1 'model name' /proc/cpuinfo 2>/dev/null | cut -d: -f2 | xargs || echo 'CPU')"

    elif [[ "$OSTYPE" == "darwin"* ]]; then
        CPU_CORES="$(sysctl -n hw.logicalcpu 2>/dev/null || echo 1)"
        MACOS_VERSION="$(sw_vers -productVersion 2>/dev/null || echo '0.0')"

        local arch; arch="$(uname -m)"
        if [[ "$arch" == "arm64" ]]; then
            IS_APPLE_SILICON=true
            # En Apple Silicon brand_string no existe -> usar hw.model (ej. "Mac14,3")
            CPU_NAME="$(sysctl -n machdep.cpu.brand_string 2>/dev/null \
                        || sysctl -n hw.model 2>/dev/null \
                        || echo 'Apple Silicon')"
            # Numero de P-cores (rendimiento), mas representativo para Whisper
            local pcores; pcores="$(sysctl -n hw.perflevel0.logicalcpu 2>/dev/null || echo '')"
            if [[ -n "$pcores" && "$pcores" -gt 0 ]]; then
                CPU_CORES="$pcores"
            fi
            # Memoria unificada en GB (compartida CPU + GPU Metal)
            local mem_bytes; mem_bytes="$(sysctl -n hw.memsize 2>/dev/null || echo 0)"
            APPLE_UNIFIED_MEM_GB=$(( mem_bytes / 1024 / 1024 / 1024 ))
            log SUCCESS "Apple Silicon detectado: $CPU_NAME"
            log INFO    "Memoria unificada       : ${APPLE_UNIFIED_MEM_GB} GB"
            log INFO    "P-cores disponibles     : $CPU_CORES"
        else
            CPU_NAME="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo 'Intel CPU')"
            log INFO "Mac Intel: $CPU_NAME"
        fi
        log INFO "macOS $MACOS_VERSION"
    fi
    log INFO "CPU: $CPU_NAME ($CPU_CORES cores)"
}

# ─────────────────────────────────────────
# SELECTOR DE WHEEL PYTORCH
# ─────────────────────────────────────────
# Devuelve la URL del index-url adecuada en PYTORCH_WHEEL_URL
PYTORCH_WHEEL_URL="cpu"

get_pytorch_wheel_url() {
    local cap="$1"        # e.g. "12.0"
    local cuda_ver="$2"   # e.g. "12.8"

    # Convertir "12.0" -> 1200, "8.6" -> 860
    local sm_int=0
    if [[ "$cap" =~ ^([0-9]+)\.([0-9]+)$ ]]; then
        sm_int=$(( BASH_REMATCH[1] * 100 + BASH_REMATCH[2] * 10 ))
    fi

    # Convertir CUDA driver "12.8" -> 128
    local cuda_driver_int=0
    if [[ "$cuda_ver" =~ ^([0-9]+)\.([0-9]+)$ ]]; then
        cuda_driver_int=$(( BASH_REMATCH[1] * 10 + BASH_REMATCH[2] ))
    fi

    # Blackwell (sm_120+) → cu128
    if [[ $sm_int -ge 1200 ]]; then
        if [[ $cuda_driver_int -ge 128 ]]; then
            log SUCCESS "GPU Blackwell (sm_$((sm_int/10))) -> PyTorch cu128"
            PYTORCH_WHEEL_URL="https://download.pytorch.org/whl/cu128"
        else
            log WARN "GPU Blackwell pero driver CUDA $cuda_ver < 12.8 -> CPU"
            PYTORCH_WHEEL_URL="cpu"
        fi
        return
    fi

    # Ada Lovelace / Hopper (sm_89-sm_90)
    if [[ $sm_int -ge 890 ]]; then
        log SUCCESS "GPU Ada/Hopper (sm_$((sm_int/10))) -> PyTorch cu124"
        PYTORCH_WHEEL_URL="https://download.pytorch.org/whl/cu124"
        return
    fi

    # Turing / Ampere (sm_70-sm_86)
    if [[ $sm_int -ge 700 ]]; then
        log SUCCESS "GPU Turing/Ampere (sm_$((sm_int/10))) -> PyTorch cu121"
        PYTORCH_WHEEL_URL="https://download.pytorch.org/whl/cu121"
        return
    fi

    # GPU antigua o sin info
    if [[ $sm_int -gt 0 ]]; then
        log WARN "GPU antigua (sm_$((sm_int/10))) -> CPU"
    fi
    PYTORCH_WHEEL_URL="cpu"
}

# ─────────────────────────────────────────
# CONFIGURACION OPTIMA
# ─────────────────────────────────────────
DEVICE="cpu"
WHISPER_MODEL="base"

select_optimal_configuration() {
    section "SELECCIONANDO CONFIGURACION OPTIMA"

    if [[ "$FORCE_CPU" == true ]]; then
        log WARN "Forzado a CPU por --cpu"
        PYTORCH_WHEEL_URL="cpu"

    # ── GPU NVIDIA (solo Linux) ──────────────────────────────────────
    elif [[ "$GPU_HAS" == true ]]; then
        get_pytorch_wheel_url "$GPU_COMPUTE_CAP" "$GPU_MAX_CUDA_VERSION"

        if [[ "$PYTORCH_WHEEL_URL" == "cpu" ]]; then
            log WARN "GPU '$GPU_NAME' NO compatible con PyTorch CUDA disponible -> CPU"
            log WARN "  Compute capability : $GPU_COMPUTE_CAP"
            log WARN "  CUDA driver max    : $GPU_MAX_CUDA_VERSION"
        else
            DEVICE="cuda"
            if   [[ $GPU_VRAM_MB -ge 16000 ]]; then WHISPER_MODEL="large";  log SUCCESS "GPU ${GPU_VRAM_MB}MB VRAM -> Modelo: large"
            elif [[ $GPU_VRAM_MB -ge 10000 ]]; then WHISPER_MODEL="medium"; log SUCCESS "GPU ${GPU_VRAM_MB}MB VRAM -> Modelo: medium"
            elif [[ $GPU_VRAM_MB -ge 6000  ]]; then WHISPER_MODEL="small";  log SUCCESS "GPU ${GPU_VRAM_MB}MB VRAM -> Modelo: small"
            elif [[ $GPU_VRAM_MB -ge 4000  ]]; then WHISPER_MODEL="base";   log SUCCESS "GPU ${GPU_VRAM_MB}MB VRAM -> Modelo: base"
            else                                     WHISPER_MODEL="tiny";   log WARN    "GPU ${GPU_VRAM_MB}MB VRAM limitada -> Modelo: tiny"
            fi
        fi

    # ── Apple Silicon MPS ────────────────────────────────────────────
    elif [[ "$IS_APPLE_SILICON" == true ]]; then
        # MPS requiere macOS 12.3+
        local macos_major macos_minor
        macos_major="$(echo "$MACOS_VERSION" | cut -d. -f1)"
        macos_minor="$(echo "$MACOS_VERSION" | cut -d. -f2)"
        if [[ $macos_major -gt 12 ]] || [[ $macos_major -eq 12 && $macos_minor -ge 3 ]]; then
            DEVICE="mps"
            log SUCCESS "Apple Silicon + macOS $MACOS_VERSION -> MPS (Metal Performance Shaders)"
            # Modelo segun memoria unificada (misma RAM para CPU y GPU)
            if   [[ $APPLE_UNIFIED_MEM_GB -ge 32 ]]; then WHISPER_MODEL="large";  log SUCCESS "${APPLE_UNIFIED_MEM_GB}GB RAM unificada -> Modelo: large"
            elif [[ $APPLE_UNIFIED_MEM_GB -ge 16 ]]; then WHISPER_MODEL="medium"; log SUCCESS "${APPLE_UNIFIED_MEM_GB}GB RAM unificada -> Modelo: medium"
            elif [[ $APPLE_UNIFIED_MEM_GB -ge 8  ]]; then WHISPER_MODEL="small";  log SUCCESS "${APPLE_UNIFIED_MEM_GB}GB RAM unificada -> Modelo: small"
            else                                          WHISPER_MODEL="base";   log WARN    "${APPLE_UNIFIED_MEM_GB}GB RAM unificada -> Modelo: base"
            fi
        else
            log WARN "Apple Silicon pero macOS $MACOS_VERSION < 12.3 -> MPS no soportado -> CPU"
        fi
    fi

    # ── Fallback CPU ─────────────────────────────────────────────────
    if [[ "$DEVICE" == "cpu" ]]; then
        log INFO "Sin aceleracion hardware valida -> CPU"
        if   [[ $CPU_CORES -ge 16 ]]; then WHISPER_MODEL="medium"; log SUCCESS "CPU potente ($CPU_CORES cores) -> Modelo: medium"
        elif [[ $CPU_CORES -ge 8  ]]; then WHISPER_MODEL="small";  log SUCCESS "CPU estandar ($CPU_CORES cores) -> Modelo: small"
        else                               WHISPER_MODEL="base";   log SUCCESS "CPU basica ($CPU_CORES cores) -> Modelo: base"
        fi
    fi

    echo ""
    echo -e "${GREEN}+-------------------------------------+${RESET}"
    echo -e "${GREEN}|  CONFIGURACION SELECCIONADA:        |${RESET}"
    printf  "${GREEN}|  - Dispositivo:   %-18s|${RESET}\n" "$DEVICE"
    printf  "${GREEN}|  - Modelo Whisper: %-17s|${RESET}\n" "$WHISPER_MODEL"
    echo -e "${GREEN}+-------------------------------------+${RESET}"
}

# ─────────────────────────────────────────
# DEPENDENCIAS CORE
# ─────────────────────────────────────────
install_core_dependencies() {
    section "INSTALANDO DEPENDENCIAS PYTHON"

    local deps=(
        "numpy:numpy"
        "tqdm:tqdm"
        "python-dotenv:dotenv"
        "ffmpeg-python:ffmpeg"
        "python-docx:docx"
        "odfpy:odf"
        "srt:srt"
    )
    local optional_deps=("tkinterdnd2:tkinterdnd2")

    if python -c 'import sys; raise SystemExit(sys.version_info < (3, 13))'; then
        deps+=("audioop-lts:audioop")
    fi
    deps+=("pydub:pydub")

    local failed_critical=()

    for entry in "${deps[@]}"; do
        local pkg="${entry%%:*}"
        local imp="${entry##*:}"
        local import_error

        log INFO "Instalando $pkg..."
        if python -m pip install --upgrade "$pkg" --quiet; then
            if import_error="$(python -W ignore -c "import $imp" 2>&1)"; then
                log SUCCESS "$pkg OK"
            else
                log WARN "$pkg instalado pero no se pudo importar $imp: $import_error"
                failed_critical+=("$pkg")
            fi
        else
            log ERROR "Fallo al instalar $pkg"
            failed_critical+=("$pkg")
        fi
    done

    for entry in "${optional_deps[@]}"; do
        local pkg="${entry%%:*}"
        local imp="${entry##*:}"
        log INFO "Instalando dependencia opcional $pkg..."
        if python -m pip install --upgrade "$pkg" --quiet &&
            python -W ignore -c "import $imp" 2>/dev/null; then
            log SUCCESS "$pkg OK"
        else
            log WARN "$pkg no disponible; la aplicacion continuara sin esta funcion opcional"
        fi
    done

    if [[ ${#failed_critical[@]} -gt 0 ]]; then
        log ERROR "Dependencias criticas fallaron: ${failed_critical[*]}"
        exit 1
    fi
    log SUCCESS "Dependencias core instaladas"
}

# ─────────────────────────────────────────
# PYTORCH
# ─────────────────────────────────────────
install_pytorch() {
    section "INSTALANDO PYTORCH ($DEVICE)"

    # Desinstalar version previa si existe
    if python -c "import torch" 2>/dev/null; then
        log WARN "PyTorch existente detectado. Eliminando para reinstalacion limpia..."
        python -m pip uninstall torch torchvision torchaudio -y --quiet 2>/dev/null || true
    fi

    # ── macOS: instalacion desde PyPI estandar (soporta Intel + Apple Silicon) ──
    if [[ "$OSTYPE" == "darwin"* ]]; then
        log INFO "Instalando PyTorch para macOS (wheel universal de PyPI)..."
        log INFO "Esta operacion puede tardar varios minutos..."
        retry 2 10 "Instalacion de PyTorch macOS" \
            python -m pip install torch torchvision torchaudio --no-cache-dir --quiet

    # ── Linux: wheel especifico segun GPU ────────────────────────────────────────
    else
        local index_url
        if [[ "$DEVICE" == "cuda" && "$PYTORCH_WHEEL_URL" != "cpu" ]]; then
            index_url="$PYTORCH_WHEEL_URL"
        else
            index_url="https://download.pytorch.org/whl/cpu"
        fi
        local cuda_label
        if [[ "$index_url" =~ cu([0-9]+)$ ]]; then
            cuda_label="CUDA ${BASH_REMATCH[1]}"
        else
            cuda_label="CPU-only"
        fi
        log INFO "Instalando PyTorch [$cuda_label] desde: $index_url"
        log INFO "Esta operacion puede tardar varios minutos..."
        retry 2 10 "Instalacion de PyTorch" \
            python -m pip install torch torchvision torchaudio \
                --index-url "$index_url" \
                --no-cache-dir --quiet
    fi

    # Verificar importacion basica
    local torch_ver
    torch_ver="$(python -c 'import torch; print(torch.__version__)' 2>&1)"
    if [[ $? -ne 0 ]]; then
        log ERROR "PyTorch no se pudo importar tras la instalacion"
        exit 1
    fi
    log SUCCESS "PyTorch $torch_ver instalado"

    # ── Verificacion REAL de MPS (Apple Silicon) ─────────────────────────────────
    if [[ "$DEVICE" == "mps" ]]; then
        log INFO "Verificando compatibilidad MPS (Metal Performance Shaders)..."
        local mps_result
        mps_result="$(python 2>&1 <<'PYEOF'
import sys, warnings
warnings.filterwarnings('ignore')
try:
    import torch
    if not torch.backends.mps.is_built():
        print('MPS_NOT_BUILT')
        sys.exit(1)
    if not torch.backends.mps.is_available():
        print('MPS_NOT_AVAILABLE')
        sys.exit(1)
    t = torch.zeros(4, device='mps')
    r = (t + 1).sum().item()
    print('MPS_OK')
except Exception as e:
    print(f'MPS_FAIL:{e}')
    sys.exit(2)
PYEOF
)"
        if [[ "$mps_result" == "MPS_OK" ]]; then
            log SUCCESS "MPS funcional en Apple Silicon"
        else
            log WARN "MPS no disponible: $mps_result"
            log WARN "La aplicacion usara CPU automaticamente."
            DEVICE="cpu"
            if   [[ $CPU_CORES -ge 16 ]]; then WHISPER_MODEL="medium"
            elif [[ $CPU_CORES -ge 8  ]]; then WHISPER_MODEL="small"
            else                               WHISPER_MODEL="base"
            fi
            log WARN "Configuracion ajustada: Device=cpu, Modelo=$WHISPER_MODEL"
        fi
    fi

    # ── Verificacion REAL de CUDA (Linux GPU NVIDIA) ─────────────────────────────
    if [[ "$DEVICE" == "cuda" ]]; then
        log INFO "Verificando compatibilidad REAL de CUDA (prueba de tensor)..."
        local cuda_result
        cuda_result="$(python 2>&1 <<'PYEOF'
import sys, warnings
warnings.filterwarnings('ignore')
try:
    import torch
    if not torch.cuda.is_available():
        print('CUDA_NOT_AVAILABLE')
        sys.exit(1)
    device_name = torch.cuda.get_device_name(0)
    t = torch.zeros(4, device='cuda')
    r = (t + 1).sum().item()
    print(f'CUDA_OK:{device_name}')
except Exception as e:
    print(f'CUDA_FAIL:{e}')
    sys.exit(2)
PYEOF
)"
        if [[ "$cuda_result" =~ CUDA_OK:(.+) ]]; then
            log SUCCESS "CUDA funcional en: ${BASH_REMATCH[1]}"
        elif [[ "$cuda_result" =~ CUDA_FAIL:(.+) ]]; then
            log WARN "CUDA no compatible con este PyTorch: ${BASH_REMATCH[1]}"
            log WARN "La aplicacion usara CPU automaticamente."
            log INFO "Reinstalando PyTorch CPU-only para ahorrar espacio..."
            python -m pip uninstall torch torchvision torchaudio -y --quiet 2>/dev/null || true
            retry 2 10 "Instalacion PyTorch CPU fallback" \
                python -m pip install torch torchvision torchaudio \
                    --index-url "https://download.pytorch.org/whl/cpu" \
                    --no-cache-dir --quiet
            log SUCCESS "PyTorch CPU-only instalado como fallback"
            DEVICE="cpu"
            if   [[ $CPU_CORES -ge 16 ]]; then WHISPER_MODEL="medium"
            elif [[ $CPU_CORES -ge 8  ]]; then WHISPER_MODEL="small"
            else                               WHISPER_MODEL="base"
            fi
            log WARN "Configuracion ajustada: Device=cpu, Modelo=$WHISPER_MODEL"
        else
            log WARN "CUDA no disponible: $cuda_result"
        fi
    fi
}

# ─────────────────────────────────────────
# WHISPER
# ─────────────────────────────────────────
install_whisper() {
    section "INSTALANDO OPENAI WHISPER"
    log INFO "Instalando openai-whisper..."
    retry 2 10 "Instalacion de Whisper" \
        python -m pip install -U openai-whisper --quiet
    local whisper_ver
    whisper_ver="$(python -c 'import whisper; print(whisper.__version__)' 2>&1)"
    if [[ $? -ne 0 ]]; then
        log ERROR "No se pudo verificar la instalacion de Whisper"
        exit 1
    fi
    log SUCCESS "Whisper instalado (version: $whisper_ver)"
}

# ─────────────────────────────────────────
# FFMPEG
# ─────────────────────────────────────────
install_ffmpeg() {
    section "INSTALANDO FFMPEG"

    # Comprobar si ya está disponible
    if command -v ffmpeg &>/dev/null; then
        local ver; ver="$(ffmpeg -version 2>&1 | head -1)"
        log SUCCESS "FFmpeg ya disponible: $ver"
        return 0
    fi

    log INFO "FFmpeg no encontrado. Instalando via gestor de paquetes..."

    if [[ "$OSTYPE" == "linux-gnu"* ]]; then
        # Intentar con apt (Debian/Ubuntu)
        if command -v apt-get &>/dev/null; then
            log INFO "Usando apt-get..."
            run_with_privileges apt-get update -qq
            run_with_privileges apt-get install -y ffmpeg
        # Intentar con dnf (Fedora/RHEL) - necesita RPM Fusion
        elif command -v dnf &>/dev/null; then
            log INFO "Usando dnf..."
            run_with_privileges dnf install -y ffmpeg
        # Intentar con pacman (Arch)
        elif command -v pacman &>/dev/null; then
            log INFO "Usando pacman..."
            run_with_privileges pacman -Sy --noconfirm ffmpeg
        # Intentar con snap como ultimo recurso
        elif command -v snap &>/dev/null; then
            log WARN "Usando snap (puede ser lento la primera vez)..."
            run_with_privileges snap install ffmpeg
        else
            log ERROR "No se encontro gestor de paquetes compatible."
            log INFO "Instala FFmpeg manualmente: https://ffmpeg.org/download.html"
            exit 1
        fi

    elif [[ "$OSTYPE" == "darwin"* ]]; then
        if command -v brew &>/dev/null; then
            log INFO "Usando Homebrew..."
            brew install ffmpeg
        else
            log ERROR "Homebrew no encontrado. Instalalo primero:"
            log INFO "  /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
            log INFO "Luego ejecuta:  brew install ffmpeg"
            exit 1
        fi
    else
        log ERROR "Sistema operativo no soportado: $OSTYPE"
        exit 1
    fi

    # Verificar que quedó instalado
    if command -v ffmpeg &>/dev/null; then
        log SUCCESS "FFmpeg instalado correctamente"
    else
        log ERROR "FFmpeg no quedó disponible tras la instalacion"
        exit 1
    fi
}

# ─────────────────────────────────────────
# GUARDAR CONFIGURACION
# ─────────────────────────────────────────
save_configuration() {
    section "GUARDANDO CONFIGURACION"
    mkdir -p "$CONFIG_DIR"

    cat > "$ENV_FILE" <<ENV
# Configuracion generada automaticamente por install.sh
# Fecha: $(date '+%Y-%m-%d %H:%M:%S')
WHISPER_DEVICE=$DEVICE
WHISPER_MODEL=$WHISPER_MODEL
ENV

    cat > "$CONFIG_FILE" <<JSON
{
    "model": "$WHISPER_MODEL",
    "format": "TXT",
    "style": "PLAIN",
    "fast_mode": false,
    "segment_videos": false,
    "language": "auto",
    "temperature": 0.0,
    "beam_size": 5
}
JSON
    log SUCCESS "Configuracion runtime guardada en $ENV_FILE"
    log SUCCESS "Configuracion de usuario guardada en $CONFIG_FILE"
    log INFO "  Dispositivo  : $DEVICE"
    log INFO "  Modelo Whisper: $WHISPER_MODEL"
}

# ─────────────────────────────────────────
# VERIFICACION FINAL
# ─────────────────────────────────────────
test_installation() {
    section "VERIFICACION FINAL"
    local all_ok=true

    # Python
    if python -c "import sys; assert sys.version_info >= (3, 8)" 2>/dev/null; then
        log SUCCESS "Python: OK"
    else
        log ERROR "Python: FALLO"; all_ok=false
    fi

    # PyTorch
    local tv; tv="$(python -c 'import torch; print(torch.__version__)' 2>/dev/null || echo '')"
    if [[ -n "$tv" ]]; then
        log SUCCESS "PyTorch: $tv"
    else
        log ERROR "PyTorch: FALLO"; all_ok=false
    fi

    # Whisper
    local wv; wv="$(python -c 'import whisper; print(whisper.__version__)' 2>/dev/null || echo '')"
    if [[ -n "$wv" ]]; then
        log SUCCESS "Whisper: $wv"
    else
        log ERROR "Whisper: FALLO"; all_ok=false
    fi

    # Acelerador hardware
    if [[ "$DEVICE" == "mps" ]]; then
        local mps_ok; mps_ok="$(python -c 'import torch; print(torch.backends.mps.is_available())' 2>/dev/null || echo 'False')"
        if [[ "$mps_ok" == "True" ]]; then
            log SUCCESS "MPS (Apple Silicon): OK"
        else
            log WARN "MPS: no disponible (usara CPU)"
        fi
    elif [[ "$DEVICE" == "cuda" ]]; then
        local cuda_ok; cuda_ok="$(python -c 'import torch; print(torch.cuda.is_available())' 2>/dev/null || echo 'False')"
        if [[ "$cuda_ok" == "True" ]]; then
            log SUCCESS "CUDA: OK"
        else
            log WARN "CUDA: no disponible"
        fi
    fi

    # FFmpeg
    if command -v ffmpeg &>/dev/null; then
        log SUCCESS "FFmpeg: $(ffmpeg -version 2>&1 | head -1 | cut -d' ' -f1-3)"
    else
        log ERROR "FFmpeg: FALLO"; all_ok=false
    fi

    # Dependencias core
    for imp in numpy tqdm dotenv ffmpeg pydub docx odf srt; do
        if python -W ignore -c "import $imp" 2>/dev/null; then
            log SUCCESS "Modulo $imp: OK"
        else
            log WARN "Modulo $imp: no encontrado"
        fi
    done

    "$all_ok"
}

# ─────────────────────────────────────────
# RESUMEN FINAL
# ─────────────────────────────────────────
show_summary() {
    local success="$1"
    echo ""
    if "$success"; then
        echo -e "${GREEN}╔══════════════════════════════════════════╗${RESET}"
        echo -e "${GREEN}║   INSTALACION COMPLETADA CON EXITO       ║${RESET}"
        echo -e "${GREEN}╠══════════════════════════════════════════╣${RESET}"
        printf  "${GREEN}║  Dispositivo  : %-26s║${RESET}\n" "$DEVICE"
        printf  "${GREEN}║  Modelo Whisper: %-25s║${RESET}\n" "$WHISPER_MODEL"
        echo -e "${GREEN}╠══════════════════════════════════════════╣${RESET}"
        echo -e "${GREEN}║  Para ejecutar la aplicacion:            ║${RESET}"
        echo -e "${GREEN}║    source venv/bin/activate              ║${RESET}"
        echo -e "${GREEN}║    python main.py                        ║${RESET}"
        echo -e "${GREEN}╚══════════════════════════════════════════╝${RESET}"
    else
        echo -e "${YELLOW}╔══════════════════════════════════════════╗${RESET}"
        echo -e "${YELLOW}║  INSTALACION COMPLETADA CON ADVERTENCIAS ║${RESET}"
        echo -e "${YELLOW}║  Revisa install.log para mas detalles    ║${RESET}"
        echo -e "${YELLOW}╚══════════════════════════════════════════╝${RESET}"
    fi
    log INFO "Log completo en: $LOG_FILE"
}

# ─────────────────────────────────────────
# COMPILACION (PYINSTALLER)
# ─────────────────────────────────────────
install_pyinstaller() {
    section "VERIFICANDO PYINSTALLER"

    if python -c "import pyinstaller; print(pyinstaller.__version__)" >/dev/null 2>&1; then
        local version
        version="$(python -c "import pyinstaller; print(pyinstaller.__version__)" 2>/dev/null || echo "?")"
        log INFO "PyInstaller ya instalado (version: $version)"
        return 0
    fi

    log INFO "Instalando PyInstaller..."
    retry 2 10 "Instalacion de PyInstaller" \
        python -m pip install --upgrade pyinstaller --quiet
    log SUCCESS "PyInstaller instalado correctamente"
}

clean_old_build() {
    section "LIMPIANDO COMPILACIONES ANTERIORES"
    if [[ -d "$SCRIPT_DIR/dist" ]]; then
        rm -rf "$SCRIPT_DIR/dist"
        log INFO "Eliminado: dist/"
    fi
    if [[ -d "$SCRIPT_DIR/build" ]]; then
        rm -rf "$SCRIPT_DIR/build"
        log INFO "Eliminado: build/"
    fi
    log SUCCESS "Limpieza completada"
}

build_executable() {
    section "INICIANDO COMPILACION A EJECUTABLE"

    local app_name="TranscriptorIA"
    local add_data_sep=":"

    local args=(
        "--name=$app_name"
        "--noconfirm"
    )

    if [[ "$ONEFILE" == true ]]; then
        args+=("--onefile")
        log INFO "Modo: Un solo binario"
    else
        args+=("--onedir")
        log INFO "Modo: Directorio con binario y dependencias"
    fi

    if [[ "$SHOW_CONSOLE" == true ]]; then
        args+=("--console")
        log INFO "Consola: Visible"
    else
        args+=("--windowed")
        log INFO "Consola: Oculta (GUI)"
    fi

    # Recursos necesarios para ejecución en binario
    if [[ -d "$SCRIPT_DIR/ffmpeg" ]]; then
        args+=("--add-data=$SCRIPT_DIR/ffmpeg${add_data_sep}ffmpeg")
    fi
    if [[ -f "$SCRIPT_DIR/.env" ]]; then
        args+=("--add-data=$SCRIPT_DIR/.env${add_data_sep}.")
    fi

    # Assets de Whisper
    local whisper_assets
    whisper_assets="$(python - <<'PYEOF'
import os
try:
    import whisper
    base = os.path.dirname(whisper.__file__)
    assets = os.path.join(base, 'assets')
    print(assets if os.path.isdir(assets) else '')
except Exception:
    print('')
PYEOF
)"
    if [[ -n "$whisper_assets" ]]; then
        args+=("--add-data=$whisper_assets${add_data_sep}whisper/assets")
        log INFO "Assets de Whisper encontrados"
    fi

    local hidden_imports=(
        whisper torch torchaudio torchvision tkinter tkinterdnd2 pydub numpy tqdm dotenv docx odf srt ffmpeg
        numba llvmlite numba.core numba.core.typing numba.core.typing.typeof
    )
    local exclude_modules=(matplotlib pytest IPython jupyter)

    for mod in "${hidden_imports[@]}"; do
        args+=("--hidden-import=$mod")
    done
    for mod in "${exclude_modules[@]}"; do
        args+=("--exclude-module=$mod")
    done

    args+=("$SCRIPT_DIR/main.py")

    log INFO "Ejecutando PyInstaller..."
    pyinstaller "${args[@]}"
    log SUCCESS "PyInstaller completado exitosamente"
}

test_compiled_executable() {
    local exe_path
    if [[ "$ONEFILE" == true ]]; then
        exe_path="$SCRIPT_DIR/dist/TranscriptorIA"
    else
        exe_path="$SCRIPT_DIR/dist/TranscriptorIA/TranscriptorIA"
    fi

    log INFO "Verificando binario compilado..."
    if [[ ! -f "$exe_path" ]]; then
        log ERROR "No se encontro el binario esperado: $exe_path"
        return 1
    fi

    chmod +x "$exe_path" 2>/dev/null || true
    local size_mb
    size_mb="$(du -m "$exe_path" | awk '{print $1}')"
    log SUCCESS "Binario creado: $exe_path (${size_mb} MB)"
    return 0
}

create_launcher() {
    # Equivalente funcional al acceso directo de Windows, usando script lanzador
    local launcher="$SCRIPT_DIR/TranscriptorIA.sh"
    local target
    if [[ "$ONEFILE" == true ]]; then
        target="$SCRIPT_DIR/dist/TranscriptorIA"
    else
        target="$SCRIPT_DIR/dist/TranscriptorIA/TranscriptorIA"
    fi

    cat > "$launcher" <<EOF
#!/usr/bin/env bash
set -e
"$target" "\$@"
EOF
    chmod +x "$launcher"
    log SUCCESS "Lanzador creado: $launcher"
}

create_desktop_entry() {
    # Crea acceso directo .desktop en Linux (menu y, si existe, escritorio)
    if [[ "$OSTYPE" != "linux-gnu"* ]]; then
        return 0
    fi

    local launcher="$SCRIPT_DIR/TranscriptorIA.sh"
    if [[ ! -f "$launcher" ]]; then
        log WARN "No se puede crear .desktop: lanzador no encontrado"
        return 1
    fi

    local app_dir="$HOME/.local/share/applications"
    local desktop_file="$app_dir/transcriptor-ia.desktop"
    local desktop_dir="$HOME/Desktop"
    local desktop_copy="$desktop_dir/TranscriptorIA.desktop"
    local icon_value="audio-x-generic"

    # Si existe icono PNG local, usarlo
    if [[ -f "$SCRIPT_DIR/icon.png" ]]; then
        icon_value="$SCRIPT_DIR/icon.png"
    fi

    mkdir -p "$app_dir"

    cat > "$desktop_file" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=Transcriptor IA
Comment=Transcripcion local de audio y video con OpenAI Whisper
Exec="$launcher" %F
Icon=$icon_value
Terminal=false
Categories=AudioVideo;Utility;
MimeType=audio/mpeg;audio/mp3;audio/wav;audio/x-wav;audio/flac;audio/ogg;audio/opus;audio/mp4;audio/x-m4a;audio/aac;audio/x-aiff;audio/amr;audio/ac3;video/mp4;video/quicktime;video/x-matroska;video/x-msvideo;video/x-ms-wmv;video/x-flv;video/webm;video/mpeg;video/3gpp;video/mp2t;
StartupNotify=true
EOF

    chmod +x "$desktop_file" 2>/dev/null || true
    log SUCCESS "Archivo .desktop creado: $desktop_file"

    # Copia opcional al escritorio del usuario
    if [[ -d "$desktop_dir" ]]; then
        cp "$desktop_file" "$desktop_copy"
        chmod +x "$desktop_copy" 2>/dev/null || true
        log SUCCESS "Acceso directo en Escritorio: $desktop_copy"
    fi

    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$app_dir" >/dev/null 2>&1 || true
    fi
}

start_compilation() {
    local compile_start
    compile_start="$(date +%s)"

    install_pyinstaller
    if [[ "$CLEAN_BUILD" == true ]]; then
        clean_old_build
    fi
    build_executable

    if test_compiled_executable; then
        create_launcher
        create_desktop_entry || true
        local compile_end duration
        compile_end="$(date +%s)"
        duration=$((compile_end - compile_start))
        section "COMPILACION COMPLETADA CON EXITO"
        log SUCCESS "Duracion compilacion: ${duration}s"
        if [[ "$ONEFILE" == true ]]; then
            log INFO "Ejecutar: $SCRIPT_DIR/dist/TranscriptorIA"
        else
            log INFO "Ejecutar: $SCRIPT_DIR/dist/TranscriptorIA/TranscriptorIA"
        fi
        log INFO "O usar lanzador: $SCRIPT_DIR/TranscriptorIA.sh"
        if [[ "$OSTYPE" == "linux-gnu"* ]]; then
            log INFO "Atajo Linux: ~/.local/share/applications/transcriptor-ia.desktop"
        fi
        return 0
    fi

    log ERROR "La compilacion no produjo un binario valido"
    return 1
}

# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────
main() {
    # Iniciar log
    {
        echo "$(printf '=%.0s' {1..70})"
        echo "  Transcriptor IA - Instalacion Linux/macOS"
        echo "  Fecha: $(date '+%Y-%m-%d %H:%M:%S')"
        echo "$(printf '=%.0s' {1..70})"
    } >> "$LOG_FILE"

    check_internet || true   # Advertencia, no fatal

    if [[ "$COMPILE_ONLY" == true ]]; then
        section "MODO SOLO COMPILACION"
        if [[ ! -x "$VENV_DIR/bin/python" ]]; then
            log ERROR "No existe entorno virtual en $VENV_DIR. Ejecuta primero: bash install.sh"
            exit 1
        fi
        # shellcheck disable=SC1091
        source "$VENV_DIR/bin/activate"
        if start_compilation; then
            exit 0
        else
            exit 1
        fi
    fi

    # 1. Python
    check_python

    # 2. Tkinter es parte de Python, pero en Linux suele distribuirse aparte.
    install_tkinter_support

    # 3. Entorno virtual (activa dentro)
    setup_venv

    # 4. Pip actualizado
    update_pip

    # 4. Detectar hardware
    get_nvidia_gpu_info
    get_cpu_info

    # 5. Seleccionar configuracion optima
    select_optimal_configuration

    # 6. Dependencias core
    install_core_dependencies

    # 7. PyTorch (wheel correcto + verificacion real de CUDA)
    install_pytorch

    # 8. Whisper
    install_whisper

    # 9. FFmpeg
    install_ffmpeg

    # 10. Guardar config
    save_configuration

    # 11. Verificacion final
    if test_installation; then
        show_summary true
    else
        show_summary false
        exit 1
    fi

    if [[ "$COMPILE" == true ]]; then
        if ! start_compilation; then
            log ERROR "Instalacion OK, pero compilacion fallida"
            exit 1
        fi
    fi
}

main "$@"
