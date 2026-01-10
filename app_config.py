# app_config.py
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import torch

load_dotenv()

def _auto_device():
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"

def configure_ffmpeg():
    """Detecta y configura FFmpeg para pydub. Debe llamarse ANTES de importar pydub"""
    # Buscar FFmpeg en la carpeta local del proyecto
    project_root = Path(__file__).parent
    ffmpeg_dirs = [
        project_root / "ffmpeg",
    ]
    
    ffmpeg_path = None
    for base_dir in ffmpeg_dirs:
        if base_dir.exists():
            # Buscar recursivamente ffmpeg.exe
            for ffmpeg_exe in base_dir.rglob("ffmpeg.exe"):
                ffmpeg_path = ffmpeg_exe.parent
                break
        if ffmpeg_path:
            break
    
    if ffmpeg_path and ffmpeg_path.exists():
        # Agregar al PATH de la sesion ANTES de importar pydub
        ffmpeg_str = str(ffmpeg_path)
        if ffmpeg_str not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{ffmpeg_str};{os.environ.get('PATH', '')}"
        
        print(f"[CONFIG] FFmpeg configurado: {ffmpeg_path}")
        return True
    
    print("[CONFIG] FFmpeg no encontrado localmente")
    return False

# Configurar FFmpeg ANTES de que se importe pydub en cualquier modulo
configure_ffmpeg()

WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")
if WHISPER_DEVICE == "auto":
    WHISPER_DEVICE = _auto_device()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

# Validaciones básicas
ALLOWED_MODELS = {"tiny", "base", "small", "medium", "large"}
if WHISPER_MODEL not in ALLOWED_MODELS:
    raise ValueError(f"Modelo Whisper no válido: {WHISPER_MODEL}")

print(f"[CONFIG] Device={WHISPER_DEVICE}, Model={WHISPER_MODEL}")
