#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source <(sed -n '/^install_pytorch() {$/,/^}$/p' "$ROOT/install.sh")

log() { :; }
section() { :; }
retry() { shift 3; "$@"; }
python() {
    case "$*" in
        "-m pip uninstall torchvision -y --quiet")
            if [[ "$FAIL_REMOVAL" == true ]]; then return 1; fi
            VISION_REMOVED=true
            ;;
        "-c import torch")
            [[ "$VISION_REMOVED" == true ]]
            ;;
        "-m pip uninstall torch torchvision torchaudio -y --quiet")
            ;;
        "-m pip install "*)
            if [[ "$VISION_REMOVED" != true || " $* " == *" torchvision "* ]]; then
                echo "Se instalo torchvision o no se retiro la instalacion previa" >&2
                return 1
            fi
            INSTALLS=$((INSTALLS + 1))
            ;;
        "-c import torch; print(torch.__version__)")
            echo "test"
            ;;
        "")
            cat >/dev/null
            if [[ "$DEVICE" == mps ]]; then
                echo "MPS_OK"
            else
                echo "CUDA_FAIL:simulated"
            fi
            ;;
        *)
            echo "Comando inesperado: python $*" >&2
            return 1
            ;;
    esac
}

for scenario in cpu macos cuda-fallback; do
    DEVICE=cpu
    OSTYPE=linux-gnu
    PYTORCH_WHEEL_URL=https://download.pytorch.org/whl/cu128
    CPU_CORES=8
    FAIL_REMOVAL=false
    VISION_REMOVED=false
    INSTALLS=0
    expected=1
    if [[ "$scenario" == macos ]]; then
        OSTYPE=darwin
        DEVICE=mps
    elif [[ "$scenario" == cuda-fallback ]]; then
        DEVICE=cuda
        expected=2
    fi
    install_pytorch
    [[ "$VISION_REMOVED" == true && "$INSTALLS" -eq "$expected" ]]
done

if (FAIL_REMOVAL=true; install_pytorch); then
    echo "Se ignoro el fallo al retirar torchvision" >&2
    exit 1
fi

echo "Pruebas de PyTorch del instalador superadas."
