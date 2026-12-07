import io
import subprocess
import unittest
import wave
from unittest.mock import patch

from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

from transcribe.media import load_audio_segment, validate_audio_file


def _wav_bytes():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x00" * 1600)
    return buffer.getvalue()


class MediaDecodeTests(unittest.TestCase):
    def test_decodes_through_ffmpeg_without_ffprobe(self):
        decoded_wav = _wav_bytes()
        completed = subprocess.CompletedProcess(
            args=["ffmpeg"], returncode=0, stdout=decoded_wav, stderr=b""
        )
        with (
            patch.object(AudioSegment, "converter", "/bundled/ffmpeg"),
            patch("transcribe.media.subprocess.run", return_value=completed) as run,
        ):
            audio = load_audio_segment("source.mp4")

        self.assertEqual(len(audio), 100)
        run.assert_called_once_with(
            [
                "/bundled/ffmpeg",
                "-y",
                "-i",
                "source.mp4",
                "-map",
                "0:a:0",
                "-vn",
                "-f",
                "wav",
                "-",
            ],
            capture_output=True,
            check=False,
        )

    def test_reports_ffmpeg_decode_errors(self):
        completed = subprocess.CompletedProcess(
            args=["ffmpeg"], returncode=1, stdout=b"", stderr=b"invalid media"
        )
        with (
            patch.object(AudioSegment, "converter", "/bundled/ffmpeg"),
            patch("transcribe.media.subprocess.run", return_value=completed),
            self.assertRaisesRegex(CouldntDecodeError, "invalid media"),
        ):
            load_audio_segment("broken.mp4")

    def test_validate_audio_file_uses_audio_decoder_for_valid_media(self):
        audio = AudioSegment.silent(duration=250, frame_rate=8000)
        with patch("transcribe.media.load_audio_segment", return_value=audio):
            validation = validate_audio_file("source.wav")

        self.assertTrue(validation["valid"])
        self.assertEqual(validation["duration"], 0.25)
        self.assertEqual(validation["channels"], 1)
        self.assertEqual(validation["frame_rate"], 8000)

    def test_validate_audio_file_rejects_undecodable_content(self):
        with patch(
            "transcribe.media.load_audio_segment",
            side_effect=CouldntDecodeError("not audio"),
        ):
            validation = validate_audio_file("renamed.wav")

        self.assertFalse(validation["valid"])
        self.assertIn("not audio", validation["error"])


if __name__ == "__main__":
    unittest.main()
