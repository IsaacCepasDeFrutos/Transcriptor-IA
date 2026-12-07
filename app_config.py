# app_config.py
import os
import sys
from pathlib import Path
import torch
import logging
import shutil

# Importar dotenv de forma opcional
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # dotenv no está instalado, continuar sin variables de entorno
    pass

# Configurar logger para este módulo
logger = logging.getLogger(__name__)

logger.info("[app_config] Iniciando configuracion...")

# ============================================================================
# FUNCIONES DE RUTAS PARA PYINSTALLER
# ============================================================================

def is_frozen():
    """Detecta si la app esta ejecutandose como ejecutable de PyInstaller."""
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')

def get_base_path():
    """Obtiene la ruta base de la aplicacion (funciona en dev y en .exe)."""
    if is_frozen():
        # Ejecutandose como .exe - usar carpeta del ejecutable
        return Path(sys.executable).parent
    else:
        # Ejecutandose en desarrollo
        return Path(__file__).parent

def get_resource_path(relative_path):
    """Obtiene ruta absoluta a un recurso (funciona en dev y en .exe)."""
    resource = Path(relative_path)
    if not is_frozen():
        return Path(__file__).parent / resource

    executable_dir = Path(sys.executable).parent
    candidates = (
        Path(sys._MEIPASS) / resource,
        executable_dir / resource,
        executable_dir.parent / "Resources" / resource,
    )
    return next((path for path in candidates if path.exists()), candidates[0])

def get_user_data_dir():
    """Obtiene directorio para datos de usuario (config, cache, etc)."""
    if sys.platform == 'win32':
        base = Path(os.environ.get('APPDATA', Path.home()))
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path.home() / '.local' / 'share'
    
    app_dir = base / 'TranscriptorIA'
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir

def get_temp_dir():
    """Obtiene directorio para archivos temporales."""
    temp_dir = get_user_data_dir() / 'temp'
    temp_dir.mkdir(parents=True, exist_ok=True)
    logger.info(f"[get_temp_dir] Directorio temporal: {temp_dir}")
    return temp_dir

def _auto_device():
    if torch.cuda.is_available():
        try:
            gpu_name = torch.cuda.get_device_name(0)
            # Verificar compatibilidad real: intentar una operación en la GPU.
            # is_available() devuelve True incluso con GPUs incompatibles con la build
            # de PyTorch instalada (p.ej. Blackwell sm_120 con PyTorch < 2.7).
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("error")  # convertir UserWarning en excepción
                _test = torch.zeros(1, device="cuda")
                _ = _test + 1
                del _test
            logger.info(f"[CONFIG] CUDA compatible: {gpu_name} → usando GPU")
            return "cuda"
        except Exception as e:
            try:
                gpu_name = torch.cuda.get_device_name(0)
            except Exception:
                gpu_name = "desconocida"
            logger.warning(f"[CONFIG] GPU detectada ({gpu_name}) pero NO es compatible con el PyTorch instalado.")
            logger.warning(f"[CONFIG] Detalle: {e}")
            logger.warning(f"[CONFIG] → Usando CPU. Para usar la GPU actualiza PyTorch a una versión que soporte tu GPU.")
            return "cpu"
    logger.info("[CONFIG] CUDA no disponible → usando CPU")
    return "cpu"

def discover_ffmpeg_binaries():
    """Encuentra rutas de ffmpeg/ffprobe (locales o en PATH) según el SO."""
    if sys.platform == 'win32':
        ffmpeg_name = "ffmpeg.exe"
        ffprobe_name = "ffprobe.exe"
    else:
        ffmpeg_name = "ffmpeg"
        ffprobe_name = "ffprobe"

    search_paths = [
        get_resource_path("ffmpeg"),  # Dentro del ejecutable
        get_base_path() / "ffmpeg",   # Junto al ejecutable
    ]

    for base_dir in search_paths:
        if not base_dir.exists():
            continue
        for ffmpeg_candidate in base_dir.rglob(ffmpeg_name):
            ffprobe_candidate = ffmpeg_candidate.with_name(ffprobe_name)
            return ffmpeg_candidate, (ffprobe_candidate if ffprobe_candidate.exists() else None)

    ffmpeg_in_path = shutil.which("ffmpeg")
    ffprobe_in_path = shutil.which("ffprobe")
    ffmpeg_bin = Path(ffmpeg_in_path) if ffmpeg_in_path else None
    ffprobe_bin = Path(ffprobe_in_path) if ffprobe_in_path else None
    return ffmpeg_bin, ffprobe_bin

def configure_ffmpeg():
    """Detecta y configura FFmpeg para pydub. Debe llamarse ANTES de importar pydub"""
    ffmpeg_bin, ffprobe_bin = discover_ffmpeg_binaries()

    if ffmpeg_bin and ffmpeg_bin.exists():
        ffmpeg_path = ffmpeg_bin.parent
        # Agregar al PATH de la sesion ANTES de importar pydub
        ffmpeg_str = str(ffmpeg_path)
        if ffmpeg_str not in os.environ.get("PATH", ""):
            os.environ["PATH"] = f"{ffmpeg_str}{os.pathsep}{os.environ.get('PATH', '')}"

        # Configurar explícitamente pydub.AudioSegment con las rutas
        # Esto es CRÍTICO para que pydub funcione correctamente
        try:
            from pydub import AudioSegment
            AudioSegment.converter = str(ffmpeg_bin)
            AudioSegment.ffmpeg = str(ffmpeg_bin)
            if ffprobe_bin and ffprobe_bin.exists():
                AudioSegment.ffprobe = str(ffprobe_bin)
            logger.info(f"[CONFIG] pydub configurado con ffmpeg: {AudioSegment.ffmpeg}")
        except ImportError:
            # pydub aún no está importado, se configurará cuando se importe
            logger.info(f"[CONFIG] FFmpeg encontrado: {ffmpeg_bin}")

        return True

    logger.warning("[CONFIG] FFmpeg no encontrado ni localmente ni en PATH")
    return False

def configure_whisper_cache():
    """Configura el directorio de cache de Whisper."""
    cache_dir = get_user_data_dir() / 'models'
    cache_dir.mkdir(parents=True, exist_ok=True)
    
    os.environ['XDG_CACHE_HOME'] = str(cache_dir)
    torch.hub.set_dir(str(cache_dir / 'torch'))
    
    logger.info(f"[CONFIG] Cache de modelos Whisper: {cache_dir}")
    return cache_dir

# Configurar FFmpeg ANTES de que se importe pydub en cualquier modulo
configure_ffmpeg()
configure_whisper_cache()

WHISPER_DEVICE = os.getenv("WHISPER_DEVICE", "auto")
if WHISPER_DEVICE == "auto":
    WHISPER_DEVICE = _auto_device()

WHISPER_MODEL = os.getenv("WHISPER_MODEL", "small")

# Validaciones básicas
ALLOWED_MODELS = {"tiny", "base", "small", "medium", "large"}
if WHISPER_MODEL not in ALLOWED_MODELS:
    raise ValueError(f"Modelo Whisper no válido: {WHISPER_MODEL}")

logger.info(f"[CONFIG] ─── Configuración final ───")
logger.info(f"[CONFIG] Device  : {WHISPER_DEVICE}")
logger.info(f"[CONFIG] Modelo  : {WHISPER_MODEL}")
logger.info(f"[CONFIG] Base    : {get_base_path()}")
logger.info(f"[CONFIG] Datos   : {get_user_data_dir()}")
logger.info(f"[CONFIG] PyInstaller frozen: {is_frozen()}")
