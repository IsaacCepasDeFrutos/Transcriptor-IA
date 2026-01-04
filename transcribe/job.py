# transcribe/job.py
from enum import Enum, auto
from pathlib import Path
from typing import List, Optional, Tuple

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
        self.file_path = Path(file_path)
        self.model_name = model_name
        self.device = device
        self.segments = segments or [None]

        self.status: JobStatus = JobStatus.CREATED
        self.progress: float = 0.0

        self.results: List[str] = ["" for _ in self.segments]
        self.error: Optional[str] = None
        self.output_path: Optional[Path] = None

    # -----------------------
    # Métodos de estado
    # -----------------------

    def start(self):
        self.status = JobStatus.RUNNING
        self.progress = 0.0

    def set_progress(self, completed: int):
        total = len(self.segments)
        self.progress = completed / total if total else 1.0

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
