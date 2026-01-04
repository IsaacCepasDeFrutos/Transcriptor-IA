# transcribe/job.py
from enum import Enum, auto
from pathlib import Path
from typing import List, Optional, Tuple
import uuid
import time

class JobStatus(Enum):
    CREATED = auto()
    RUNNING = auto()
    DONE = auto()
    ERROR = auto()

class TranscriptionJob:
    """
    Representa un trabajo de transcripción completo
    (archivo + configuración + estado + resultado)
    """

    def __init__(
        self,
        file_path: str,
        model_name: str,
        device: str,
        segments: Optional[List[Tuple[int, int]]] = None
    ):
        # Identificador único del job
        self.job_id: str = str(uuid.uuid4())

        self.file_path = Path(file_path)
        self.model_name = model_name
        self.device = device
        self.segments = segments or [None]

        self.status: JobStatus = JobStatus.CREATED
        self.progress: float = 0.0

        self.results: List[str] = ["" for _ in self.segments]
        self.error: Optional[str] = None
        self.output_path: Optional[Path] = None
        # Seguimiento para UI/ETA
        self.start_time: Optional[float] = None
        self.status_message: str = "Creado"
        self.eta_seconds: Optional[float] = None

    # -----------------------
    # Métodos de estado
    # -----------------------

    def start(self):
        self.status = JobStatus.RUNNING
        self.progress = 0.0
        self.start_time = time.time()
        self.status_message = "Iniciado"

    def set_progress(self, completed: int):
        total = len(self.segments)
        self.progress = completed / total if total else 1.0

    def update_status(self, status_message: str, progress: Optional[float] = None, eta_seconds: Optional[float] = None):
        """Actualizar estado legible por UI y estimación de tiempo en segundos."""
        self.status_message = status_message
        if progress is not None:
            # mantener coherencia con progress 0..1
            try:
                self.progress = float(progress)
            except Exception:
                pass
        if eta_seconds is not None:
            self.eta_seconds = float(eta_seconds)

    def get_eta_str(self) -> str:
        if not self.eta_seconds:
            return "-"
        s = int(self.eta_seconds)
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        if h:
            return f"{h}h {m}m {sec}s"
        if m:
            return f"{m}m {sec}s"
        return f"{sec}s"

    def finish(self):
        self.status = JobStatus.DONE
        self.progress = 1.0

    def fail(self, error_message: str):
        self.status = JobStatus.ERROR
        self.error = error_message

    # -----------------------
    # Resultados
    # -----------------------

    def set_result(self, index: int, text: str):
        self.results[index] = text

    def get_final_text(self) -> str:
        return "\n".join(self.results)

    def get_output_path(self) -> Path:
        # Si se guardó con otro formato, devolver esa ruta; si no, usar .txt por defecto
        return self.output_path if self.output_path is not None else self.file_path.with_suffix(".txt")
