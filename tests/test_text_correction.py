import io
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from packaging.requirements import Requirement

from transcribe.text_correction import CorrectionResult, install_model, model_installed, read_document, retain_safe_corrections, split_text, validate_correction, write_document
from ui.event_bus import EventType
from ui.web import TranscriptionService, _validate_settings
from tests.test_web import FakeWorker


class DocumentTests(unittest.TestCase):
    def test_correction_dependencies_select_one_compatible_version_per_python(self):
        manifest = Path(__file__).resolve().parents[1] / "packaging" / "requirements-correction.txt"
        requirements = [Requirement(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
        for version, expected in (("3.8", "4.46.3"), ("3.13", "4.46.3"), ("3.14", "4.57.6")):
            with self.subTest(python=version):
                selected = [requirement for requirement in requirements if requirement.marker.evaluate({"python_version": version})]
                self.assertEqual(len(selected), 1)
                self.assertEqual(selected[0].name, "transformers")
                self.assertTrue(selected[0].specifier.contains(expected))

    def test_model_download_is_reused_and_incomplete_weights_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            def download(**kwargs):
                directory = Path(kwargs["local_dir"])
                (directory / "config.json").write_text("{}", encoding="utf-8")
                (directory / "tokenizer.json").write_text("{}", encoding="utf-8")
                (directory / "model.safetensors").write_bytes(b"weights")

            with patch("huggingface_hub.snapshot_download", side_effect=download) as snapshot:
                directory = install_model(temp, "small")
                self.assertTrue(model_installed(temp, "small"))
                install_model(temp, "small")
                self.assertEqual(snapshot.call_count, 1)
                self.assertFalse(snapshot.call_args.kwargs["token"])
            (directory / "model.safetensors").unlink()
            self.assertFalse(model_installed(temp, "small"))

    def test_splitting_prefers_word_boundaries_and_retains_characters(self):
        class CharacterTokenizer:
            def __call__(self, value, **_kwargs):
                return {"offset_mapping": [(index, index + 1) for index in range(len(value))]}

            def encode(self, value, **_kwargs):
                return list(value)

        text = "uno dos tres cuatro cinco"
        chunks = split_text(text, CharacterTokenizer(), max_tokens=10)
        self.assertEqual(chunks, ["uno dos", "tres", "cuatro", "cinco"])
        self.assertEqual(" ".join(chunks), text)

    def test_splitting_rechecks_the_token_count_after_trimming(self):
        class ExpandingTokenizer:
            def __call__(self, value, **_kwargs):
                return {"offset_mapping": [(index, index + 1) for index in range(len(value))]}

            def encode(self, value, **_kwargs):
                return list(value) + [0]

        tokenizer = ExpandingTokenizer()
        chunks = split_text("abcd efgh", tokenizer, max_tokens=4)
        self.assertTrue(all(len(tokenizer.encode(chunk)) <= 4 for chunk in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), "abcdefgh")

    def test_rejects_obvious_hallucinations_but_allows_typo_and_word_join(self):
        validate_correction("La plata forma tiene un error.", "La plataforma tiene un error.")
        validate_correction("Todos devemos traerlo.", "Todos debemos traerlo.")
        with self.assertRaises(RuntimeError):
            validate_correction(
                "La plata forma tiene un error.",
                "La pantalla de configuración tiene un error.",
            )
        with self.assertRaises(RuntimeError):
            validate_correction("Nos vemos mañana.", "Nos vemos mañana a las 14:00.")
        with self.assertRaises(RuntimeError):
            validate_correction("No debe reiniciarse.", "Debe reiniciarse.")

    def test_corrected_documents_have_separate_paragraphs(self):
        from docx import Document
        from odf.opendocument import load
        from odf.text import P

        with tempfile.TemporaryDirectory() as temp:
            for suffix in (".txt", ".docx", ".odt"):
                with self.subTest(suffix=suffix):
                    path = Path(temp) / ("result" + suffix)
                    write_document(path, "Primer párrafo.\n\nSegundo párrafo.")
                    self.assertIn("Primer párrafo.", read_document(path))
                    self.assertIn("Segundo párrafo.", read_document(path))
                    if suffix == ".docx":
                        self.assertEqual(len(Document(path).paragraphs), 2)
                    elif suffix == ".odt":
                        self.assertEqual(len(load(str(path)).getElementsByType(P)), 2)
                    else:
                        self.assertEqual(path.read_text(encoding="utf-8"), "Primer párrafo.\n\nSegundo párrafo.")

    def test_partial_correction_preserves_unclear_phrase_and_keeps_typo_fix_and_paragraph(self):
        original = "Todos devemos traerlo. Es un diocet naming. Hasta mañana."
        proposed = "Todos debemos traerlo.\n\nEs un término médico inventado. Hasta mañana."
        result = retain_safe_corrections(original, proposed)
        self.assertEqual(result.text, "Todos debemos traerlo.\n\nEs un diocet naming. Hasta mañana.")
        self.assertTrue(result.has_rejected_changes)
        validate_correction(original, result.text)

    def test_partial_correction_restores_deleted_negation_and_discards_added_words(self):
        original = "No debes reiniciarlo. Nos vemos mañana."
        result = retain_safe_corrections(
            original, "debes reiniciarlo.\n\nNos vemos mañana a las 14:00."
        )
        self.assertEqual(result.text, "No debes reiniciarlo.\n\nNos vemos mañana.")
        self.assertTrue(result.has_rejected_changes)

    def test_partial_correction_preserves_numbers_and_timestamps(self):
        original = "[0.0s - 2.0s] Costó 12 euros. Todos devemos traerlo."
        result = retain_safe_corrections(
            original, "[0.0s - 3.0s] Costó 14 euros.\n\nTodos debemos traerlo."
        )
        self.assertEqual(result.text, "[0.0s - 2.0s] Costó 12 euros.\n\nTodos debemos traerlo.")
        self.assertTrue(result.has_rejected_changes)

    def test_partial_correction_keeps_case_and_paragraph_next_to_rejected_edits(self):
        result = retain_safe_corrections(
            "En este caso hay un diocet naming. Todo sigue igual.",
            "Este caso hay un término inventado.\n\nTodo sigue igual.",
        )
        self.assertEqual(result.text, "En este caso hay un diocet naming.\n\nTodo sigue igual.")
        self.assertTrue(result.has_rejected_changes)

    def test_partial_correction_keeps_whole_fragment_if_reconstruction_is_not_valid(self):
        original = "[0.0s - 2.0s] Todos devemos traerlo."
        result = retain_safe_corrections(original, "[0.0s-2.0s] Todos debemos traerlo.")
        self.assertEqual(result.text, original)
        self.assertTrue(result.has_rejected_changes)

    def test_valid_correction_has_no_warning(self):
        result = retain_safe_corrections("Todos devemos traerlo. Hasta mañana.", "Todos debemos traerlo.\n\nHasta mañana.")
        self.assertEqual(result.text, "Todos debemos traerlo.\n\nHasta mañana.")
        self.assertFalse(result.has_rejected_changes)

    def test_settings_validate_correction_options(self):
        self.assertTrue(_validate_settings({})["auto_correct"])
        for value in ([], "missing", 3):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _validate_settings({"correction_model": value})
        with self.assertRaises(ValueError):
            _validate_settings({"auto_correct": "yes"})


class CorrectionQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = TranscriptionService(
            self.temp.name,
            worker_factory=FakeWorker,
            media_validator=lambda path: {"valid": True, "error": None},
        )

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def add_job(self, name):
        return self.service.add_stream(name, io.BytesIO(b"audio"), 5)

    def wait_for(self, job_id, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = next(item for item in self.service.state()["jobs"] if item["id"] == job_id)
            if predicate(job):
                return job
            time.sleep(0.01)
        self.fail(f"Estado no alcanzado: {job}")

    def test_automatic_correction_preserves_original_and_creates_second_output(self):
        job_id = self.add_job("automatic.wav")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", return_value=CorrectionResult("Texto corregido.\n\nSegundo párrafo.")
        ):
            self.service.start_queue()
            job = self.wait_for(job_id, lambda item: item["correction_status"] in {"done", "error"})
        self.assertEqual(job["correction_status"], "done")
        self.assertEqual(job["correction_message"], "Completada")
        self.assertEqual(self.service.output_path(job_id).read_text(encoding="utf-8"), "local transcript")
        self.assertEqual(
            self.service.output_path(job_id, corrected=True).read_text(encoding="utf-8"),
            "Texto corregido.\n\nSegundo párrafo.",
        )

    def test_failure_leaves_original_available(self):
        job_id = self.add_job("failure.wav")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", side_effect=RuntimeError("fallo del modelo")
        ):
            self.service.start_queue()
            job = self.wait_for(job_id, lambda item: item["correction_status"] == "error")
        self.assertIn("fallo del modelo", job["correction_error"])
        self.assertEqual(self.service.output_path(job_id).read_text(encoding="utf-8"), "local transcript")
        with self.assertRaises(ValueError):
            self.service.output_path(job_id, corrected=True)

    def test_manual_correction_does_not_start_unstarted_transcription_queue(self):
        self.service.set_settings({"auto_correct": False})
        first = self.add_job("first.wav")
        self.service.start_queue()
        self.wait_for(first, lambda item: item["status"] == "done" and self.service.state()["active_id"] is None)
        second = self.add_job("second.wav")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", return_value=CorrectionResult("Texto corregido.")
        ):
            self.service.correct(first)
            self.wait_for(first, lambda item: item["correction_status"] == "done")
        self.assertEqual(self.service._jobs[second]["status"], "queued")

    def test_subtitles_are_not_corrected(self):
        class SubtitleWorker(FakeWorker):
            def run(self):
                output = self.job.file_path.with_suffix(".srt")
                output.write_text("1\n00:00:00,000 --> 00:00:01,000\nTexto\n", encoding="utf-8")
                self.job.output_path = output
                self.job.finish()
                self.event_bus.emit(EventType.DONE, self.job)

        self.service.worker_factory = SubtitleWorker
        self.service.set_settings({"format": "SRT", "auto_correct": True})
        job_id = self.add_job("subtitle.wav")
        self.service.start_queue()
        job = self.wait_for(job_id, lambda item: item["status"] == "done" and self.service.state()["active_id"] is None)
        self.assertEqual(job["correction_status"], "idle")
        self.assertTrue(self.service.output_path(job_id).read_text(encoding="utf-8").startswith("1\n"))
        with self.assertRaisesRegex(ValueError, "subtítulos"):
            self.service.correct(job_id)

    def test_cancelled_correction_preserves_original(self):
        started = threading.Event()
        release = threading.Event()

        def correction(_text, _directory, _progress, cancelled):
            started.set()
            if not release.wait(5):
                raise TimeoutError("La prueba no liberó la corrección.")
            if cancelled():
                raise InterruptedError("Corrección cancelada.")
            return CorrectionResult("Texto corregido.")

        job_id = self.add_job("cancel.wav")
        with patch("ui.web.model_installed", return_value=True), patch("ui.web.correct_text", side_effect=correction):
            try:
                self.service.start_queue()
                self.assertTrue(started.wait(5))
                self.service.cancel_correction(job_id)
            finally:
                release.set()
            self.wait_for(job_id, lambda item: item["correction_status"] == "cancelled")
        self.assertEqual(self.service.output_path(job_id).read_text(encoding="utf-8"), "local transcript")

    def test_partial_correction_warning_remains_visible_after_download_is_ready(self):
        job_id = self.add_job("partial.wav")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", return_value=CorrectionResult("Texto con pasajes originales.", True)
        ):
            self.service.start_queue()
            job = self.wait_for(job_id, lambda item: item["correction_status"] == "done")
        self.assertIn("aviso", job["correction_message"])
        self.assertIsNone(job["correction_error"])
        self.assertEqual(self.service.output_path(job_id, corrected=True).read_text(encoding="utf-8"), "Texto con pasajes originales.")
        self.assertEqual(self.service.output_path(job_id).read_text(encoding="utf-8"), "local transcript")

    def test_fully_rejected_correction_is_not_reported_as_corrected(self):
        job_id = self.add_job("unchanged.wav")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", return_value=CorrectionResult("local transcript", True)
        ):
            self.service.start_queue()
            job = self.wait_for(job_id, lambda item: item["correction_status"] == "done")
        self.assertTrue(job["correction_message"].startswith("Sin cambios:"))


if __name__ == "__main__":
    unittest.main()
