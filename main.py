"""Launch the local transcription service and open its browser interface."""
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import threading


SHUTDOWN_TIMEOUT_SECONDS = 8


def _force_exit():
    logging.getLogger(__name__).critical(
        "Cierre bloqueado durante %s segundos; se fuerza la salida del proceso.", SHUTDOWN_TIMEOUT_SECONDS,
    )
    os._exit(1)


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


def collect_startup_paths(argv, queue_file):
    """Collect file-open paths passed by the OS and queued by the shell."""
    paths = []
    startup_paths_file = None
    index = 1
    while index < len(argv):
        arg = argv[index]
        if isinstance(arg, str) and arg.startswith("--startup-paths-file="):
            startup_paths_file = arg.split("=", 1)[1].strip().strip('"')
        elif arg == "--startup-paths-file" and index + 1 < len(argv):
            index += 1
            startup_paths_file = argv[index]
        elif arg and not str(arg).startswith("-"):
            paths.append(str(arg).strip('"'))
        index += 1

    for candidate in (Path(startup_paths_file) if startup_paths_file else None, queue_file):
        if not candidate or not candidate.is_file():
            continue
        try:
            data = json.loads(candidate.read_text(encoding="utf-8-sig"))
            if not isinstance(data, list):
                raise ValueError("La cola de archivos debe ser una lista JSON.")
            paths.extend(str(value) for value in data if value)
            candidate.unlink()
        except (OSError, ValueError, TypeError):
            logging.getLogger(__name__).exception("No se pudo leer la cola inicial: %s", candidate)

    return list(dict.fromkeys(path for path in paths if path))


def verify_ffmpeg():
    """Check that FFmpeg is available for media decoding."""
    try:
        from pydub import AudioSegment

        ffmpeg_config = getattr(AudioSegment, "ffmpeg", None) or getattr(AudioSegment, "converter", None)
        if ffmpeg_config and (Path(str(ffmpeg_config)).exists() or shutil.which(str(ffmpeg_config))):
            logging.getLogger(__name__).info("FFmpeg disponible: %s", ffmpeg_config)
            return True
        if shutil.which("ffmpeg"):
            logging.getLogger(__name__).info("FFmpeg disponible en PATH.")
            return True
        logging.getLogger(__name__).warning("FFmpeg no está disponible en PATH ni en los recursos locales.")
        return False
    except Exception:
        logging.getLogger(__name__).exception("Error al verificar FFmpeg.")
        return False


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    runtime_data_dir = _get_runtime_data_dir()
    handlers = [logging.FileHandler(runtime_data_dir / "app.log", encoding="utf-8")]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )
    logger = logging.getLogger(__name__)
    logger.info("Iniciando Transcriptor IA (interfaz web local).")

    import app_config
    from ui.web import TranscriptionService, start_local_server

    verify_ffmpeg()
    service = TranscriptionService(
        runtime_data_dir,
        app_config.WHISPER_DEVICE,
        app_config.WHISPER_MODEL,
    )
    queue_file = runtime_data_dir / "openwith_queue.json"
    for path in collect_startup_paths(argv, queue_file):
        try:
            service.add_local_path(path)
        except (OSError, ValueError) as exc:
            logger.warning("No se pudo añadir el archivo inicial %s: %s", path, exc)

    server = None
    server_thread = None
    try:
        server, url, server_thread = start_local_server(service)
        logger.info("Interfaz lista en %s", url)
        if sys.stdout:
            print(f"Transcriptor IA está disponible en {url}")
        server_thread.join()
    except KeyboardInterrupt:
        logger.info("Cerrando Transcriptor IA...")
    finally:
        # Keep the guard alive through interpreter shutdown (native worker threads).
        watchdog = threading.Timer(SHUTDOWN_TIMEOUT_SECONDS, _force_exit)
        watchdog.daemon = True
        watchdog.start()
        logger.info("Iniciando cierre del servidor HTTP.")
        if server:
            if server_thread and server_thread.is_alive():
                server.shutdown()
            logger.info("Bucle HTTP detenido; cerrando conexiones.")
            server.server_close()
        logger.info("Servidor cerrado; deteniendo trabajos y liberando recursos.")
        service.close()
        logger.info("Cierre de Transcriptor IA finalizado.")
        if __name__ != "__main__":
            watchdog.cancel()
    return 0


if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    raise SystemExit(main())
