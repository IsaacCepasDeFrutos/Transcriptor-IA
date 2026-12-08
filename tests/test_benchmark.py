import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace
from unittest.mock import patch
import wave

from benchmarks import run
from benchmarks.synthetic import build_synthetic_corpus


class BenchmarkMetricsTests(unittest.TestCase):
    def test_normalization_and_rates(self):
        self.assertEqual(run.normalize_text("¡HOLA, mundo!"), "hola mundo")
        self.assertEqual(run.normalize_text("Can't can’t CAN‘T"), "cant cant cant")
        self.assertEqual(run.normalize_text("real-time"), "real time")
        self.assertEqual(run.error_rate("can't", "cant"), 0)
        self.assertEqual(run.error_rate("can’t", "cant", characters=True), 0)
        self.assertEqual(run.error_rate("one two", "one too"), 0.5)
        self.assertEqual(run.error_rate("abc", "adc", characters=True), 1 / 3)
        self.assertEqual(run.error_rate("", ""), 0)
        self.assertEqual(run.error_rate("", "x"), float("inf"))

    def test_language_and_timestamp_quality_are_explicit(self):
        metrics = run.transcription_metrics("hola mundo", "hola mundo", "es-MX", "es")
        self.assertTrue(metrics["language_correct"])
        forced_metrics = run.transcription_metrics(
            "hola mundo", "hola mundo", "es", "es", evaluate_language_detection=False
        )
        self.assertIsNone(forced_metrics["language_correct"])
        self.assertFalse(forced_metrics["language_detection_evaluated"])
        timestamps = run.timestamp_metrics(
            [{"start": 0.0, "end": 1.0, "text": "hola"}],
            [{"start": 0.1, "end": 1.2, "text": "hola"}],
            2.0,
        )
        self.assertTrue(timestamps["timestamp_valid"])
        self.assertAlmostEqual(
            timestamps["index_paired_boundary_diagnostic_mae_seconds"], 0.15
        )
        self.assertIn("not a validated alignment", timestamps["timestamp_pairing_policy"])
        invalid = run.timestamp_metrics(
            [{"start": 0.0, "end": 1.0, "text": "hola"}],
            [{"start": 1.5, "end": 1.0, "text": "hola"}],
            2.0,
        )
        self.assertFalse(invalid["timestamp_valid"])
        self.assertTrue(invalid["timestamp_violations"])
        self.assertEqual(invalid["unpaired_reference_segments"], 0)
        missing = run.timestamp_metrics(
            [{"start": 0.0, "end": 1.0, "text": "hola"}], [], 2.0
        )
        self.assertFalse(missing["timestamp_valid"])
        self.assertEqual(missing["unpaired_reference_segments"], 1)
        nan_result = run.timestamp_metrics(
            [{"start": 0.0, "end": 1.0, "text": "hola"}],
            [{"start": float("nan"), "end": 1.0, "text": "hola"}],
            2.0,
        )
        self.assertFalse(nan_result["timestamp_valid"])
        self.assertIsNone(nan_result["index_paired_boundary_diagnostic_mae_seconds"])

    def test_faster_whisper_generator_is_consumed_and_timestamped(self):
        class FakeModel:
            def transcribe(self, audio, **kwargs):
                self.parameters = kwargs

                def segments():
                    yield SimpleNamespace(start=0.0, end=0.5, text=" hello")

                return segments(), SimpleNamespace(language="en")

        model = FakeModel()
        text, language, segments = run.transcribe(
            "faster-whisper",
            {"model": model},
            object(),
            {"beam_size": 3, "temperature": 0.0},
            language="es",
        )
        self.assertEqual(text, " hello")
        self.assertEqual(language, "en")
        self.assertEqual(segments, [{"start": 0.0, "end": 0.5, "text": " hello"}])
        self.assertEqual(model.parameters["task"], "transcribe")
        self.assertEqual(model.parameters["language"], "es")

    def test_faster_whisper_int8_is_cpu_local_only(self):
        faster = ModuleType("faster_whisper")
        faster.__path__ = []
        constructor_arguments = {}

        def fake_model(path, **kwargs):
            constructor_arguments.update({"path": path, **kwargs})
            return object()

        faster.WhisperModel = fake_model
        audio_module = ModuleType("faster_whisper.audio")
        audio_module.decode_audio = lambda *_args, **_kwargs: []
        with patch.dict(
            sys.modules,
            {"faster_whisper": faster, "faster_whisper.audio": audio_module},
        ):
            run.load_backend("faster-whisper", "local-model", 2, "int8")
        self.assertEqual(constructor_arguments["compute_type"], "int8")
        self.assertEqual(constructor_arguments["device"], "cpu")
        self.assertTrue(constructor_arguments["local_files_only"])
        with self.assertRaisesRegex(ValueError, "float32 only"):
            run.load_backend("whisper", "local-model", 1, "int8")


class ManifestTests(unittest.TestCase):
    def test_manifest_rejects_case_insensitive_duplicate_clip_ids(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            root = Path(temp_dir)
            audio = root / "clip.wav"
            audio.write_bytes(b"fixture")
            clip = {
                "id": "clip",
                "audio": "clip.wav",
                "sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
                "language": "en",
                "transcript": "hello",
                "segments": [{"start": 0, "end": 1, "text": "hello"}],
            }
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps({"license": "test", "clips": [clip, {**clip, "id": "Clip"}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Duplicate clip id"):
                run.validate_manifest(manifest)

    def test_manifest_requires_references_and_verified_hash(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            root = Path(temp_dir)
            audio = root / "clip.wav"
            audio.write_bytes(b"licensed audio bytes")
            manifest_path = root / "corpus.json"
            clip = {
                "id": "es-short",
                "audio": "clip.wav",
                "sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
                "language": "es",
                "transcript": "Hola mundo.",
                "segments": [{"start": 0, "end": 1, "text": "Hola mundo."}],
            }
            manifest_path.write_text(
                json.dumps({"license": "CC-BY-4.0", "clips": [clip]}), encoding="utf-8"
            )
            _, clips = run.validate_manifest(manifest_path)
            self.assertEqual(clips[0]["id"], "es-short")
            self.assertEqual(clips[0]["audio_path"], str(audio.resolve()))

            clip["sha256"] = "0" * 64
            manifest_path.write_text(
                json.dumps({"license": "CC-BY-4.0", "clips": [clip]}), encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                run.validate_manifest(manifest_path)

    def test_manifest_requires_reviewed_timing_references(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            root = Path(temp_dir)
            audio = root / "clip.wav"
            audio.write_bytes(b"audio")
            clip = {
                "id": "clip",
                "audio": "clip.wav",
                "sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
                "language": "en",
                "transcript": "hello",
            }
            path = root / "manifest.json"
            path.write_text(json.dumps({"license": "test", "clips": [clip]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "timestamp reference segments"):
                run.validate_manifest(path)


class BenchmarkCliTests(unittest.TestCase):
    def test_cold_queue_origin_is_after_model_loading(self):
        payload = {
            "backend": "whisper",
            "model_path": "model",
            "threads": 1,
            "compute_type": "float32",
            "clip": {},
            "repetition": 0,
            "output_dir": "results",
            "decode_parameters": {},
            "execution_mode": "cold",
            "language_mode": "auto",
        }
        queue = SimpleNamespace(put=lambda value: responses.append(value))
        responses = []
        with patch.object(run.time, "perf_counter", side_effect=[10.0, 20.0, 20.1]), patch.object(
            run, "load_backend", return_value={"model": object()}
        ), patch.object(run, "run_clip", return_value={}) as run_clip:
            run._cold_worker(payload, queue)
        self.assertEqual(run_clip.call_args.args[-1], 20.1)
        self.assertEqual(responses[0]["result"]["model_load_seconds"], 10.0)

    def test_run_refuses_missing_local_model_before_backend_loading(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            root = Path(temp_dir)
            with self.assertRaisesRegex(ValueError, "available locally"):
                run.run_benchmark(
                    root / "manifest.json",
                    "whisper",
                    root / "missing-model.pt",
                    root / "output",
                )

    def test_cli_help_describes_offline_and_manifest_contract(self):
        with patch("sys.argv", ["benchmark", "--help"]):
            with self.assertRaises(SystemExit) as result:
                run.main()
        self.assertEqual(result.exception.code, 0)

    def test_resident_run_keeps_per_clip_quality_and_timing_summaries(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            root = Path(temp_dir)
            audio = root / "audio.wav"
            audio.write_bytes(b"fixture")
            model_path = root / "local-model.pt"
            model_path.write_bytes(b"local fixture")
            clip = {
                "id": "test_clip",
                "audio": "audio.wav",
                "sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
                "language": "en",
                "transcript": "hello world",
                "segments": [{"start": 0.0, "end": 1.0, "text": "hello world"}],
            }
            manifest_path = root / "manifest.json"
            manifest_path.write_text(
                json.dumps({"license": "test-only", "clips": [clip]}), encoding="utf-8"
            )
            backend = {
                "model": object(),
                "module": SimpleNamespace(load_audio=lambda _path, sr: [0] * sr),
            }
            with patch.object(run, "load_backend", return_value=backend), patch.object(
                run, "library_versions", return_value={"openai-whisper": "test"}
            ), patch.object(run, "hardware_metadata", return_value={"platform": "test"}), patch.object(
                run, "system_tool_versions", return_value={"ffmpeg": "test"}
            ), patch.object(run, "peak_memory", return_value={"peak_rss_bytes": 1}), patch.object(
                run, "transcribe", return_value=("hello world", "en", [{"start": 0.0, "end": 1.0, "text": "hello world"}])
            ):
                report = run.run_benchmark(
                    manifest_path,
                    "whisper",
                    model_path,
                    root / "results",
                    repetitions=3,
                    mode="resident",
                    language_mode="both",
                )
            auto = report["modes"]["resident_auto"]
            explicit = report["modes"]["resident_explicit"]
            self.assertEqual(auto["queue_job_count"], 3)
            self.assertGreaterEqual(auto["queue_total_seconds"], auto["model_load_seconds"])
            self.assertIn("imports", auto["model_load_timing_policy"])
            self.assertIn("after model loading", auto["queue_wait_timing_policy"])
            self.assertEqual(explicit["queue_job_count"], 3)
            self.assertGreaterEqual(explicit["queue_total_seconds"], explicit["model_load_seconds"])
            clip_report = auto["clips"][0]
            explicit_clip = explicit["clips"][0]
            self.assertEqual(len(clip_report["repetitions"]), 3)
            self.assertEqual(clip_report["quality"]["language_correct_rate"], 1.0)
            self.assertEqual(clip_report["quality"]["timestamp_valid_rate"], 1.0)
            self.assertEqual(auto["corpus_quality"]["wer"]["median"], 0.0)
            self.assertIsNone(explicit_clip["repetitions"][0]["quality"]["language_correct"])
            self.assertNotEqual(
                clip_report["repetitions"][0]["artifact"],
                explicit_clip["repetitions"][0]["artifact"],
            )
            self.assertGreaterEqual(clip_report["timings"]["inference_seconds"]["min"], 0.0)
            self.assertTrue(
                all(
                    Path(row["artifact"]).is_file()
                    for row in clip_report["repetitions"] + explicit_clip["repetitions"]
                )
            )


class SyntheticCorpusTests(unittest.TestCase):
    def test_synthetic_builder_writes_hashed_disclosed_es_en_samples(self):
        samples = b"\x00\x00" * (2 * 22050)
        with tempfile.TemporaryDirectory(dir=Path.cwd() / "benchmarks") as temp_dir:
            output_dir = Path(temp_dir) / "corpus"
            with patch("benchmarks.synthetic.shutil.which", return_value="fake-espeak"), patch(
                "benchmarks.synthetic.subprocess.run",
                return_value=SimpleNamespace(stdout="eSpeak NG test version"),
            ), patch("benchmarks.synthetic._render", return_value=samples):
                result = build_synthetic_corpus(output_dir)

            self.assertTrue(result["synthetic_only"])
            self.assertEqual(result["clip_count"], 4)
            manifest, clips = run.validate_manifest(Path(result["manifest"]))
            self.assertIn("not natural speech", manifest["source"])
            self.assertEqual({clip["language"] for clip in clips}, {"en", "es"})
            for clip in clips:
                with wave.open(clip["audio_path"], "rb") as audio:
                    self.assertEqual(audio.getnframes() / audio.getframerate(), clip["duration_seconds"])
                self.assertTrue(clip["segments"])
                self.assertLessEqual(clip["segments"][-1]["end"], clip["duration_seconds"])


if __name__ == "__main__":
    unittest.main()
