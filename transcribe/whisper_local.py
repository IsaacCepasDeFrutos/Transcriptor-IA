# transcribe/whisper_local.py
import whisper
from pathlib import Path
from pydub import AudioSegment
from typing import Optional


def transcribe_file(model_name: str, device: str, file_path: str, segment: tuple = None) -> str:
    """
    Transcribe un archivo de audio/video usando Whisper.
    
    Parámetros:
    - model_name: modelo Whisper ("tiny", "base", "small", "medium", "large")
    - device: "cpu" o "cuda"
    - file_path: ruta del archivo (str o Path)
    - segment: tuple (start_sec, end_sec) para transcribir solo un segmento
    
    Retorna:
    - Texto transcrito (str)
    """

    # Asegurarse de que file_path sea str
    file_path = str(file_path)

    # Cargar modelo
    model = whisper.load_model(model_name, device=device)
    
    # Si se quiere un segmento, extraerlo temporalmente
    if segment:
        from app_config import get_temp_dir
        start, end = segment
        audio = AudioSegment.from_file(file_path)
        audio_segment = audio[start*1000:end*1000]  # convertir a milisegundos
        temp_file = get_temp_dir() / "temp_segment.wav"
        audio_segment.export(temp_file, format="wav")
        file_to_transcribe = str(temp_file)
    else:
        file_to_transcribe = file_path

    # Transcribir
    result = model.transcribe(file_to_transcribe)
    text = result.get("text", "")

    # Limpiar archivo temporal si existe
    if segment:
        temp_file.unlink(missing_ok=True)

    return text


def transcribe_with_model(model, file_path: str, segment: Optional[tuple] = None):
    """Transcribe using an already-loaded `model`.

    Returns the full `result` dict returned by Whisper (includes `text` and `segments`).
    """
    file_path = str(file_path)

    if segment:
        from app_config import get_temp_dir
        start, end = segment
        audio = AudioSegment.from_file(file_path)
        audio_segment = audio[start * 1000:end * 1000]
        temp_file = get_temp_dir() / "temp_segment.wav"
        audio_segment.export(temp_file, format="wav")
        file_to_transcribe = str(temp_file)
    else:
        file_to_transcribe = file_path

    result = model.transcribe(file_to_transcribe)

    if segment:
        temp_file.unlink(missing_ok=True)

    return result
