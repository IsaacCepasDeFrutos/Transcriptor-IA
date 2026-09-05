# main.py
import logging
import os
import sys
import json
import shutil
from pathlib import Path

def _get_runtime_data_dir():
    if sys.platform == "win32":
        base_dir = Path(os.environ.get("APPDATA", Path.home()))
    elif sys.platform == "darwin":
        base_dir = Path.home() / "Library" / "Application Support"
    else:
        base_dir = Path.home() / ".local" / "share"
    data_dir = base_dir / "TranscriptorIA"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir

# Configurar logging ANTES de importar otros módulos
runtime_data_dir = _get_runtime_data_dir()
log_file = runtime_data_dir / "app.log"
log_file.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)
logger.info("="*70)
logger.info("TRANSCRIPTOR IA - INICIANDO APLICACION")
logger.info(f"Log file: {log_file}")
logger.info("="*70)
logger.info(f"Python     : {sys.version}")
logger.info(f"Plataforma : {sys.platform}")
logger.info(f"Ejecutable : {sys.executable}")
logger.info(f"Argv       : {sys.argv}")

# Importante: importar app_config PRIMERO para configurar FFmpeg
import app_config
from ui.main_tk import TranscriptorGUI
import tkinter as tk

try:
    from tkinterdnd2 import TkinterDnD
except Exception:
    TkinterDnD = None

OPENWITH_QUEUE_FILE = runtime_data_dir / "openwith_queue.json"


def collect_startup_paths(argv):
    """Recoge rutas de inicio directas desde argv y opcionalmente la ruta del archivo agregador."""
    paths = []
    startup_paths_file = None
    logger.info(f"[INIT] collect_startup_paths argv={argv}")

    i = 1
    while i < len(argv):
        arg = argv[i]
        if isinstance(arg, str) and arg.startswith("--startup-paths-file="):
            startup_paths_file = arg.split("=", 1)[1].strip().strip('"')
            logger.info(f"[INIT] startup_paths_file detectado por forma = : {startup_paths_file}")
            i += 1
            continue
        if arg == "--startup-paths-file":
            if i + 1 < len(argv):
                startup_paths_file = argv[i + 1]
                logger.info(f"[INIT] startup_paths_file detectado por forma separada: {startup_paths_file}")
                i += 2
                continue
            i += 1
            continue
        if arg and not str(arg).startswith('-'):
            paths.append(arg)
        i += 1

    # Deduplicar preservando orden
    deduped_paths = []
    seen = set()
    for path_value in paths:
        normalized = str(path_value)
        if normalized and normalized not in seen:
            deduped_paths.append(normalized)
            seen.add(normalized)

    logger.info(f"[INIT] startup_paths directos deduplicados={deduped_paths}")
    if startup_paths_file:
        logger.info(f"[INIT] startup_paths_file final={startup_paths_file} exists={Path(startup_paths_file).exists() if startup_paths_file else False}")
    logger.info(f"[INIT] openwith_queue_fallback={OPENWITH_QUEUE_FILE} exists={OPENWITH_QUEUE_FILE.exists()}")
    return deduped_paths, startup_paths_file

def verify_ffmpeg():
    """Verifica que ffmpeg esté disponible y funcionando."""
    try:
        from pydub import AudioSegment
        logger.info(f"[INIT] pydub.AudioSegment.ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
        logger.info(f"[INIT] pydub.AudioSegment.converter: {getattr(AudioSegment, 'converter', 'NO CONFIGURADO')}")
        logger.info(f"[INIT] pydub.AudioSegment.ffprobe: {getattr(AudioSegment, 'ffprobe', 'NO CONFIGURADO')}")
        
        ffmpeg_config = getattr(AudioSegment, 'ffmpeg', None) or getattr(AudioSegment, 'converter', None)
        if ffmpeg_config:
            ffmpeg_path = Path(str(ffmpeg_config))
            if ffmpeg_path.exists():
                logger.info(f"[INIT] ✅ FFmpeg encontrado y configurado: {ffmpeg_path}")
                return True
            if shutil.which(str(ffmpeg_config)):
                logger.info(f"[INIT] ✅ FFmpeg resoluble por PATH: {ffmpeg_config}")
                return True
            logger.error(f"[INIT] ❌ FFmpeg configurado pero no existe/resuelve: {ffmpeg_config}")
            return False

        ffmpeg_in_path = shutil.which("ffmpeg")
        if ffmpeg_in_path:
            logger.info(f"[INIT] ✅ FFmpeg detectado en PATH: {ffmpeg_in_path}")
            return True

        logger.warning("[INIT] ⚠️ FFmpeg no está configurado ni disponible en PATH")
        return False
    except Exception as e:
        logger.error(f"[INIT] Error verificando ffmpeg: {e}", exc_info=True)
        return False

if __name__ == "__main__":
    try:
        incoming_paths, startup_paths_file = collect_startup_paths(sys.argv)

        # Verificar ffmpeg antes de iniciar GUI
        verify_ffmpeg()
        logger.info(f"[INIT] WHISPER_DEVICE={app_config.WHISPER_DEVICE} | WHISPER_MODEL={app_config.WHISPER_MODEL}")
        
        logger.info("Creando ventana principal...")
        if TkinterDnD is not None:
            try:
                root = TkinterDnD.Tk()
                logger.info("[INIT] Ventana TkinterDnD inicializada (drag & drop habilitable)")
            except Exception as e:
                logger.warning(f"[INIT] No se pudo crear TkinterDnD.Tk, usando Tk estándar: {e}")
                root = tk.Tk()
        else:
            root = tk.Tk()
        logger.info("Inicializando GUI...")
        app = TranscriptorGUI(
            root,
            startup_paths=incoming_paths,
            startup_paths_file=startup_paths_file,
            openwith_queue_file=str(OPENWITH_QUEUE_FILE)
        )
        logger.info("Iniciando loop principal...")
        root.mainloop()
        logger.info("Aplicacion cerrada normalmente")
    except Exception as e:
        logger.error(f"Error fatal en aplicacion: {type(e).__name__}: {str(e)}", exc_info=True)
        raise
