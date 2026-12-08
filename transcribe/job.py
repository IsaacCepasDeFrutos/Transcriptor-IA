# transcribe/job.py
from enum import Enum, auto
from pathlib import Path
from typing import List, Optional, Tuple
import uuid
import time
import json
from datetime import datetime

class JobStatus(Enum):
    CREATED = auto()
    RUNNING = auto()
    DONE = auto()
    ERROR = auto()
    PAUSED = auto()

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
        segments: Optional[List[Tuple[int, int]]] = None,
        validation: Optional[dict] = None,
    ):
        # Identificador único del job
        self.job_id: str = str(uuid.uuid4())

        self.file_path = Path(file_path)
        self.model_name = model_name
        self.device = device
        self.segments = segments or [None]
        self.validation = validation
        self.auto_segment_duration = None

        self.status: JobStatus = JobStatus.CREATED
        self.progress: float = 0.0

        self.results: List[str] = ["" for _ in self.segments]
        self.error: Optional[str] = None
        self.output_path: Optional[Path] = None
        # Seguimiento para UI/ETA
        self.start_time: Optional[float] = None
        self.status_message: str = "Creado"
        self.eta_seconds: Optional[float] = None

        # Checkpoint (reanudación persistente entre sesiones)
        self.start_segment_idx: int = 0
        self.all_whisper_segments: List[dict] = []
        self.checkpoint_settings: Optional[dict] = None
        self._paused_at: Optional[dict] = None  # Metadata si fue pausado: {'segment_idx': idx, 'progress_pct': pct}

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

    # -----------------------
    # Checkpoint (reanudación persistente)
    # -----------------------

    @property
    def checkpoint_path(self) -> Path:
        """Ruta del archivo de checkpoint, junto al archivo de audio."""
        return self.file_path.with_name(self.file_path.name + '.ckpt.json')

    def save_checkpoint(self, settings_dict: dict = None, paused_at: dict = None) -> None:
        """Guarda el progreso parcial a disco. Se llama tras cada segmento completado o cuando se pausa.
        
        Args:
            settings_dict: Configuración de transcripción
            paused_at: Dict con metadata de pausa {'segment_idx': int, 'progress_pct': float}
        """
        try:
            data = {
                'version': 1,
                'file_path': str(self.file_path),
                'model_name': self.model_name,
                'device': self.device,
                'segments': [list(s) if s is not None else None for s in self.segments],
                'start_segment_idx': self.start_segment_idx,
                'results': {str(i): r for i, r in enumerate(self.results) if r},
                'all_whisper_segments': self.all_whisper_segments,
                'settings': settings_dict or {},
                'paused_at': paused_at,  # Metadata de pausa intra-segmento
                'saved_at': datetime.now().isoformat(),
            }
            self.checkpoint_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8'
            )
        except Exception:
            pass  # El checkpoint es best-effort; nunca bloquear la transcripción

    def delete_checkpoint(self) -> None:
        """Elimina el archivo de checkpoint tras completar exitosamente."""
        try:
            cp = self.checkpoint_path
            if cp.exists():
                cp.unlink()
        except Exception:
            pass

    @classmethod
    def from_checkpoint(cls, checkpoint_path) -> 'TranscriptionJob':
        """Crea un TranscriptionJob restaurado desde un checkpoint en disco."""
        data = json.loads(Path(checkpoint_path).read_text(encoding='utf-8'))
        if data.get('version', 0) != 1:
            raise ValueError(f"Versión de checkpoint no soportada: {data.get('version')}")
        raw_segs = data['segments']
        segments = [tuple(s) if s is not None else None for s in raw_segs]
        job = cls(
            file_path=data['file_path'],
            model_name=data['model_name'],
            device=data['device'],
            segments=segments,
        )
        # Restaurar resultados parciales de segmentos ya completados
        for idx_str, text in data.get('results', {}).items():
            idx = int(idx_str)
            if 0 <= idx < len(job.results):
                job.results[idx] = text
        job.start_segment_idx = data.get('start_segment_idx', 0)
        job.all_whisper_segments = data.get('all_whisper_segments', [])
        job.checkpoint_settings = data.get('settings', {})
        job._paused_at = data.get('paused_at')  # Guardar metadata de pausa para logging
        return job

    @staticmethod
    def get_checkpoint_path(file_path) -> Path:
        """Retorna la ruta del checkpoint para un archivo de audio dado."""
        p = Path(file_path)
        return p.with_name(p.name + '.ckpt.json')

    @staticmethod
    def has_checkpoint(file_path) -> bool:
        """Retorna True si existe un checkpoint reanudable para el archivo dado."""
        return TranscriptionJob.get_checkpoint_path(file_path).exists()
