# app_config.py
import os
from dotenv import load_dotenv
import torch

load_dotenv()

def _auto_device():
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"

WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")
if WHISPER_DEVICE == "auto":
    WHISPER_DEVICE = _auto_device()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

# Validaciones básicas
ALLOWED_MODELS = {"tiny", "base", "small", "medium", "large"}
if WHISPER_MODEL not in ALLOWED_MODELS:
    raise ValueError(f"Modelo Whisper no válido: {WHISPER_MODEL}")

print(f"[CONFIG] Device={WHISPER_DEVICE}, Model={WHISPER_MODEL}")
