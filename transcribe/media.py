"""Media decoding helpers that only require the bundled FFmpeg executable."""

import io
import subprocess

from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError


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
