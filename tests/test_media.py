import io
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import wave
from unittest.mock import patch

import numpy as np
from pydub import AudioSegment
from pydub.exceptions import CouldntDecodeError

from transcribe.job import JobStatus, TranscriptionJob
from transcribe.media import load_audio_segment, validate_audio_file, validation_is_current
from transcribe.settings import TranscriptionSettings
from transcribe.worker import TranscriptionWorker, generate_segments_by_duration
from ui.event_bus import EventBus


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


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg y ffprobe son necesarios")
class MediaValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audio = self.root / "source.wav"
        self.audio.write_bytes(_wav_bytes())

    def make_video(self, audio):
        video = self.root / ("with-audio.mp4" if audio else "silent.mp4")
        command = [
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=16x16:rate=10",
        ]
        if audio:
            command += ["-i", str(self.audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac"]
        command += ["-t", "0.1", "-c:v", "mpeg4", "-y", str(video)]
        subprocess.run(command, check=True, capture_output=True)
        return video

    def test_inspects_audio_and_video_without_decoding(self):
        for path in (self.audio, self.make_video(audio=True)):
            with self.subTest(path=path), patch("transcribe.media.load_audio_segment", side_effect=AssertionError):
                validation = validate_audio_file(path)
                self.assertTrue(validation["valid"], validation["error"])
                self.assertAlmostEqual(validation["duration"], 0.1, delta=0.03)
                self.assertEqual(validation["channels"], 1)
                self.assertEqual(validation["frame_rate"], 16000)
                self.assertTrue(validation_is_current(path, validation))

    def test_rejects_invalid_files_and_video_without_audio(self):
        invalid = self.root / "broken.mp4"
        invalid.write_bytes(b"not media")
        self.assertFalse(validate_audio_file(invalid)["valid"])
        validation = validate_audio_file(self.make_video(audio=False))
        self.assertFalse(validation["valid"])
        self.assertIn("ninguna pista de audio", validation["error"])

    def test_validation_expires_if_file_changes(self):
        validation = validate_audio_file(self.audio)
        self.audio.write_bytes(_wav_bytes() + b"changed")
        self.assertFalse(validation_is_current(self.audio, validation))

    def test_reports_unknown_codec_and_missing_ffprobe(self):
        unknown_codec = subprocess.CompletedProcess(
            args=["ffprobe"], returncode=0,
            stdout='{"streams":[{"codec_name":"unknown"}]}', stderr="",
        )
        with patch("transcribe.media.subprocess.run", return_value=unknown_codec):
            self.assertIn("códec", validate_audio_file(self.audio)["error"])
        with patch("transcribe.media.shutil.which", return_value=None):
            self.assertIn("ffprobe", validate_audio_file(self.audio)["error"])

    def test_segmented_worker_reuses_validation_and_decodes_once(self):
        validation = validate_audio_file(self.audio)
        job = TranscriptionJob(str(self.audio), "tiny", "cpu", [(0, 0.05), (0.05, 0.1)], validation)
        job.settings = TranscriptionSettings()
        samples = np.arange(1600, dtype=np.float32)
        received = []

        class FakeModel:
            def transcribe(self, audio, **_kwargs):
                received.append(audio.copy())
                return {"text": "hola", "segments": []}

        worker = TranscriptionWorker(job, EventBus())
        with (
            patch("transcribe.worker.validate_audio_file", side_effect=AssertionError("Repeated validation")),
            patch("transcribe.worker.whisper.load_model", return_value=FakeModel()),
            patch("transcribe.worker.whisper.load_audio", return_value=samples) as decode,
        ):
            worker.run()
        self.assertEqual(job.status, JobStatus.DONE)
        decode.assert_called_once_with(str(self.audio))
        self.assertEqual(len(received), 2)
        np.testing.assert_array_equal(np.concatenate(received), samples)

    def test_worker_revalidates_if_the_file_changes(self):
        validation = validate_audio_file(self.audio)
        self.audio.write_bytes(_wav_bytes() + b"changed")
        job = TranscriptionJob(str(self.audio), "tiny", "cpu", validation=validation)
        job.settings = TranscriptionSettings()

        class FakeModel:
            def transcribe(self, _audio, **_kwargs):
                return {"text": "hola", "segments": []}

        with (
            patch("transcribe.worker.validate_audio_file", wraps=validate_audio_file) as validate,
            patch("transcribe.worker.whisper.load_model", return_value=FakeModel()),
        ):
            TranscriptionWorker(job, EventBus()).run()
        self.assertEqual(job.status, JobStatus.DONE)
        validate.assert_called_once_with(self.audio)

    def test_segments_include_fractional_final_second(self):
        self.assertEqual(
            generate_segments_by_duration(self.audio, 60, duration=60.5),
            [(0, 60), (60, 60.5)],
        )


if __name__ == "__main__":
    unittest.main()
