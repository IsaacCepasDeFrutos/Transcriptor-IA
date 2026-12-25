#!/usr/bin/env bash
# Pruebas aisladas de la deteccion de GPU y la instalacion de PyTorch de install.sh.
# No usan red, GPU ni el entorno virtual real: nvidia-smi es un shim en un PATH
# temporal y python es una funcion que simula pip y transcribe.device.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
for fn in trim nvidia_cuda_version_from_text nvidia_driver_version_from_text cuda_version_for_driver \
          get_nvidia_gpu_info get_pytorch_wheel_url use_cpu_configuration install_cpu_pytorch \
          check_accelerator install_pytorch verify_whisper_accelerator; do
    source <(sed -n "/^$fn() {\$/,/^}\$/p" "$ROOT/install.sh")
    declare -F "$fn" >/dev/null || { echo "No se encontro $fn en install.sh" >&2; exit 1; }
done
# save_configuration contiene un heredoc JSON con "}" en la columna 0: se extrae hasta la seccion siguiente
source <(sed -n '/^save_configuration() {$/,/^# VERIFICACION FINAL$/p' "$ROOT/install.sh")
declare -F save_configuration >/dev/null || { echo "No se encontro save_configuration en install.sh" >&2; exit 1; }
source <(grep -E '^PYTORCH_(INDEX_BASE|CPU_URL)=' "$ROOT/install.sh")

fail() { echo "FALLO: $*" >&2; exit 1; }
expect() { [[ "$2" == "$3" ]] || fail "$1: se esperaba '$3' y se obtuvo '$2'"; }
LOGS=""
log() { LOGS+="[$1] $2"$'\n'; }
section() { :; }
retry() { shift 3; "$@"; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
SCRIPT_DIR="$ROOT"

# ── Cabeceras reales de varias generaciones de nvidia-smi ─────────────────────
HEADER_124='| NVIDIA-SMI 550.54.14              Driver Version: 550.54.14      CUDA Version: 12.4     |'
HEADER_128='| NVIDIA-SMI 570.86.15              Driver Version: 570.86.15      CUDA Version: 12.8     |'
HEADER_UMD='| NVIDIA-SMI 620.73.04              KMD Version: 620.73.04     CUDA UMD Version: 13.5     |'
HEADER_UNKNOWN='| NVIDIA-SMI 700.10.01              KMD Version: 700.10.01     Runtime: desconocido   |'
QUERY_UMD=$'Driver Version                                         : 620.73.04 [Deprecated]\nCUDA Version                                           : 13.5 [Deprecated]\nKMD Version                                            : 620.73.04\nCUDA UMD Version                                       : 13.5'

expect "cabecera CUDA 12.4" "$(nvidia_cuda_version_from_text "$HEADER_124")" "12.4"
expect "driver 12.4" "$(nvidia_driver_version_from_text "$HEADER_124")" "550.54.14"
expect "cabecera CUDA 12.8" "$(nvidia_cuda_version_from_text "$HEADER_128")" "12.8"
expect "cabecera CUDA UMD 13.5" "$(nvidia_cuda_version_from_text "$HEADER_UMD")" "13.5"
expect "driver KMD" "$(nvidia_driver_version_from_text "$HEADER_UMD")" "620.73.04"
expect "nvidia-smi -q" "$(nvidia_cuda_version_from_text "$QUERY_UMD")" "13.5"
expect "cabecera sin CUDA" "$(nvidia_cuda_version_from_text "$HEADER_UNKNOWN")" ""
expect "driver R620" "$(cuda_version_for_driver 620.73.04)" "13.5"
expect "driver R595" "$(cuda_version_for_driver 595.12)" "13.2"
expect "driver R580" "$(cuda_version_for_driver 580.65.06)" "13.0"
expect "driver R570" "$(cuda_version_for_driver 570.124.06)" "12.8"
expect "driver R550" "$(cuda_version_for_driver 550.54.14)" "12.4"
expect "driver R470" "$(cuda_version_for_driver 470.82.01)" ""

# ── Matriz GPU + driver -> rueda de PyTorch ───────────────────────────────────
while read -r cap cuda expected; do
    [[ "$cap" == - ]] && cap=""
    [[ "$cuda" == - ]] && cuda=""
    get_pytorch_wheel_url "$cap" "$cuda"
    expect "rueda para sm $cap y CUDA $cuda" "${PYTORCH_WHEEL_URL##*/}" "$expected"
done <<'TABLE'
12.0 13.5 cu132
12.0 13.2 cu132
12.0 13.1 cu130
12.0 12.9 cu128
12.0 12.8 cu128
12.0 12.6 cpu
10.0 12.8 cu128
8.9 13.2 cu132
8.6 13.0 cu130
8.6 12.4 cu126
7.5 12.0 cu126
7.0 13.5 cu126
6.1 12.6 cu126
5.0 13.0 cu126
3.7 11.4 cpu
8.6 11.8 cpu
- 13.5 cpu
8.6 - cpu
TABLE

# ── Deteccion con un shim de nvidia-smi en un PATH temporal ───────────────────
mkdir -p "$TMP/bin" "$TMP/sin-gpu"
ln -s "$(command -v head)" "$TMP/bin/head"
ln -s "$(command -v head)" "$TMP/sin-gpu/head"
cat > "$TMP/bin/nvidia-smi" <<SHIM
#!$BASH
args="\$*"
case "\$SMI_SCENARIO:\$args" in
    falla:*)
        echo "NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver." >&2
        exit 9 ;;
    antiguo:*compute_cap*)
        echo 'Field "compute_cap" is not a valid field to query.' >&2
        exit 2 ;;
    antiguo:--query-gpu=*) printf '%s\n' "Tesla K80, 11441, 470.82.01" ;;
    antiguo:) printf '%s\n' "| NVIDIA-SMI 470.82.01    Driver Version: 470.82.01    CUDA Version: 11.4     |" ;;
    *:--query-gpu=*) printf '%s\n' "\$SMI_QUERY" ;;
    *:-q) printf '%s\n' "\$SMI_Q" ;;
    *:) printf '%s\n' "+-------------+" "\$SMI_HEADER" "+-------------+" ;;
    *) echo "argumentos inesperados: \$args" >&2; exit 1 ;;
esac
SHIM
chmod +x "$TMP/bin/nvidia-smi"

detect() {
    local scenario="$1" path="$TMP/bin"
    [[ "$scenario" == ninguna ]] && path="$TMP/sin-gpu"
    GPU_HAS=false; GPU_NAME=""; GPU_VRAM_MB=0; GPU_COMPUTE_CAP=""; GPU_DRIVER_VERSION=""; GPU_MAX_CUDA_VERSION=""
    LOGS=""
    SMI_SCENARIO="$scenario" PATH="$path" get_nvidia_gpu_info
    get_pytorch_wheel_url "$GPU_COMPUTE_CAP" "$GPU_MAX_CUDA_VERSION"
}
export SMI_QUERY SMI_HEADER SMI_Q

SMI_QUERY="NVIDIA GeForce RTX 3060, 12288, 8.6, 550.54.14"; SMI_HEADER="$HEADER_124"; SMI_Q=""
detect cuda124
expect "GPU con CUDA 12.4" "$GPU_HAS:$GPU_COMPUTE_CAP:$GPU_MAX_CUDA_VERSION:${PYTORCH_WHEEL_URL##*/}" "true:8.6:12.4:cu126"

SMI_QUERY="NVIDIA GeForce RTX 5080, 16303, 12.0, 570.86.15"; SMI_HEADER="$HEADER_128"
detect cuda128
expect "Blackwell con CUDA 12.8" "$GPU_MAX_CUDA_VERSION:${PYTORCH_WHEEL_URL##*/}" "12.8:cu128"

# Caso real del issue: la cabecera ya no contiene "CUDA Version:"
SMI_QUERY="NVIDIA GeForce RTX 5070 Laptop GPU, 8151, 12.0, 620.73.04"; SMI_HEADER="$HEADER_UMD"
detect umd
expect "Blackwell con CUDA UMD 13.5" "$GPU_NAME:$GPU_VRAM_MB:$GPU_DRIVER_VERSION:$GPU_MAX_CUDA_VERSION:${PYTORCH_WHEEL_URL##*/}" \
    "NVIDIA GeForce RTX 5070 Laptop GPU:8151:620.73.04:13.5:cu132"

SMI_HEADER="$HEADER_UNKNOWN"; SMI_Q="$QUERY_UMD"
detect respaldo-q
expect "respaldo con nvidia-smi -q" "$GPU_MAX_CUDA_VERSION:${PYTORCH_WHEEL_URL##*/}" "13.5:cu132"
[[ "$LOGS" == *"segun nvidia-smi -q"* ]] || fail "no se indico la fuente de la version CUDA"

SMI_QUERY="NVIDIA RTX 4000 Ada Generation, 20475, 8.9, 595.12"; SMI_Q="sin datos"
detect respaldo-driver
expect "respaldo con la tabla de drivers" "$GPU_MAX_CUDA_VERSION:${PYTORCH_WHEEL_URL##*/}" "13.2:cu132"
[[ "$LOGS" == *"tabla de drivers"* ]] || fail "no se indico que se uso la tabla de drivers"

SMI_QUERY=$'NVIDIA T400, 2048, 7.5, 595.12\nNVIDIA GeForce RTX 3090, 24576, 8.6, 595.12'; SMI_HEADER="$HEADER_UMD"
detect varias
expect "se elige la GPU con mas VRAM" "$GPU_NAME:$GPU_VRAM_MB" "NVIDIA GeForce RTX 3090:24576"

detect antiguo
expect "driver sin compute_cap" "$GPU_HAS:$GPU_COMPUTE_CAP:$GPU_DRIVER_VERSION:$GPU_MAX_CUDA_VERSION:$PYTORCH_WHEEL_URL" "true::470.82.01:11.4:cpu"

detect ninguna
expect "sin nvidia-smi" "$GPU_HAS:$PYTORCH_WHEEL_URL" "false:cpu"
[[ "$LOGS" == *"nvidia-smi no encontrado"* ]] || fail "no se informo de la ausencia de nvidia-smi"

detect falla
expect "nvidia-smi que falla" "$GPU_HAS" "false"
[[ "$LOGS" == *"couldn't communicate"* && "$LOGS" == *"actualiza su driver"* ]] || fail "falta el aviso accionable de nvidia-smi"

# ── Instalacion de PyTorch con pip y transcribe.device simulados ──────────────
python() {
    local args="$*"
    case "$args" in
        "-m pip uninstall torchvision -y --quiet")
            if [[ "$FAIL_REMOVAL" == true ]]; then return 1; fi
            VISION_REMOVED=true ;;
        "-c import torch")
            [[ "$VISION_REMOVED" == true ]] ;;
        "-m pip uninstall torch torchaudio -y --quiet"|"-m pip uninstall torch -y --quiet")
            ;;
        "-m pip install "*)
            if [[ "$VISION_REMOVED" != true || "$args" == *torchvision* || "$args" == *torchaudio* ]]; then
                echo "Se instalo torchvision/torchaudio o no se retiro la instalacion previa: $args" >&2
                return 1
            fi
            echo "$args" >> "$TMP/installs"
            if [[ -n "$FAIL_INDEX" && "$args" == *"--index-url $FAIL_INDEX "* ]]; then return 1; fi
            ;;
        "-c import torch; print(torch.__version__)")
            echo "2.16.0" ;;
        "-m transcribe.device --device "*" --check")
            [[ "$PWD" == "$SCRIPT_DIR" ]] || { echo "transcribe.device debe ejecutarse desde el proyecto" >&2; return 1; }
            echo "$args" >> "$TMP/checks"
            if [[ "$CHECK_OK" == true ]]; then
                echo "DEVICE_OK:$DEVICE:Acelerador de prueba"
            else
                echo "DEVICE_FAIL:fallo simulado"
                echo "AVISO:detalle simulado"
                return 3
            fi ;;
        *)
            echo "Comando inesperado: python $args" >&2
            return 1 ;;
    esac
}

CU132="$PYTORCH_INDEX_BASE/cu132"
run_install() {
    local scenario="$1"
    OSTYPE=linux-gnu; DEVICE=cpu; PYTORCH_WHEEL_URL=cpu; CPU_CORES=8; WHISPER_MODEL=large
    FAIL_REMOVAL=false; FAIL_INDEX=""; CHECK_OK=true; VISION_REMOVED=false; ACCELERATOR_WARNING=""; LOGS=""
    rm -f "$TMP/installs" "$TMP/checks"; touch "$TMP/installs" "$TMP/checks"
    case "$scenario" in
        cpu) ;;
        mps) OSTYPE=darwin; DEVICE=mps ;;
        mps-falla) OSTYPE=darwin; DEVICE=mps; CHECK_OK=false ;;
        cuda) DEVICE=cuda; PYTORCH_WHEEL_URL="$CU132" ;;
        cuda-falla) DEVICE=cuda; PYTORCH_WHEEL_URL="$CU132"; CHECK_OK=false ;;
        cuda-sin-rueda) DEVICE=cuda; PYTORCH_WHEEL_URL="$CU132"; FAIL_INDEX="$CU132" ;;
    esac
    install_pytorch
}

run_install cpu
expect "CPU: instalaciones" "$(cat "$TMP/installs")" "-m pip install torch --index-url $PYTORCH_CPU_URL --no-cache-dir --quiet"
expect "CPU: sin comprobacion de acelerador" "$(cat "$TMP/checks")" ""

run_install mps
expect "MPS: instalacion desde PyPI" "$(cat "$TMP/installs")" "-m pip install torch --no-cache-dir --quiet"
expect "MPS: comprobacion" "$(cat "$TMP/checks")" "-m transcribe.device --device mps --check"
expect "MPS: dispositivo" "$DEVICE" "mps"

run_install mps-falla
expect "MPS que falla: dispositivo" "$DEVICE:$WHISPER_MODEL" "cpu:small"

run_install cuda
expect "CUDA: instalaciones" "$(cat "$TMP/installs")" "-m pip install torch --index-url $CU132 --no-cache-dir --quiet"
expect "CUDA: comprobacion" "$(cat "$TMP/checks")" "-m transcribe.device --device cuda --check"
expect "CUDA: dispositivo" "$DEVICE:$ACCELERATOR_WARNING" "cuda:"

run_install cuda-falla
expect "CUDA que falla: instalaciones" "$(cat "$TMP/installs")" \
    "-m pip install torch --index-url $CU132 --no-cache-dir --quiet"$'\n'"-m pip install torch --index-url $PYTORCH_CPU_URL --no-cache-dir --quiet"
expect "CUDA que falla: dispositivo" "$DEVICE:$WHISPER_MODEL:$ACCELERATOR_WARNING" "cpu:small:fallo simulado"
[[ "$LOGS" == *"detalle simulado"* && "$LOGS" == *"actualiza el driver NVIDIA"* ]] || fail "falta el aviso accionable tras fallar CUDA"

run_install cuda-sin-rueda
expect "CUDA sin rueda: instalaciones" "$(cat "$TMP/installs")" \
    "-m pip install torch --index-url $CU132 --no-cache-dir --quiet"$'\n'"-m pip install torch --index-url $PYTORCH_CPU_URL --no-cache-dir --quiet"
expect "CUDA sin rueda: sin comprobacion" "$(cat "$TMP/checks")" ""
[[ "$DEVICE" == cpu && "$ACCELERATOR_WARNING" == *"No se pudo instalar PyTorch con CUDA"* ]] || fail "no se cayo a CPU al fallar la descarga CUDA"

if (FAIL_REMOVAL=true; VISION_REMOVED=false; OSTYPE=linux-gnu; DEVICE=cpu; install_pytorch) >/dev/null 2>&1; then
    fail "Se ignoro el fallo al retirar torchvision"
fi

# Whisper en MPS se comprueba de nuevo tras instalarlo; en CUDA no hace falta
DEVICE=mps; CHECK_OK=false; CPU_CORES=4; rm -f "$TMP/checks"; touch "$TMP/checks"
verify_whisper_accelerator
expect "Whisper en MPS que falla" "$DEVICE:$WHISPER_MODEL" "cpu:base"
DEVICE=cuda; rm -f "$TMP/checks"; touch "$TMP/checks"
verify_whisper_accelerator
expect "Whisper en CUDA: sin comprobacion extra" "$DEVICE:$(cat "$TMP/checks")" "cuda:"

# .env: "auto" para que la aplicacion repita la prueba real; "cpu" solo si se forzo con --cpu
CONFIG_DIR="$TMP/config"; CONFIG_FILE="$CONFIG_DIR/user_config.json"; ENV_FILE="$TMP/.env"
DEVICE=cpu; WHISPER_MODEL=small; FORCE_CPU=false
save_configuration
grep -qx "WHISPER_DEVICE=auto" "$ENV_FILE" || fail "el .env no delega en la deteccion automatica"
grep -q "verificado durante la instalacion: cpu" "$ENV_FILE" || fail "el .env no registra el dispositivo verificado"
FORCE_CPU=true
save_configuration
grep -qx "WHISPER_DEVICE=cpu" "$ENV_FILE" || fail "el .env no respeta --cpu"

# ── update_pip: pip se reintenta de verdad ────────────────────────────────────
# Un comentario dentro de una continuacion "\" dejaba a retry sin comando (que
# "tenia exito" al instante) y ejecutaba pip una sola vez, fuera del reintento.
awk 'prev ~ /\\[[:space:]]*$/ && ($0 ~ /^[[:space:]]*#/ || $0 ~ /^[[:space:]]*$/) {print FILENAME ":" FNR ": " $0; bad=1} {prev=$0} END {exit bad}' \
    "$ROOT/install.sh" >&2 || fail "install.sh tiene una continuacion '\\' seguida de un comentario o de una linea vacia"
(
    for fn in retry update_pip; do
        source <(sed -n "/^$fn() {\$/,/^}\$/p" "$ROOT/install.sh")
        declare -F "$fn" >/dev/null || fail "No se encontro $fn en install.sh"
    done
    sleep() { :; }
    python() {
        if [[ "$*" == "-m pip --version" ]]; then echo "pip 99.0"; return 0; fi
        echo "$*" >> "$TMP/pip_calls"
        local pending; pending="$(cat "$TMP/pip_failures")"
        if (( pending > 0 )); then echo $((pending - 1)) > "$TMP/pip_failures"; return 1; fi
    }
    PIP_ARGS='-m pip install --upgrade pip setuptools<82 wheel --quiet'

    : > "$TMP/pip_calls"; echo 1 > "$TMP/pip_failures"; LOGS=""
    update_pip || fail "update_pip fallo aunque el segundo intento de pip funciono"
    expect "pip reintentado tras un fallo" "$(cat "$TMP/pip_calls")" "$PIP_ARGS"$'\n'"$PIP_ARGS"
    [[ "$LOGS" == *"Intento 1/3 fallo (Actualizacion de pip)"* ]] || fail "no se registro el reintento de pip"

    : > "$TMP/pip_calls"; echo 9 > "$TMP/pip_failures"; LOGS=""
    if update_pip; then fail "update_pip no fallo con pip roto"; fi
    expect "pip intentado 3 veces" "$(( $(wc -l < "$TMP/pip_calls") ))" "3"
    [[ "$LOGS" == *"Actualizacion de pip fallo despues de 3 intentos"* ]] || fail "no se registro el fallo definitivo de pip"

    LOGS=""
    if retry 3 5 "Sin comando"; then fail "retry sin comando no debe tener exito"; fi
    [[ "$LOGS" == *"retry no recibio ningun comando"* ]] || fail "retry sin comando no explica el error"
)

echo "Pruebas de PyTorch del instalador superadas."
