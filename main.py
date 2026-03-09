# main.py
import logging
import sys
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
        # Verificar ffmpeg antes de iniciar GUI
        verify_ffmpeg()
        logger.info(f"[INIT] WHISPER_DEVICE={app_config.WHISPER_DEVICE} | WHISPER_MODEL={app_config.WHISPER_MODEL}")
        
        logger.info("Creando ventana principal...")
        root = tk.Tk()
        logger.info("Inicializando GUI...")
        app = TranscriptorGUI(root)
        logger.info("Iniciando loop principal...")
        root.mainloop()
        logger.info("Aplicacion cerrada normalmente")
    except Exception as e:
        logger.error(f"Error fatal en aplicacion: {type(e).__name__}: {str(e)}", exc_info=True)
        raise
