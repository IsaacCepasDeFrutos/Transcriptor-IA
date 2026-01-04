# transcribe/settings.py
from enum import Enum, auto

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
        style: TranscriptStyle = TranscriptStyle.PLAIN
    ):
        self.output_format = output_format
        self.style = style
