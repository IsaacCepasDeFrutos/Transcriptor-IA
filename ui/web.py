"""Loopback-only web interface for local transcription."""
from collections import deque
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import sys
import threading
import time
from urllib.parse import quote, unquote, urlparse
import uuid

from transcribe.job import TranscriptionJob, JobStatus
from transcribe.media import validate_audio_file
from transcribe.model_manager import QueueModelManager
from transcribe.settings import PRESETS, OutputFormat, TranscriptStyle, TranscriptionSettings
from transcribe.text_correction import MODELS, correct_text, correction_error_message, install_model, model_directory, model_installed, read_document, recommended_model, write_document
from ui.event_bus import EventBus, EventType
from ui.lifecycle import DEFAULT_IDLE_MINUTES, LifecycleManager

logger = logging.getLogger(__name__)
HOST = "127.0.0.1"
CHUNK_SIZE = 1024 * 1024
CLIENT_MONITOR_INTERVAL_SECONDS = 1
ALLOWED_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma",
    ".aiff", ".aif", ".amr", ".ac3", ".mka", ".mpa", ".mp2", ".caf",
    ".mp4", ".m4v", ".mov", ".mkv", ".avi", ".wmv", ".flv", ".webm",
    ".mpeg", ".mpg", ".3gp", ".3g2", ".ts", ".m2ts", ".mts",
}
DEFAULT_SETTINGS = {
    "model": "small", "format": "TXT", "style": "PLAIN",
    "segment_videos": False, "language": "auto",
    "temperature": 0.0, "beam_size": 5,
    "auto_correct": True, "correction_model": None,
    "idle_enabled": True, "idle_minutes": DEFAULT_IDLE_MINUTES,
}
FAST_MODE_NOTICE = "Se ha retirado «Modo rápido»: no aplicaba una optimización real. Tus demás ajustes se conservan."
WHISPER_MODEL_FILES = {
    "tiny": "tiny.pt", "base": "base.pt", "small": "small.pt",
    "medium": "medium.pt", "large": "large-v3.pt",
}


def whisper_model_path(name):
    if not isinstance(name, str) or name not in WHISPER_MODEL_FILES:
        raise ValueError("Modelo de transcripción no válido.")
    cache = Path(os.getenv("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    return cache / "whisper" / WHISPER_MODEL_FILES[name]


def default_web_root():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        executable_dir = Path(sys.executable).parent
        candidates = (
            Path(sys._MEIPASS) / "web",
            executable_dir / "web",
            executable_dir.parent / "Resources" / "web",
        )
        return next((path for path in candidates if (path / "index.html").is_file()), candidates[0])
    return Path(__file__).with_name("web_dist") / "browser"


def _safe_filename(value):
    value = unquote(str(value or "")).replace("\\", "/")
    value = value.rsplit("/", 1)[-1]
    value = "".join(c for c in value if c >= " " and c not in "\x7f")
    value = value.strip().strip(".")
    if not value or value in {".", ".."}:
        raise ValueError("El nombre del archivo no es válido.")
    if Path(value).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError("Formato multimedia no compatible.")
    return value


def _safe_relative_filename(value):
    value = unquote(str(value or "")).replace("\\", "/")
    if not value or value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("La ruta relativa del archivo no es válida.")
    parts = value.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        raise ValueError("La ruta relativa del archivo no es válida.")
    forbidden = set('<>:"|?*')
    reserved_names = {"CON", "PRN", "AUX", "NUL"} | {
        f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
    }
    for part in parts:
        if (
            part != part.rstrip(" .")
            or any(ord(char) < 32 or ord(char) == 127 or char in forbidden for char in part)
            or part.split(".", 1)[0].upper() in reserved_names
        ):
            raise ValueError("La ruta relativa contiene un nombre no válido.")
    parts[-1] = _safe_filename(parts[-1])
    return PurePosixPath(*parts)


def _validate_settings(raw):
    if not isinstance(raw, dict):
        raise ValueError("La configuración debe ser un objeto JSON.")
    settings = dict(DEFAULT_SETTINGS)
    settings.update(raw)
    preset = raw.get("preset")
    if preset is not None:
        if not isinstance(preset, str) or preset not in {*PRESETS, "custom"}:
            raise ValueError("Preset no válido.")
        if preset in PRESETS:
            if any(key in raw and raw[key] != value for key, value in PRESETS[preset].items()):
                preset = "custom"
            else:
                settings.update(PRESETS[preset])
    if not isinstance(settings["model"], str) or settings["model"] not in {"tiny", "base", "small", "medium", "large"}:
        raise ValueError("Modelo no válido.")
    if not isinstance(settings["format"], str) or settings["format"] not in {item.name for item in OutputFormat}:
        raise ValueError("Formato de salida no válido.")
    if not isinstance(settings["style"], str) or settings["style"] not in {item.name for item in TranscriptStyle}:
        raise ValueError("Estilo de transcripción no válido.")
    if settings["correction_model"] is None:
        settings["correction_model"] = recommended_model()
    if not isinstance(settings["correction_model"], str) or settings["correction_model"] not in MODELS:
        raise ValueError("Modelo de corrección no válido.")
    if not isinstance(settings["language"], str) or len(settings["language"]) > 20:
        raise ValueError("Idioma no válido.")
    temperature = settings["temperature"]
    if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or not 0 <= temperature <= 1:
        raise ValueError("La temperatura debe estar entre 0 y 1.")
    beam = settings["beam_size"]
    if isinstance(beam, bool) or not isinstance(beam, int) or not 1 <= beam <= 10:
        raise ValueError("Beam size debe estar entre 1 y 10.")
    if type(settings["idle_minutes"]) is not int or not 1 <= settings["idle_minutes"] <= 1440:
        raise ValueError("El tiempo de inactividad debe ser de 1 a 1440 minutos.")
    for key in ("segment_videos", "auto_correct", "idle_enabled"):
        if not isinstance(settings[key], bool):
            raise ValueError(f"{key} debe ser booleano.")
    if "fast_mode" in settings and not isinstance(settings["fast_mode"], bool):
        raise ValueError("fast_mode debe ser booleano.")
    settings.pop("fast_mode", None)
    if preset is None:
        preset = next((name for name, options in PRESETS.items()
                       if all(settings[key] == value for key, value in options.items())), "custom")
    settings["preset"] = preset
    return settings


class TranscriptionService:
    """Owns the in-memory queue, worker and app-private upload/output folders."""
    def __init__(self, data_dir, device="cpu", default_model="small", worker_factory=None, media_validator=None):
        self.data_dir = Path(data_dir).resolve()
        self.upload_dir = self.data_dir / "web_uploads"
        self.output_dir = self.data_dir / "Transcripciones"
        self.upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.config_path = self.data_dir / "user_config.json"
        defaults = dict(DEFAULT_SETTINGS, model=default_model)
        self.settings = defaults
        self.warnings = []
        migrate_fast_mode = False
        try:
            if self.config_path.exists():
                saved = json.loads(self.config_path.read_text(encoding="utf-8"))
                if not isinstance(saved, dict):
                    raise ValueError("La configuración debe ser un objeto JSON.")
                migrate_fast_mode = "fast_mode" in saved
                if saved.get("fast_mode"):
                    self.warnings.append(FAST_MODE_NOTICE)
                self.settings = _validate_settings(dict(defaults, **saved))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            logger.warning("No se pudo leer la configuración web; se usarán los valores predeterminados.")
        self.settings = _validate_settings(self.settings)
        self.device = device
        self.worker_factory = worker_factory
        self.media_validator = media_validator or validate_audio_file
        self._lock = threading.RLock()
        self._jobs = {}
        self._pending = deque()
        self._queue_started = False
        self._correction_pending = deque()
        self._automatic_pending = deque()
        self._model_download = {
            "status": "idle", "phase": "idle", "model": None, "error": None,
            "message": "", "completed_files": 0, "total_files": None, "logs": [],
        }
        self._download_started_at = None
        self._download_updated_at = None
        self._download_finished_at = None
        self._download_thread = None
        self._active_id = None
        self._worker = None
        self._dispatcher = None
        self._events = EventBus()
        self._stopping = False
        self._transfers = 0
        self._models = QueueModelManager()
        if migrate_fast_mode:
            self.set_settings(self.settings)

    def _ensure_open(self):
        if self._stopping:
            raise ValueError("La aplicación se está cerrando.")

    @contextmanager
    def transfer(self):
        with self._lock:
            self._ensure_open()
            self._transfers += 1
        try:
            yield
        finally:
            with self._lock:
                self._transfers -= 1

    def _busy(self):
        return bool(self._transfers or self._dispatcher or self._model_download["status"] == "running")

    def lifecycle_state(self, lifecycle, *, check_shutdown=False):
        with self._lock:
            state = lifecycle.state(self._busy(), self.settings["idle_enabled"], self.settings["idle_minutes"])
            # Reserve shutdown under the same lock as starting work.
            if state["phase"] == "closing":
                if check_shutdown:
                    self._stopping = True
                elif not self._stopping:
                    state.update(phase="countdown", remaining_seconds=0)
            return state

    def request_shutdown(self, lifecycle, mode):
        with self._lock:
            if mode == "wait":
                lifecycle.close_after_queue()
                return False
            if mode not in ("idle", "cancel"):
                raise ValueError("Modo de cierre no válido.")
            if mode == "idle" and self._busy():
                raise ValueError("Hay trabajos en curso. Confirma cómo quieres cerrar la aplicación.")
            self._stopping = True
            return True

    def add_stream(self, filename, stream, length, relative_path=None):
        safe_path = _safe_relative_filename(relative_path if relative_path is not None else filename)
        if length <= 0:
            raise ValueError("El archivo está vacío.")
        if length > shutil.disk_usage(self.upload_dir).free:
            raise OSError("No hay espacio disponible suficiente para guardar el archivo.")
        job_id = str(uuid.uuid4())
        staging = self.upload_dir / job_id
        staging.mkdir(mode=0o700)
        target = staging.joinpath(*safe_path.parts)
        remaining = length
        try:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with target.open("xb") as output:
                while remaining:
                    chunk = stream.read(min(CHUNK_SIZE, remaining))
                    if not chunk:
                        raise ValueError("La carga terminó antes de completarse.")
                    output.write(chunk)
                    remaining -= len(chunk)
                output.flush()
                os.fsync(output.fileno())
            validation = self.media_validator(target)
            if not validation["valid"]:
                raise ValueError(
                    f"El archivo no contiene audio/vídeo válido: {validation['error'] or 'formato no reconocido'}"
                )
            with self._lock:
                self._ensure_open()
                self._jobs[job_id] = {
                    "id": job_id, "name": safe_path.as_posix(), "path": target,
                    "staging": staging, "status": "queued", "progress": 0.0,
                    "message": "En cola", "message_is_detail": False, "eta": None, "output": None,
                    "error": None, "logs": [], "worker": None,
                    "validation": validation,
                    "cancel_requested": False,
                    "correction_status": "idle", "correction_progress": 0.0,
                    "correction_eta": None, "correction_error": None,
                    "corrected_output": None, "correction_cancel": threading.Event(),
                    "correction_logs": [], "correction_started_at": None,
                    "correction_finished_at": None,
                    "correction_has_rejected_changes": False,
                }
                self._pending.append(job_id)
            return job_id
        except Exception:
            self._remove_staging(staging)
            raise

    def add_local_path(self, file_path):
        source = Path(file_path).expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError("La ruta no es un archivo.")
        with source.open("rb") as stream:
            return self.add_stream(source.name, stream, source.stat().st_size)

    def set_settings(self, raw):
        settings = _validate_settings(raw)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.data_dir, delete=False) as out:
                temp_name = out.name
                json.dump(settings, out, ensure_ascii=False, indent=2)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp_name, self.config_path)
        except OSError:
            if temp_name:
                Path(temp_name).unlink(missing_ok=True)
            raise
        with self._lock:
            self.settings = settings
            if raw.get("fast_mode") and FAST_MODE_NOTICE not in self.warnings:
                self.warnings.append(FAST_MODE_NOTICE)
        return settings

    def start_queue(self):
        with self._lock:
            self._ensure_open()
            if not any(self._jobs[jid]["status"] == "queued" for jid in self._pending):
                raise ValueError("La cola está vacía.")
            self._queue_started = True
            if not self._dispatcher or not self._dispatcher.is_alive():
                self._dispatcher = threading.Thread(target=self._dispatch, name="transcription-queue", daemon=True)
                self._dispatcher.start()

    def install_correction_model(self, name):
        if not isinstance(name, str) or name not in MODELS:
            raise ValueError("Modelo de corrección no válido.")
        with self._lock:
            self._ensure_open()
            if self._model_download["status"] == "running":
                if self._model_download["model"] == name:
                    return
                raise ValueError("Ya hay un modelo descargándose.")
            now = time.monotonic()
            self._download_started_at = self._download_updated_at = now
            self._download_finished_at = None
            self._model_download = {
                "status": "running", "phase": "preparing", "model": name, "error": None,
                "message": "", "completed_files": 0, "total_files": None, "logs": [],
            }
            if model_installed(self.data_dir, name):
                self._download_progress("done", 0, None, "El modelo ya está instalado y verificado.")
                self._model_download["status"] = "done"
                self._download_finished_at = time.monotonic()
                return
            self._download_progress("preparing", 0, None, "Preparando la descarga del modelo.")
            self._download_thread = threading.Thread(target=self._download_model, args=(name,), daemon=True)
            self._download_thread.start()

    def uninstall_model(self, kind, name):
        if kind == "whisper":
            target = whisper_model_path(name)
        elif kind == "correction":
            if not isinstance(name, str):
                raise ValueError("Modelo de corrección no válido.")
            target = model_directory(self.data_dir, name)
        else:
            raise ValueError("Tipo de modelo no válido.")
        with self._lock:
            if self._stopping:
                raise ValueError("La aplicación se está cerrando.")
            if self._active_id is not None or any(
                record["status"] in {"queued", "running", "paused", "cancelling"}
                or record["correction_status"] in {"queued", "running", "cancelling"}
                for record in self._jobs.values()
            ):
                raise ValueError("Termina o cancela los trabajos pendientes antes de desinstalar modelos.")
            if self._model_download["status"] == "running":
                raise ValueError("Espera a que termine la descarga antes de desinstalar modelos.")
            # Never follow a redirected cache directory when recursively deleting weights.
            if kind == "correction" and (
                target.is_symlink() or target.resolve().parent != (self.data_dir / "correction_models").absolute()
            ):
                raise ValueError("La carpeta del modelo está redirigida; no se puede desinstalar desde la aplicación.")
            if not target.exists():
                raise ValueError("El modelo ya no está instalado.")
            self._release_models()
            if kind == "whisper":
                target.unlink()
            else:
                shutil.rmtree(target)
                if self._model_download["model"] == name:
                    self._model_download.update(
                        status="idle", phase="idle", message="", error=None, model=None,
                        completed_files=0, total_files=None, logs=[],
                    )
                    self._download_started_at = self._download_updated_at = self._download_finished_at = None
            logger.info("Modelo %s %s desinstalado de %s", kind, name, target)

    def _download_progress(self, phase, completed, total, message):
        with self._lock:
            download = self._model_download
            if (
                phase == download["phase"] and message == download["message"]
                and (phase != "downloading" or (
                    completed == download["completed_files"] and total == download["total_files"]
                ))
            ):
                return
            download.update(phase=phase, message=message)
            if phase == "downloading":
                download.update(completed_files=completed, total_files=total)
            download["logs"].append(f"[{time.strftime('%H:%M:%S')}] {message}")
            del download["logs"][:-100]
            self._download_updated_at = time.monotonic()
            logger.info("Modelo de corrección %s: %s", download["model"], message)

    def _download_model(self, name):
        try:
            install_model(self.data_dir, name, progress=self._download_progress)
            if not model_installed(self.data_dir, name):
                raise RuntimeError("La descarga terminó, pero el modelo no está completo. Puedes reintentarlo.")
        except Exception as exc:
            logger.exception("No se pudo descargar el modelo de corrección")
            with self._lock:
                self._download_progress("error", 0, None, f"No se pudo instalar el modelo: {exc}")
                self._model_download.update(status="error", error=str(exc))
                self._download_finished_at = time.monotonic()
        else:
            with self._lock:
                self._download_progress("done", 0, None, "Modelo instalado y verificado. Listo para usar sin conexión.")
                self._model_download.update(status="done", error=None)
                self._download_finished_at = time.monotonic()

    def correct(self, job_id):
        with self._lock:
            self._ensure_open()
            record = self._require_job(job_id)
            if record["status"] != "done" or not record["output"]:
                raise ValueError("La transcripción todavía no está disponible.")
            if record.get("worker") and record["worker"].is_alive():
                raise ValueError("La transcripción todavía está finalizando.")
            if record["output"].suffix.lower() not in {".txt", ".docx", ".odt"}:
                raise ValueError("Los subtítulos no admiten corrección.")
            if record["correction_status"] in {"queued", "running", "cancelling"}:
                raise ValueError("La corrección ya está en curso.")
            self._enqueue_correction(record, self.settings["correction_model"])
            if not self._dispatcher or not self._dispatcher.is_alive():
                self._dispatcher = threading.Thread(target=self._dispatch, name="transcription-queue", daemon=True)
                self._dispatcher.start()

    def _enqueue_correction(self, record, model, *, automatic=False):
        record["correction_model"] = model
        record["correction_status"] = "queued"
        record["correction_message"] = "En cola"
        record["correction_message_is_detail"] = False
        record["correction_progress"] = 0.0
        record["correction_eta"] = None
        record["correction_error"] = None
        record["correction_has_rejected_changes"] = False
        record["correction_logs"] = []
        record["correction_started_at"] = record["correction_finished_at"] = None
        self._log_correction(record, f"Corrección en cola con el modelo {model}.")
        record["correction_cancel"].clear()
        queue = self._automatic_pending if automatic else self._correction_pending
        queue.append(record["id"])

    def _log_correction(self, record, message, level=logging.INFO):
        with self._lock:
            record["correction_logs"].append(f"[{time.strftime('%H:%M:%S')}] {message}")
            del record["correction_logs"][:-100]
            logger.log(level, "Corrección del trabajo %s: %s", record["id"], message)

    def cancel_correction(self, job_id):
        with self._lock:
            record = self._require_job(job_id)
            if record["correction_status"] not in {"queued", "running"}:
                raise ValueError("No hay una corrección en curso.")
            record["correction_cancel"].set()
            if record["correction_status"] == "queued":
                queue = self._correction_pending if job_id in self._correction_pending else self._automatic_pending
                queue.remove(job_id)
                record["correction_status"], record["correction_message"] = "cancelled", "Cancelada"
            else:
                record["correction_status"], record["correction_message"] = "cancelling", "Cancelando"
            record["correction_message_is_detail"] = False
            self._log_correction(record, "Cancelación solicitada; se aplicará en el siguiente punto de control.")

    def _release_models(self):
        self._models.release()

    def _dispatch(self):
        correcting = False
        while True:
            with self._lock:
                while self._pending and self._jobs[self._pending[0]]["status"] != "queued":
                    self._pending.popleft()
                # Manual requests go first. Keep Whisper loaded across the transcription batch.
                queue = self._correction_pending or (self._queue_started and self._pending) or self._automatic_pending
                if self._stopping or not queue:
                    self._release_models()
                    self._queue_started = False
                    self._dispatcher = None
                    return
                correction = queue is not self._pending
                job_id = queue.popleft()
                record = self._jobs[job_id]
                if correction:
                    record["correction_status"] = "running"
                    record["correction_started_at"] = time.monotonic()
                else:
                    record["status"] = "running"
                    record["message"] = "Iniciando"
                    record["message_is_detail"] = False
                self._active_id = job_id
            try:
                if correction != correcting:
                    self._release_models()
                    correcting = correction
                if correction:
                    self._run_correction(record)
                else:
                    self._run_record(record)
            except Exception as exc:
                self._release_models()
                logger.exception("Error al procesar trabajo web %s", job_id)
                with self._lock:
                    if correction:
                        record["correction_status"] = "error"
                        record["correction_message"] = "Error de corrección"
                        record["correction_message_is_detail"] = False
                        record["correction_error"] = correction_error_message(exc, record["correction_model"])
                        if record["correction_error"] != str(exc):
                            self._log_correction(record, f"Detalle técnico: {type(exc).__name__}: {exc}", logging.ERROR)
                        self._log_correction(record, f"Error de corrección: {record['correction_error']}", logging.ERROR)
                        record["correction_eta"] = None
                    else:
                        record["status"] = "error"
                        record["error"] = str(exc)
                        record["message"] = "Error"
                        record["message_is_detail"] = False
            finally:
                if not correction:
                    try:
                        self._remove_staging(record["staging"])
                    except OSError:
                        logger.exception("No se pudo limpiar la carga temporal del trabajo %s", job_id)
                with self._lock:
                    if correction:
                        record["correction_finished_at"] = time.monotonic()
                    self._active_id = None
                    self._worker = None
                    record["worker"] = None

    def _run_correction(self, record):
        name = record["correction_model"]
        if not model_installed(self.data_dir, name):
            raise ValueError("El modelo de corrección no está instalado. Descárgalo desde configuración.")

        def progress(value, eta, message):
            with self._lock:
                if message != record.get("correction_message"):
                    self._log_correction(record, message)
                record["correction_progress"] = value
                record["correction_eta"] = eta
                record["correction_message"] = message
                record["correction_message_is_detail"] = True

        try:
            self._log_correction(record, f"Leyendo el documento original. Modelo seleccionado: {name}.")
            text = read_document(record["output"])
            result = correct_text(text, model_directory(self.data_dir, name), progress, record["correction_cancel"].is_set)
            if record["correction_cancel"].is_set():
                raise InterruptedError("Corrección cancelada.")
            source = record["output"]
            progress(record["correction_progress"], None, "Guardando el documento; el original se conserva")
            destination = source.with_name(f"{source.stem} - corregido{source.suffix}")
            number = 2
            while destination.exists():
                destination = source.with_name(f"{source.stem} - corregido ({number}){source.suffix}")
                number += 1
            temporary = destination.with_name(f".{uuid.uuid4().hex}{source.suffix}")
            try:
                write_document(temporary, result.text)
                if record["correction_cancel"].is_set():
                    raise InterruptedError("Corrección cancelada.")
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
            with self._lock:
                record["corrected_output"] = destination
                record["correction_status"] = "done"
                record["correction_message"] = "Completada"
                record["correction_has_rejected_changes"] = result.has_rejected_changes
                record["correction_message_is_detail"] = result.has_rejected_changes
                if result.has_rejected_changes:
                    record["correction_message"] = (
                        "Completada con aviso: se descartaron cambios dudosos y se conservaron los pasajes originales."
                        if result.text.strip() != text.strip() else
                        "Sin cambios: se rechazaron las propuestas del modelo y se conserva el texto original."
                    )
                    logger.warning("Se descartaron cambios del corrector en el trabajo web %s", record["id"])
                record["correction_progress"] = 1.0
                record["correction_eta"] = 0
                self._log_correction(record, record["correction_message"])
        except InterruptedError:
            with self._lock:
                record["correction_status"] = "cancelled"
                record["correction_message"] = "Cancelada"
                record["correction_message_is_detail"] = False
                record["correction_eta"] = None
                self._log_correction(record, "Corrección cancelada. El original se conserva.")

    def _make_worker(self, job):
        if self.worker_factory:
            return self.worker_factory(job, self._events)
        from transcribe.worker import TranscriptionWorker
        return TranscriptionWorker(job, self._events, model_manager=self._models)

    def _run_record(self, record):
        with self._lock:
            settings = dict(self.settings)
        language = settings["language"] if settings["language"] != "auto" else None
        job = TranscriptionJob(
            str(record["path"]), settings["model"], self.device, [None],
            validation=record["validation"],
        )
        if settings["segment_videos"]:
            job.auto_segment_duration = 60
        job.settings = TranscriptionSettings(
            output_format=OutputFormat[settings["format"]],
            style=TranscriptStyle[settings["style"]], language=language,
            temperature=settings["temperature"], beam_size=settings["beam_size"],
        )
        worker = self._make_worker(job)
        with self._lock:
            record["job"] = job
            record["worker"] = worker
            self._worker = worker
            if self._stopping or record["cancel_requested"]:
                record["cancel_requested"] = True
                worker.cancel()
        worker.start()
        while worker.is_alive():
            worker.join(0.2)
            self._consume_events(record)
        self._consume_events(record)
        with self._lock:
            if record["status"] not in {"done", "error", "cancelled"}:
                if record["cancel_requested"]:
                    record["status"], record["message"] = "cancelled", "Cancelado"
                elif job.status == JobStatus.DONE:
                    self._save_output(record, job.get_output_path())
                    record["status"], record["progress"], record["message"] = "done", 1.0, "Completado"
                else:
                    record["status"] = "error"
                    record["error"] = job.error or "El worker terminó sin completar la transcripción."
                    record["message"] = "Error"
                record["message_is_detail"] = False
            if record["status"] in {"error", "cancelled"}:
                self._release_models()
            elif not self._stopping and settings["auto_correct"] and record["output"] and record["output"].suffix.lower() in {".txt", ".docx", ".odt"}:
                self._enqueue_correction(record, settings["correction_model"], automatic=True)

    def _consume_events(self, record):
        while True:
            event = self._events.poll()
            if event is None:
                return
            if event.type == EventType.LOG:
                record["logs"].append(str(event.payload))
                record["logs"] = record["logs"][-100:]
            elif event.type == EventType.PROGRESS:
                try:
                    record["progress"] = max(0.0, min(1.0, float(event.payload)))
                except (TypeError, ValueError):
                    pass
            elif event.type == EventType.JOB_UPDATE:
                payload = event.payload or {}
                record["progress"] = max(0.0, min(1.0, float(payload.get("progress", record["progress"]))))
                record["message"] = str(payload.get("status", record["message"]))
                if "status" in payload:
                    record["message_is_detail"] = True
                record["eta"] = payload.get("eta")
            elif event.type == EventType.ERROR:
                if record["cancel_requested"]:
                    record["status"], record["message"] = "cancelled", "Cancelado"
                else:
                    record["status"], record["message"] = "error", "Error"
                    record["error"] = str(event.payload)
                record["message_is_detail"] = False
            elif event.type == EventType.DONE:
                self._save_output(record, event.payload.get_output_path())
                record["status"], record["progress"], record["message"] = "done", 1.0, "Completado"
                record["message_is_detail"] = False

    def _save_output(self, record, source):
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"No se encontró la transcripción generada: {source}")
        try:
            relative = source.resolve().relative_to(Path(record["staging"]).resolve())
        except ValueError as exc:
            raise ValueError("La transcripción generada está fuera de su carpeta temporal.") from exc
        destination = self.output_dir.joinpath(*relative.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        number = 2
        while destination.exists():
            destination = destination.with_name(f"{source.stem} ({number}){source.suffix}")
            number += 1
        temporary = self.output_dir / f".{uuid.uuid4().hex}.tmp"
        try:
            with source.open("rb") as inp, temporary.open("xb") as out:
                shutil.copyfileobj(inp, out, CHUNK_SIZE)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        record["output"] = destination

    def pause(self, job_id):
        with self._lock:
            record = self._require_job(job_id)
            if record["status"] != "running" or not record.get("worker"):
                raise ValueError("El trabajo no está en ejecución.")
            worker = record["worker"]
            job = record.get("job")
            worker.pause_with_checkpoint(
                current_segment_idx=job.start_segment_idx if job else 0,
                progress_pct=(job.progress * 100) if job else 0,
            )
            record["status"], record["message"] = "paused", "Pausado"
            record["message_is_detail"] = False

    def resume(self, job_id):
        with self._lock:
            record = self._require_job(job_id)
            if record["status"] != "paused" or not record.get("worker"):
                raise ValueError("El trabajo no está pausado.")
            record["worker"].resume()
            record["status"], record["message"] = "running", "Reanudando"
            record["message_is_detail"] = False

    def cancel(self, job_id):
        with self._lock:
            record = self._require_job(job_id)
            if record["status"] == "queued":
                self._remove_staging(record["staging"])
                record["status"], record["message"] = "cancelled", "Cancelado"
                record["message_is_detail"] = False
            elif record["status"] in {"running", "paused"}:
                record["cancel_requested"] = True
                record["status"], record["message"] = "cancelling", "Cancelando"
                record["message_is_detail"] = False
                if record.get("worker"):
                    record["worker"].cancel()
                return
            else:
                raise ValueError("El trabajo ya ha terminado.")

    def _removal_scope(self, record):
        if record["id"] == self._active_id or record["correction_status"] in {"queued", "running", "cancelling"}:
            return None
        if record["status"] == "queued":
            return "pending"
        if record["status"] in {"done", "error", "cancelled"}:
            return "finished"
        return None

    def remove_job(self, job_id):
        with self._lock:
            record = self._require_job(job_id)
            if not self._removal_scope(record):
                raise ValueError("No se puede quitar un trabajo en curso.")
            self._remove_jobs([job_id])

    def _remove_jobs(self, ids):
        try:
            for jid in ids:
                self._remove_staging(self._jobs[jid]["staging"])
                del self._jobs[jid]
        finally:
            self._pending = deque(jid for jid in self._pending if jid in self._jobs)

    def clear_queue(self, scope):
        if scope not in ("finished", "pending"):
            raise ValueError("Ámbito de limpieza no válido.")
        with self._lock:
            ids = [jid for jid, job in self._jobs.items() if self._removal_scope(job) == scope]
            self._remove_jobs(ids)
            return len(ids)

    def _require_job(self, job_id):
        try:
            return self._jobs[job_id]
        except KeyError as exc:
            raise KeyError("Trabajo no encontrado.") from exc

    def state(self):
        with self._lock:
            now = time.monotonic()
            download = dict(self._model_download, logs=list(self._model_download["logs"]))
            download["elapsed_seconds"] = (
                (self._download_finished_at if self._download_finished_at is not None else now) - self._download_started_at
                if self._download_started_at is not None else 0
            )
            download["inactive_seconds"] = (
                now - self._download_updated_at
                if download["status"] == "running" and self._download_updated_at is not None else 0
            )
            jobs = []
            for record in self._jobs.values():
                jobs.append({
                    "id": record["id"], "name": record["name"],
                    "removal_scope": self._removal_scope(record),
                    "status": record["status"], "progress": record["progress"],
                    "message": record["message"], "eta": record["eta"],
                    "message_is_detail": record.get("message_is_detail", True),
                    "output_name": record["output"].name if record["output"] else None,
                    "error": record["error"], "logs": list(record["logs"]),
                    "correction_status": record["correction_status"],
                    "correction_progress": record["correction_progress"],
                    "correction_eta": record["correction_eta"],
                    "correction_error": record["correction_error"],
                    "correction_message": record.get("correction_message", ""),
                    "correction_message_is_detail": record.get("correction_message_is_detail", True),
                    "correction_model": record.get("correction_model"),
                    "correction_logs": list(record["correction_logs"]),
                    "correction_has_rejected_changes": record["correction_has_rejected_changes"],
                    "correction_elapsed_seconds": (
                        (record["correction_finished_at"] if record["correction_finished_at"] is not None else now) - record["correction_started_at"]
                        if record["correction_started_at"] is not None else 0
                    ),
                    "corrected_output_name": record["corrected_output"].name if record["corrected_output"] else None,
                })
            return {"jobs": jobs, "settings": dict(self.settings), "active_id": self._active_id,
                    "warnings": list(self.warnings), "model_download": download,
                    "whisper_models": {name: {"installed": whisper_model_path(name).is_file()}
                                       for name in WHISPER_MODEL_FILES},
                    "correction_models": {name: {"installed": model_installed(self.data_dir, name),
                                                 "removable": model_directory(self.data_dir, name).exists(),
                                                 "size_gb": model["size_gb"]}
                                          for name, model in MODELS.items()}}

    def output_path(self, job_id, corrected=False):
        with self._lock:
            record = self._require_job(job_id)
            output = record.get("corrected_output" if corrected else "output")
            if not output or record["status"] != "done":
                raise ValueError("La transcripción todavía no está disponible.")
            return output

    def _remove_staging(self, staging):
        staging = Path(staging)
        if staging.parent == self.upload_dir and staging.name and staging.exists():
            shutil.rmtree(staging)

    def close(self, timeout=5):
        with self._lock:
            self._stopping = True
            for record in self._jobs.values():
                if record["correction_status"] in {"queued", "running", "cancelling"}:
                    record["correction_cancel"].set()
                    if record["correction_status"] == "queued":
                        record["correction_status"] = "cancelled"
                if record["status"] == "queued":
                    record["status"], record["message"] = "cancelled", "Cancelado al cerrar"
                    record["message_is_detail"] = False
            if self._worker:
                if self._active_id and self._jobs[self._active_id]["status"] in {"running", "paused"}:
                    record = self._jobs[self._active_id]
                    record["cancel_requested"] = True
                    record["status"], record["message"] = "cancelling", "Cancelando al cerrar"
                    record["message_is_detail"] = False
                self._worker.cancel()
            dispatcher = self._dispatcher
            download = getattr(self, "_download_thread", None)
            staging_paths = [record["staging"] for record in self._jobs.values() if record["id"] != self._active_id]
        deadline = time.monotonic() + timeout
        for thread in (dispatcher, download):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(max(0, deadline - time.monotonic()))
                if thread.is_alive():
                    logger.warning("Se agotó el plazo de cierre de %s.", thread.name)
        # A dispatcher inside native inference still owns its model and staging.
        if not dispatcher or not dispatcher.is_alive():
            self._release_models()
        for staging in staging_paths:
            self._remove_staging(staging)


def create_local_server(service, host=HOST, port=0, token=None, web_root=None, lifecycle=None):
    if host != HOST:
        raise ValueError("El servicio solo puede enlazarse a 127.0.0.1.")
    token = token or uuid.uuid4().hex
    web_root = Path(web_root or default_web_root()).resolve()
    if not web_root.is_dir() or not (web_root / "index.html").is_file():
        raise FileNotFoundError(f"No se encontró el frontend compilado en {web_root}.")

    class Handler(BaseHTTPRequestHandler):
        server_version = "TranscriptorIA/1.0"
        protocol_version = "HTTP/1.1"
        timeout = 30

        def log_message(self, fmt, *args):
            logger.debug("Web: " + fmt, *args)

        def _host_ok(self):
            return self.headers.get("Host", "").lower() == f"{host}:{self.server.server_port}".lower()

        def _authorized(self, mutation=False, beacon_token=None):
            if not self._host_ok():
                self._json(403, {"error": "Host no permitido."})
                return False
            if mutation:
                expected_origin = f"http://{host}:{self.server.server_port}"
                provided = self.headers.get("X-Transcriptor-Token", beacon_token)
                if self.headers.get("Origin") != expected_origin or provided != token:
                    self._json(403, {"error": "Solicitud no autorizada."})
                    return False
            return True

        def _json(self, status, value):
            body = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

        def _body_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                raise ValueError("Cuerpo JSON ausente o demasiado grande.")
            value = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("Se esperaba un objeto JSON.")
            return value

        def do_GET(self):
            if not self._host_ok():
                self._json(403, {"error": "Host no permitido."})
                return
            path = urlparse(self.path).path
            if path == "/health":
                self._json(200, {"ready": True})
            elif path == "/api/state":
                if not self._authorized():
                    return
                self._json(200, {**service.state(), "lifecycle": service.lifecycle_state(self.server.lifecycle)})
            elif re.fullmatch(r"/api/jobs/[a-f0-9-]+/(output|corrected-output)", path):
                if not self._authorized():
                    return
                match = re.fullmatch(r"/api/jobs/([a-f0-9-]+)/(output|corrected-output)", path)
                job_id, output_type = match.groups()
                try:
                    with service.transfer():
                        self._send_output(job_id, output_type == "corrected-output")
                except KeyError as exc:
                    self._json(404, {"error": str(exc)})
                except (ValueError, OSError) as exc:
                    self._json(404, {"error": str(exc)})
            else:
                self._send_static(path)

        def _send_static(self, path):
            relative = "index.html" if path == "/" else unquote(path.lstrip("/"))
            try:
                target = (web_root / relative).resolve()
                target.relative_to(web_root)
            except (OSError, ValueError):
                self._json(404, {"error": "Recurso no encontrado."})
                return
            if not target.is_file():
                self._json(404, {"error": "Recurso no encontrado."})
                return
            body = target.read_bytes()
            if target == web_root / "index.html":
                body = body.decode("utf-8").replace("__TRANSCRIPTOR_TOKEN__", token).encode("utf-8")
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(body)

        def _send_output(self, job_id, corrected=False):
            path = service.output_path(job_id, corrected)
            size = path.stat().st_size
            filename = path.name
            fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "")
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}")
            self.send_header("Content-Length", str(size))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            with path.open("rb") as source:
                shutil.copyfileobj(source, self.wfile, CHUNK_SIZE)

        def do_DELETE(self):
            if not self._authorized(mutation=True):
                return
            match = re.fullmatch(r"/api/jobs/([a-f0-9-]+)", urlparse(self.path).path)
            if not match:
                self._json(404, {"error": "Ruta no encontrada."})
                return
            try:
                service.remove_job(match.group(1))
                self._json(200, {"removed": True})
            except KeyError as exc:
                self._json(404, {"error": str(exc)})
            except (ValueError, OSError) as exc:
                self._json(400, {"error": str(exc)})

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                if path == "/api/lifecycle/leave":
                    # Only pagehide beacons may carry the token in the JSON body.
                    body = self._body_json()
                    if self._authorized(mutation=True, beacon_token=body.get("token")):
                        self.server.lifecycle.leave(body.get("client_id"))
                        self._json(200, {"left": True})
                    return
                if not self._authorized(mutation=True):
                    return
                if path == "/api/files":
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0:
                        raise ValueError("El archivo está vacío.")
                    filename = self.headers.get("X-Filename", "")
                    relative_path = self.headers.get("X-Relative-Path")
                    with service.transfer():
                        job_id = service.add_stream(filename, self.rfile, length, relative_path)
                    self._json(201, {"id": job_id})
                elif path == "/api/queue/clear":
                    self._json(200, {"removed": service.clear_queue(self._body_json().get("scope"))})
                elif path == "/api/start":
                    service.start_queue()
                    self._json(202, {"started": True})
                elif path == "/api/correction-models/install":
                    body = self._body_json()
                    service.install_correction_model(body.get("model"))
                    self._json(202, {"started": True})
                elif path == "/api/models/uninstall":
                    body = self._body_json()
                    service.uninstall_model(body.get("kind"), body.get("model"))
                    self._json(200, {"removed": True})
                elif path == "/api/lifecycle/heartbeat":
                    body = self._body_json()
                    self.server.lifecycle.heartbeat(
                        body.get("client_id"), body.get("active", False), body.get("keep_open", False),
                    )
                    self._json(200, {"alive": True})
                elif path == "/api/shutdown":
                    body = self._body_json() if int(self.headers.get("Content-Length", "0")) else {}
                    immediate = service.request_shutdown(self.server.lifecycle, body.get("mode", "cancel"))
                    logger.info("Cierre manual solicitado: %s.", "inmediato" if immediate else "al terminar la cola")
                    try:
                        self._json(202, {"shutting_down": immediate})
                    finally:
                        if immediate:
                            self.server.shutdown()
                else:
                    match = re.fullmatch(r"/api/jobs/([a-f0-9-]+)/(pause|resume|cancel|correct|cancel_correction)", path)
                    if not match:
                        self._json(404, {"error": "Ruta no encontrada."})
                        return
                    job_id, action = match.groups()
                    getattr(service, action)(job_id)
                    self._json(200, {"updated": True})
            except KeyError as exc:
                self._json(404, {"error": str(exc)})
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                self._json(400, {"error": str(exc)})

        def do_PUT(self):
            if not self._authorized(mutation=True):
                return
            if urlparse(self.path).path != "/api/settings":
                self._json(404, {"error": "Ruta no encontrada."})
                return
            try:
                self._json(200, {"settings": service.set_settings(self._body_json())})
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                self._json(400, {"error": str(exc)})

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.block_on_close = False
    server.transcriptor_token = token
    server.lifecycle = lifecycle or LifecycleManager()
    return server


def _monitor_lifecycle(service, server, server_thread, interval):
    while server_thread.is_alive():
        time.sleep(interval)
        if not server_thread.is_alive():
            return
        state = service.lifecycle_state(server.lifecycle, check_shutdown=True)
        if state["phase"] == "closing":
            logger.info("Cerrando el servidor local. Motivo: %s.", state["reason"])
            server.shutdown()
            return


def start_local_server(
    service,
    host=HOST,
    port=0,
    open_browser=True,
    readiness_timeout=10,
    web_root=None,
    lifecycle=None,
    monitor_interval=CLIENT_MONITOR_INTERVAL_SECONDS,
):
    import urllib.request
    import webbrowser

    server = create_local_server(
        service,
        host,
        port,
        web_root=web_root,
        lifecycle=lifecycle,
    )
    url = f"http://{host}:{server.server_port}/"
    thread = threading.Thread(target=server.serve_forever, name="transcriptor-web-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + readiness_timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://{host}:{server.server_port}/health", timeout=0.5) as response:
                if response.status == 200:
                    break
        except OSError:
            time.sleep(0.05)
    else:
        server.shutdown()
        server.server_close()
        raise RuntimeError("El servidor local no estuvo listo a tiempo.")
    monitor_thread = threading.Thread(
        target=_monitor_lifecycle,
        args=(service, server, thread, monitor_interval),
        name="transcriptor-client-lifecycle",
        daemon=True,
    )
    monitor_thread.start()
    if open_browser:
        webbrowser.open(url, new=0)
    return server, url, thread
