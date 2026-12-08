# transcribe/settings.py
from enum import Enum, auto

PRESETS = {
    "fast": {"model": "tiny", "beam_size": 1, "temperature": 0.0},
    "balanced": {"model": "small", "beam_size": 5, "temperature": 0.0},
    "quality": {"model": "medium", "beam_size": 5, "temperature": 0.0},
}

class OutputFormat(Enum):
    TXT = auto()
    SRT = auto()
    VTT = auto()
    DOCX = auto()
    ODT = auto()

class TranscriptStyle(Enum):
    PLAIN = auto()        # solo texto plano
    TIMESTAMPED = auto()  # con timestamps por segmento

class TranscriptionSettings:
    """
    Configuración de la transcripción que el usuario puede elegir
    """
    def __init__(
        self,
        output_format: OutputFormat = OutputFormat.TXT,
        style: TranscriptStyle = TranscriptStyle.PLAIN,
        language: str = None,
        temperature: float = 0.0,
        beam_size: int = 5
    ):
        self.output_format = output_format
        self.style = style
        self.language = language  # None = auto-detect, o código ISO (e.g., 'es', 'en')
        self.temperature = temperature  # 0.0 = más determinista, 1.0 = más aleatorio
        self.beam_size = beam_size  # Tamaño del beam search (mayor = más preciso pero lento)
