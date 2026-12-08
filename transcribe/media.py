"""Media inspection and decoding helpers."""

import io
import json
import logging
import math
from pathlib import Path
import shutil
import subprocess

from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

logger = logging.getLogger(__name__)


def load_audio_segment(file_path):
    """Decode a media file through FFmpeg without requiring a separate ffprobe."""
    command = [
        AudioSegment.converter,
        "-y",
        "-i",
        str(file_path),
        "-map",
        "0:a:0",
        "-vn",
        "-f",
        "wav",
        "-",
    ]
    result = subprocess.run(command, capture_output=True, check=False)
    if result.returncode != 0 or not result.stdout:
        detail = result.stderr.decode(errors="replace")
        raise CouldntDecodeError(
            f"FFmpeg no pudo decodificar {file_path!s} "
            f"(código {result.returncode}):\n{detail}"
        )
    return AudioSegment.from_file(io.BytesIO(result.stdout), format="wav")


def _file_signature(file_path):
    stat = Path(file_path).stat()
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


def validation_is_current(file_path, validation):
    if not validation or not validation.get("valid") or "signature" not in validation:
        return False
    try:
        return validation["signature"] == _file_signature(file_path)
    except OSError:
        return False


def validate_audio_file(file_path):
    """Inspect the first audio stream without decoding the entire media file."""
    try:
        signature = _file_signature(file_path)
        converter = shutil.which(str(AudioSegment.converter))
        ffprobe_name = "ffprobe.exe" if Path(str(AudioSegment.converter)).suffix.lower() == ".exe" else "ffprobe"
        bundled_probe = Path(converter).with_name(ffprobe_name) if converter else None
        ffprobe = str(bundled_probe) if bundled_probe and bundled_probe.is_file() else shutil.which(ffprobe_name)
        if not ffprobe:
            raise FileNotFoundError("No se encontró ffprobe; instala FFmpeg con ffprobe para validar archivos.")
        result = subprocess.run(
            [
                ffprobe, "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,duration,channels,sample_rate:format=duration",
                "-of", "json", str(file_path),
            ],
            capture_output=True, text=True, check=False,
        )
        if result.returncode:
            detail = result.stderr.strip() or f"código {result.returncode}"
            raise ValueError(f"No se pudo analizar el archivo: {detail}")
        metadata = json.loads(result.stdout)
        streams = metadata.get("streams", [])
        if not streams:
            raise ValueError("El archivo no contiene ninguna pista de audio.")
        stream = streams[0]
        if not stream.get("codec_name") or stream["codec_name"] == "unknown":
            raise ValueError("La pista de audio usa un códec no compatible o desconocido.")
        raw_duration = stream.get("duration")
        if raw_duration in (None, "N/A"):
            raw_duration = metadata.get("format", {}).get("duration")
        if raw_duration in (None, "N/A") or not stream.get("channels") or not stream.get("sample_rate"):
            raise ValueError("No se pudieron leer la duración o propiedades de la pista de audio.")
        duration = float(raw_duration)
        channels = int(stream["channels"])
        frame_rate = int(stream["sample_rate"])
        if not math.isfinite(duration) or duration <= 0 or channels <= 0 or frame_rate <= 0:
            raise ValueError("La pista de audio no tiene duración o propiedades válidas.")
        if signature != _file_signature(file_path):
            raise ValueError("El archivo cambió durante su validación.")

        logger.info(
            "Archivo válido: %s - Duración: %.2fs, Canales: %s, Rate: %sHz",
            file_path,
            duration,
            channels,
            frame_rate,
        )
        return {
            "valid": True,
            "duration": duration,
            "channels": channels,
            "frame_rate": frame_rate,
            "error": None,
            "signature": signature,
        }
    except (OSError, ValueError, TypeError, KeyError) as exc:
        logger.error("Archivo inválido %s: %s", file_path, exc)
        return {
            "valid": False,
            "duration": None,
            "channels": None,
            "frame_rate": None,
            "error": str(exc),
        }
