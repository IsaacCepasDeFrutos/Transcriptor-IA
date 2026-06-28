# main.py
import logging
import sys
import json
from pathlib import Path

# Configurar logging ANTES de importar otros módulos
log_file = Path.home() / "AppData" / "Roaming" / "TranscriptorIA" / "app.log"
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

OPENWITH_QUEUE_FILE = Path.home() / "AppData" / "Roaming" / "TranscriptorIA" / "openwith_queue.json"


def collect_startup_paths(argv):
    """Recoge rutas de inicio desde argv o desde un archivo JSON agregador."""
    paths = []
    startup_paths_file = None

    i = 1
    while i < len(argv):
        arg = argv[i]
        if isinstance(arg, str) and arg.startswith("--startup-paths-file="):
            startup_paths_file = arg.split("=", 1)[1].strip().strip('"')
            i += 1
            continue
        if arg == "--startup-paths-file":
            if i + 1 < len(argv):
                startup_paths_file = argv[i + 1]
                i += 2
                continue
            i += 1
            continue
        if arg and not str(arg).startswith('-'):
            paths.append(arg)
        i += 1

    candidate_files = []
    if startup_paths_file:
        candidate_files.append(Path(startup_paths_file))
    # Fallback robusto: si el lanzador dejó la cola en AppData, consumirla también.
    if OPENWITH_QUEUE_FILE not in candidate_files:
        candidate_files.append(OPENWITH_QUEUE_FILE)

    for candidate_file in candidate_files:
        try:
            if not candidate_file.exists():
                continue
            raw = candidate_file.read_text(encoding="utf-8")
            parsed = json.loads(raw) if raw else []
            if isinstance(parsed, list):
                paths.extend(str(item) for item in parsed if item)
            # Consumir el archivo para que no se reprocesen rutas antiguas.
            candidate_file.unlink(missing_ok=True)
        except Exception as e:
            logger.warning(f"[INIT] No se pudo cargar startup paths desde {candidate_file}: {e}")

    # Deduplicar preservando orden
    deduped_paths = []
    seen = set()
    for path_value in paths:
        normalized = str(path_value)
        if normalized and normalized not in seen:
            deduped_paths.append(normalized)
            seen.add(normalized)

    return deduped_paths

def verify_ffmpeg():
    """Verifica que ffmpeg esté disponible y funcionando."""
    try:
        from pydub import AudioSegment
        logger.info(f"[INIT] pydub.AudioSegment.ffmpeg: {getattr(AudioSegment, 'ffmpeg', 'NO CONFIGURADO')}")
        logger.info(f"[INIT] pydub.AudioSegment.converter: {getattr(AudioSegment, 'converter', 'NO CONFIGURADO')}")
        logger.info(f"[INIT] pydub.AudioSegment.ffprobe: {getattr(AudioSegment, 'ffprobe', 'NO CONFIGURADO')}")
        
        # Verificar que ffmpeg.exe existe
        if hasattr(AudioSegment, 'ffmpeg') and AudioSegment.ffmpeg:
            ffmpeg_path = Path(AudioSegment.ffmpeg)
            if ffmpeg_path.exists():
                logger.info(f"[INIT] ✅ FFmpeg encontrado y configurado: {ffmpeg_path}")
                return True
            else:
                logger.error(f"[INIT] ❌ FFmpeg configurado pero no existe: {ffmpeg_path}")
                return False
        else:
            logger.warning("[INIT] ⚠️ FFmpeg no está explícitamente configurado en pydub")
            return False
    except Exception as e:
        logger.error(f"[INIT] Error verificando ffmpeg: {e}", exc_info=True)
        return False

if __name__ == "__main__":
    try:
        incoming_paths = collect_startup_paths(sys.argv)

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
        app = TranscriptorGUI(root, startup_paths=incoming_paths)
        logger.info("Iniciando loop principal...")
        root.mainloop()
        logger.info("Aplicacion cerrada normalmente")
    except Exception as e:
        logger.error(f"Error fatal en aplicacion: {type(e).__name__}: {str(e)}", exc_info=True)
        raise
