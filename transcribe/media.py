"""Media decoding helpers that only require the bundled FFmpeg executable."""

import io
import logging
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


def validate_audio_file(file_path):
    """Validate that a supported file contains decodable audio and return its properties."""
    try:
        audio = load_audio_segment(file_path)
        duration = len(audio) / 1000.0
        channels = audio.channels
        frame_rate = audio.frame_rate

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
        }
    except Exception as exc:
        logger.error("Archivo inválido %s: %s", file_path, exc)
        return {
            "valid": False,
            "duration": None,
            "channels": None,
            "frame_rate": None,
            "error": str(exc),
        }
