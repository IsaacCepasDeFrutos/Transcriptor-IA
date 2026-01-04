# install.ps1 - Instalador totalmente automático para Transcriptor IA
# Detecta hardware, instala dependencias y selecciona el mejor modelo Whisper

$ErrorActionPreference = "Stop"

function Write-Log($msg) {
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Write-Host "[$timestamp][INFO] $msg"
}

Write-Log "Iniciando instalador de Transcriptor IA..."

# --------------------------------------------------
# 1. Instalar Python si no existe
# --------------------------------------------------
function Install-Python {
    Write-Log "Python no detectado. Descargando Python 3.11..."
    $url = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe"
    $installer = "$env:TEMP\python-installer.exe"

    Invoke-WebRequest $url -OutFile $installer

    Write-Log "Instalando Python..."
    Start-Process $installer -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1" -Wait
    Remove-Item $installer
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Install-Python
    Start-Sleep -Seconds 5
}

$pyVersion = python --version
Write-Log "Python detectado: $pyVersion"

# --------------------------------------------------
# 2. Crear o reutilizar entorno virtual
# --------------------------------------------------
if (-Not (Test-Path ".\venv")) {
    Write-Log "Creando entorno virtual..."
    python -m venv venv
} else {
    Write-Log "Entorno virtual ya existe."
}

Write-Log "Activando entorno virtual..."
& .\venv\Scripts\Activate.ps1

# --------------------------------------------------
# 3. Actualizar pip y herramientas base
# --------------------------------------------------
Write-Log "Actualizando pip, setuptools y wheel..."
python -m pip install --upgrade pip setuptools wheel

# --------------------------------------------------
# 4. Instalar dependencias Python
# --------------------------------------------------
$dependencies = @(
    "openai-whisper",
    "ffmpeg-python",
    "tqdm",
    "pydub",
    "numpy",
    "python-dotenv",
    "python-docx",
    "odfpy",
    "srt"
)

Write-Log "Instalando dependencias Python..."
foreach ($pkg in $dependencies) {
    Write-Log "Verificando $pkg..."
    try {
        python -c "import $pkg" 2>$null
        Write-Log "$pkg ya está instalado."
    } catch {
        Write-Log "Instalando $pkg..."
        python -m pip install --upgrade $pkg
    }
}

# --------------------------------------------------
# 5. Instalar FFmpeg portable si no existe
# --------------------------------------------------
function Install-FFmpeg {
    Write-Log "FFmpeg no detectado. Descargando versión portable..."
    $ffmpegUrl = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    $zipPath = "$env:TEMP\ffmpeg.zip"
    $installPath = "$PSScriptRoot\ffmpeg"

    Invoke-WebRequest $ffmpegUrl -OutFile $zipPath
    Expand-Archive $zipPath $installPath -Force
    Remove-Item $zipPath

    $binPath = Get-ChildItem "$installPath" -Recurse -Directory |
               Where-Object { $_.Name -eq "bin" } |
               Select-Object -First 1

    $env:PATH += ";$($binPath.FullName)"
    Write-Log "FFmpeg instalado localmente."
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Install-FFmpeg
} else {
    Write-Log "FFmpeg detectado."
}

# --------------------------------------------------
# 6. Detectar GPU NVIDIA y VRAM
# --------------------------------------------------
Write-Log "Detectando GPU..."
$gpuDevice = $null
$gpuVRAM = 0

$gpuList = & nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null
if ($gpuList) {
    foreach ($line in $gpuList) {
        $parts = $line -split ","
        $name = $parts[0].Trim()
        $vram = [int]$parts[1].Trim()
        Write-Log " - NVIDIA $name ($vram MB VRAM)"
        if ($vram -gt $gpuVRAM) {
            $gpuVRAM = $vram
            $gpuDevice = $name
        }
    }
}

# --------------------------------------------------
# 7. Detectar CPU
# --------------------------------------------------
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
Write-Log "CPU detectada: $($cpu.Name) - Cores: $($cpu.NumberOfCores)"

# --------------------------------------------------
# 8. Seleccionar dispositivo y modelo Whisper
# --------------------------------------------------
$device = "cpu"
$model = "tiny"

if ($gpuDevice) {
    $device = "cuda"
    if ($gpuVRAM -ge 16000) { $model = "large" }
    elseif ($gpuVRAM -ge 8000) { $model = "medium" }
    elseif ($gpuVRAM -ge 4000) { $model = "small" }
    else { $model = "base" }
} else {
    if ($cpu.NumberOfCores -ge 16) { $model = "medium" }
    else { $model = "base" }
}

Write-Log "Modelo Whisper seleccionado: $model"
Write-Log "Dispositivo seleccionado: $device"

# --------------------------------------------------
# 9. Guardar configuración
# --------------------------------------------------
Write-Log "Guardando configuración en .env..."
@"
WHISPER_DEVICE=$device
WHISPER_MODEL=$model
"@ | Out-File -Encoding UTF8 ".env"

# --------------------------------------------------
# 10. Instalar PyTorch adecuado
# --------------------------------------------------
Write-Log "Instalando PyTorch..."

if ($device -eq "cuda") {
    Write-Log "Instalando PyTorch con CUDA 11.8..."
    python -m pip install --upgrade torch torchvision torchaudio `
        --index-url https://download.pytorch.org/whl/cu118
} else {
    Write-Log "Instalando PyTorch CPU-only..."
    python -m pip install --upgrade torch torchvision torchaudio `
        --index-url https://download.pytorch.org/whl/cpu
}

# --------------------------------------------------
# 11. Verificación final
# --------------------------------------------------
Write-Log "Verificando instalación..."

python -Command "
import whisper
import torch
import ffmpeg
import pydub
import tqdm
import docx
import odf
import dotenv
print('OK: Dependencias verificadas correctamente')
"

Write-Log "===================================="
Write-Log "Instalación completada con éxito"
Write-Log "===================================="
Write-Log "Para ejecutar:"
Write-Log ".\venv\Scripts\Activate.ps1"
Write-Log "python main.py"
