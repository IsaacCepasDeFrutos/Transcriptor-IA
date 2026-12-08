import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import wave
import weakref
from unittest.mock import Mock, patch

from transcribe.job import TranscriptionJob
from transcribe.model_manager import QueueModelManager
from transcribe.settings import PRESETS
from transcribe.whisper_local import transcribe_file, transcribe_with_model
from transcribe.worker import TranscriptionWorker
from ui.event_bus import EventBus, EventType
from ui.web import TranscriptionService, _validate_settings


class QualityGuardTests(unittest.TestCase):
    def test_inference_failure_never_changes_model(self):
        model = Mock()
        model.transcribe.side_effect = RuntimeError("decode format failure")
        with patch("transcribe.whisper_local.whisper.load_model", return_value=model) as load:
            with self.assertRaisesRegex(RuntimeError, "decode format"):
                transcribe_with_model(model, "audio.wav")
            load.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "decode format"):
                transcribe_file("medium", "cpu", "audio.wav")
            load.assert_called_once_with("medium", device="cpu")

    def test_subtitles_require_valid_real_times(self):
        worker = TranscriptionWorker(TranscriptionJob("audio.wav", "tiny", "cpu"), EventBus())
        for render in (worker._to_srt, worker._to_vtt):
            for segments in (None, [], [{"start": -1, "end": 1}],
                             [{"start": 2, "end": 1}], [{"start": 0, "end": float("nan")}],
                             [{"start": "0", "end": 1}], [{"start": 0, "end": 0}]):
                with self.subTest(segments=segments), self.assertRaisesRegex(ValueError, "timestamps"):
                    render("hola", segments)
        segments = [{"start": 61.25, "end": 62.5, "text": "hola"}]
        self.assertIn("00:01:01,250 --> 00:01:02,500", worker._to_srt("hola", segments))
        self.assertIn("00:01:01.250 --> 00:01:02.500", worker._to_vtt("hola", segments))

    def test_legacy_fast_mode_is_removed_with_visible_warning(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "user_config.json"
            config.write_text(json.dumps({"fast_mode": True, "model": "medium", "language": "es"}))
            service = TranscriptionService(directory)
            self.addCleanup(service.close)
            self.assertNotIn("fast_mode", service.settings)
            self.assertNotIn("fast_mode", json.loads(config.read_text()))
            self.assertEqual(service.settings["model"], "medium")
            self.assertEqual(service.settings["language"], "es")
            self.assertIn("Modo rápido", service.state()["warnings"][0])
        self.assertNotIn("fast_mode", _validate_settings({"fast_mode": False}))

    def test_non_object_saved_configuration_uses_defaults(self):
        for saved in ([], "invalid", None):
            with self.subTest(saved=saved), tempfile.TemporaryDirectory() as directory:
                (Path(directory) / "user_config.json").write_text(json.dumps(saved))
                service = TranscriptionService(directory)
                self.assertEqual(service.settings["preset"], "balanced")
                service.close()


class QueueModelTests(unittest.TestCase):
    def test_cancel_or_close_while_worker_is_being_created(self):
        for action in ("cancel", "close"):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as directory:
                creating = threading.Event()
                proceed = threading.Event()

                def factory(job, bus):
                    creating.set()
                    proceed.wait(5)
                    return TranscriptionWorker(job, bus)

                service = TranscriptionService(
                    directory, worker_factory=factory,
                    media_validator=lambda _path: dict(valid=True),
                )
                job_id = service.add_stream("audio.wav", io.BytesIO(b"audio"), 5)
                try:
                    service.start_queue()
                    dispatcher = service._dispatcher
                    self.assertTrue(creating.wait(5))
                    if action == "cancel":
                        service.cancel(job_id)
                        closer = None
                    else:
                        closer = threading.Thread(target=service.close)
                        closer.start()
                        # Observe the close request while creation is still blocked.
                        deadline = threading.Event()
                        for _ in range(100):
                            with service._lock:
                                stopping = service._stopping
                            if stopping:
                                break
                            deadline.wait(0.01)
                        self.assertTrue(stopping)
                    proceed.set()
                    dispatcher.join(5)
                    self.assertFalse(dispatcher.is_alive())
                    if closer:
                        closer.join(5)
                        self.assertFalse(closer.is_alive())
                    self.assertEqual(service.state()["jobs"][0]["status"], "cancelled")
                    self.assertIsNone(service._models._model)
                finally:
                    proceed.set()
                    service.close()

    def test_key_changes_reload_and_failed_load_is_not_retained(self):
        manager = QueueModelManager()
        loader = Mock(side_effect=lambda *_args, **_kwargs: object())
        first = manager.get_model("tiny", "cpu", loader)
        self.assertIs(manager.get_model("tiny", "cpu", loader), first)
        self.assertEqual(loader.call_count, 1)
        for kwargs in ({"model_name": "small"}, {"device": "other"},
                       {"precision": "int8"}, {"backend": "other"}):
            options = dict(model_name="tiny", device="cpu", loader=loader)
            options.update(kwargs)
            self.assertIsNot(manager.get_model(**options), first)
        manager.release()
        loader.side_effect = RuntimeError("load failed")
        with self.assertRaisesRegex(RuntimeError, "load failed"):
            manager.get_model("tiny", "cpu", loader)
        self.assertIsNone(manager._model)
        loader.side_effect = None
        manager.get_model("tiny", "cpu", loader)
        manager.release()
        self.assertIsNone(manager._model)

    def test_concurrent_requests_load_only_once(self):
        manager = QueueModelManager()
        self.addCleanup(manager.release)
        loader = Mock(return_value=object())
        barrier = threading.Barrier(3)
        results = []

        def acquire():
            barrier.wait()
            results.append(manager.get_model("tiny", "cpu", loader))

        threads = [threading.Thread(target=acquire) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join(2)
            self.assertFalse(thread.is_alive())
        loader.assert_called_once()
        self.assertIs(results[0], results[1])

    def test_release_drops_last_owned_reference(self):
        class Model:
            pass

        manager = QueueModelManager()
        model = manager.get_model("tiny", "cpu", lambda *_args, **_kwargs: Model())
        reference = weakref.ref(model)
        del model
        self.assertIsNotNone(reference())
        manager.release()
        self.assertIsNone(reference())

    def test_paused_worker_cancels_and_releases_without_inference(self):
        manager = QueueModelManager()
        loaded = threading.Event()
        model = Mock()
        bus = EventBus()
        job = TranscriptionJob("audio.wav", "tiny", "cpu")
        worker = TranscriptionWorker(job, bus, model_manager=manager)
        worker.pause()

        def load(*_args, **_kwargs):
            loaded.set()
            return model

        validation = dict(valid=True, duration=1, channels=1, frame_rate=16000)
        with (
            patch("transcribe.worker.validation_is_current", return_value=True),
            patch("transcribe.worker.whisper.load_model", side_effect=load),
        ):
            job.validation = validation
            worker.start()
            self.assertTrue(loaded.wait(5))
            worker.cancel()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        model.transcribe.assert_not_called()
        self.assertIsNone(manager._model)

    def test_load_failure_is_reported_and_manager_is_empty(self):
        manager = QueueModelManager()
        job = TranscriptionJob("audio.wav", "tiny", "cpu")
        job.validation = dict(valid=True, duration=1, channels=1, frame_rate=16000)
        bus = EventBus()
        with (
            patch("transcribe.worker.validation_is_current", return_value=True),
            patch("transcribe.worker.whisper.load_model", side_effect=RuntimeError("load failed")),
        ):
            TranscriptionWorker(job, bus, model_manager=manager).run()
        errors = []
        while (event := bus.poll()) is not None:
            if event.type == EventType.ERROR:
                errors.append(str(event.payload))
        self.assertTrue(any("load failed" in error for error in errors))
        self.assertIsNone(manager._model)

    def run_queue(self, change_model=False, fail_first=False, output_format="TXT"):
        with tempfile.TemporaryDirectory() as directory:
            service = TranscriptionService(directory, default_model="tiny")
            service.set_settings(dict(service.settings, language="es", format=output_format))
            self.addCleanup(service.close)
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as audio:
                audio.setnchannels(1)
                audio.setsampwidth(2)
                audio.setframerate(16000)
                audio.writeframes(b"\0\0" * 1600)
            data = buffer.getvalue()
            ids = [service.add_stream(f"clip{index}.wav", io.BytesIO(data), len(data)) for index in range(2)]
            calls = []

            def infer(_audio, **options):
                calls.append(options)
                if len(calls) == 1:
                    if change_model:
                        service.set_settings(dict(service.settings, model="base"))
                    if fail_first:
                        raise RuntimeError("inference failed")
                return {"text": "hola", "language": "es",
                        "segments": [{"start": 0.0, "end": 0.1, "text": "hola"}]}

            model = Mock()
            model.transcribe.side_effect = infer
            with patch("transcribe.worker.whisper.load_model", return_value=model) as load:
                service.start_queue()
                dispatcher = service._dispatcher
                dispatcher.join(10)
                self.assertFalse(dispatcher.is_alive())
                self.assertEqual(load.call_count, 2 if change_model or fail_first else 1)
            state = service.state()
            self.assertEqual([job["status"] for job in state["jobs"]],
                             ["error" if fail_first else "done", "done"])
            self.assertIsNone(service._models._model)
            output = service.output_path(ids[1]).read_text()
            expected = "hola" if output_format == "TXT" else "1\n00:00:00,000 --> 00:00:00,100\nhola\n"
            self.assertEqual(output, expected)
            if not fail_first:
                self.assertEqual(service.output_path(ids[0]).read_text(), output)
            for options in calls:
                self.assertEqual(options, {"language": "es", "temperature": 0.0, "beam_size": 5})
            return service

    def test_two_compatible_jobs_load_once_and_release_at_queue_end(self):
        self.run_queue()

    def test_reuse_preserves_subtitle_text_language_and_timestamps(self):
        self.run_queue(output_format="SRT")

    def test_configuration_is_read_for_each_job_and_changes_reload(self):
        self.run_queue(change_model=True)

    def test_inference_failure_invalidates_model_and_queue_continues(self):
        self.run_queue(fail_first=True)


class PresetTests(unittest.TestCase):
    def test_presets_change_only_recognition_parameters(self):
        preserved = dict(language="en", format="VTT", style="TIMESTAMPED", segment_videos=True)
        for name, options in PRESETS.items():
            with self.subTest(preset=name):
                settings = _validate_settings(dict(preserved, preset=name))
                for key, value in dict(preserved, **options).items():
                    self.assertEqual(settings[key], value)
                self.assertEqual(settings["preset"], name)

    def test_legacy_configuration_is_matched_exactly_or_custom(self):
        for name, options in PRESETS.items():
            self.assertEqual(_validate_settings(options)["preset"], name)
        custom = dict(model="large", beam_size=2, temperature=0.3)
        migrated = _validate_settings(custom)
        self.assertEqual(migrated["preset"], "custom")
        for key, value in custom.items():
            self.assertEqual(migrated[key], value)
        self.assertEqual(_validate_settings(dict(PRESETS["balanced"], temperature=0.2))["preset"], "custom")
        with self.assertRaisesRegex(ValueError, "Preset"):
            _validate_settings({"preset": "unknown"})
        edited = _validate_settings(dict(PRESETS["balanced"], preset="balanced", model="base"))
        self.assertEqual(edited["preset"], "custom")
        self.assertEqual(edited["model"], "base")

    def test_selection_persists_without_losing_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            service = TranscriptionService(directory)
            service.set_settings(dict(preset="fast", language="es", format="SRT", segment_videos=True))
            service.close()
            restored = TranscriptionService(directory)
            self.addCleanup(restored.close)
            self.assertEqual(restored.settings, service.settings)


if __name__ == "__main__":
    unittest.main()
