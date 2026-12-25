import io
import errno
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from packaging.requirements import Requirement

from transcribe.text_correction import MODELS, CorrectionResult, correct_text, correction_error_message, install_model, model_installed, read_document, retain_safe_corrections, split_text, validate_correction, write_document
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
            events = []

            def download(**kwargs):
                directory = Path(kwargs["local_dir"])
                with kwargs["tqdm_class"](total=3, disable=True, mininterval=0) as tracker:
                    for name, content in (("config.json", b"{}"), ("tokenizer.json", b"{}"), ("model.safetensors", b"weights")):
                        (directory / name).write_bytes(content)
                        tracker.update(1)

            with patch("huggingface_hub.snapshot_download", side_effect=download) as snapshot:
                directory = install_model(temp, "small", progress=lambda *event: events.append(event))
                self.assertTrue(model_installed(temp, "small"))
                install_model(temp, "small")
                self.assertEqual(snapshot.call_count, 1)
                self.assertFalse(snapshot.call_args.kwargs["token"])
            self.assertEqual(events[0][0], "preparing")
            self.assertIn(("downloading", 3, 3), [event[:3] for event in events])
            self.assertEqual([event[0] for event in events[-2:]], ["verifying", "done"])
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

    def test_rejects_foreign_script_inside_a_similar_word(self):
        result = retain_safe_corrections(
            "Todos devemos llegar en una hora.",
            "Todos debemos llegar en una horaあ.",
        )
        self.assertEqual(result.text, "Todos debemos llegar en una hora.")
        self.assertTrue(result.has_rejected_changes)
        validate_correction("これは日本語です。", "これは日本語です。")

    def test_does_not_replace_a_word_with_another_script_in_multilingual_text(self):
        result = retain_safe_corrections("Hola 東京.", "Holaあ 東京.")
        self.assertEqual(result.text, "Hola 東京.")
        self.assertTrue(result.has_rejected_changes)

    def test_rejects_rephrasing_but_retains_an_independent_typo_fix(self):
        result = retain_safe_corrections(
            "Todos devemos asistir. La reunión empieza a las 14:30.",
            "Todos debemos asistir. La reunión comienza a las 14:30.",
        )
        self.assertEqual(result.text, "Todos debemos asistir. La reunión empieza a las 14:30.")
        self.assertTrue(result.has_rejected_changes)

    def test_correction_preserves_chunk_and_line_boundaries(self):
        import torch

        class FakeTokenizer:
            eos_token_id = 0

            def __call__(self, value, **_kwargs):
                return {"offset_mapping": [(index, index + 1) for index in range(len(value))]}

            def encode(self, value, **_kwargs):
                return list(value)

            def apply_chat_template(self, messages, **_kwargs):
                self.source = messages[-1]["content"]
                return torch.tensor([[1]])

            def decode(self, generated, **_kwargs):
                return "".join(chr(item) for item in generated.tolist() if item)

        tokenizer = FakeTokenizer()

        class FakeModel:
            def eval(self):
                pass

            def generate(self, inputs, **_kwargs):
                proposal = tokenizer.source
                if self.add_line_breaks:
                    proposal = proposal.replace("palabra", "pala\nbra").replace("al menos", "al\nmenos")
                return torch.tensor([[1] + [ord(char) for char in proposal] + [0]])

        text = ("palabra " * 40).rstrip() + "\n\nal menos y almenos."
        for add_line_breaks in (False, True):
            with self.subTest(add_line_breaks=add_line_breaks):
                model = FakeModel()
                model.add_line_breaks = add_line_breaks
                with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
                    "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
                ):
                    result = correct_text(text, ".", lambda *_args: None, lambda: False)
                self.assertEqual(result.text, text)
                self.assertEqual(result.has_rejected_changes, add_line_breaks)

    def test_truncated_fragment_is_retried_in_smaller_pieces(self):
        import torch

        class FakeTokenizer:
            eos_token_id = 0

            def __call__(self, value, **_kwargs):
                return {"offset_mapping": [(index, index + 1) for index in range(len(value))]}

            def encode(self, value, **_kwargs):
                return list(value)

            def apply_chat_template(self, messages, **_kwargs):
                self.source = messages[-1]["content"]
                return torch.tensor([[1]])

            def decode(self, generated, **_kwargs):
                return "".join(chr(item) for item in generated.tolist() if item)

        tokenizer = FakeTokenizer()

        class FakeModel:
            def __init__(self, always_truncate=False):
                self.sources = []
                self.always_truncate = always_truncate

            def eval(self):
                pass

            def generate(self, inputs, **_kwargs):
                source = tokenizer.source
                self.sources.append(source)
                if self.always_truncate or len(source) > 24:
                    return torch.tensor([[1] + [ord("x")] * 512])
                return torch.tensor([[1] + [ord(char) for char in source.replace("firstt", "first")] + [0]])

        text = "The firstt sentence.  The second sentence.\n\nLast line.\n"
        model = FakeModel()
        events = []
        with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
        ):
            result = correct_text(text, ".", lambda *event: events.append(event), lambda: False)
        self.assertEqual(result.text, "The first sentence.  The second sentence.\n\nLast line.\n")
        self.assertFalse(result.has_rejected_changes)
        self.assertGreater(len(model.sources), 2)
        self.assertTrue(any("fragmentos más pequeños" in event[2] for event in events))
        fractions = [event[0] for event in events]
        self.assertEqual(fractions, sorted(fractions))
        self.assertEqual(fractions[-1], 1.0)

        model = FakeModel(always_truncate=True)
        with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
        ):
            result = correct_text(text, ".", lambda *_args: None, lambda: False)
        self.assertEqual(result.text, text)
        self.assertTrue(result.has_rejected_changes)
        with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
        ):
            result = correct_text("x", ".", lambda *_args: None, lambda: False)
        self.assertEqual(result.text, "x")

    def test_memory_failure_splits_fragment_and_fails_when_unsplittable(self):
        import torch

        class FakeTokenizer:
            eos_token_id = 0

            def __init__(self):
                self.source = ""

            def __call__(self, text, add_special_tokens=False, return_offsets_mapping=False):
                return {"offset_mapping": [(index, index + 1) for index in range(len(text))]}

            def encode(self, text, add_special_tokens=False):
                return [ord(char) for char in text]

            def apply_chat_template(self, messages, **_kwargs):
                self.source = messages[-1]["content"]
                return torch.tensor([[1, 2]])

            def decode(self, tokens, skip_special_tokens=True):
                return "".join(chr(int(token)) for token in tokens if int(token) > 0)

        tokenizer = FakeTokenizer()

        class FakeModel:
            def __init__(self, limit):
                self.limit = limit
                self.calls = 0

            def eval(self):
                pass

            def generate(self, inputs, **_kwargs):
                self.calls += 1
                if len(tokenizer.source) > self.limit:
                    raise MemoryError()
                return torch.tensor([[1, 2] + [ord(c) for c in tokenizer.source] + [0]])

        text = "Una frase larga de prueba."
        model = FakeModel(limit=10)
        with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
        ):
            result = correct_text(text, ".", lambda *_args: None, lambda: False)
        self.assertEqual(result.text, text)
        self.assertGreater(model.calls, 2)

        model = FakeModel(limit=0)
        with patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=model
        ), self.assertRaises(MemoryError):
            correct_text(text, ".", lambda *_args: None, lambda: False)

    def test_cancellation_is_checked_before_retrying_truncated_fragment(self):
        import torch

        class FakeTokenizer:
            eos_token_id = 0

            def __call__(self, value, **_kwargs):
                return {"offset_mapping": [(index, index + 1) for index in range(len(value))]}

            def encode(self, value, **_kwargs):
                return list(value)

            def apply_chat_template(self, messages, **_kwargs):
                return torch.tensor([[1]])

        class FakeModel:
            def eval(self):
                pass

            def generate(self, inputs, **_kwargs):
                return torch.tensor([[1] + [1] * 512])

        cancelled = False

        def progress(_fraction, _eta, message):
            nonlocal cancelled
            if "fragmentos más pequeños" in message:
                cancelled = True

        with patch("transformers.AutoTokenizer.from_pretrained", return_value=FakeTokenizer()), patch(
            "transformers.AutoModelForCausalLM.from_pretrained", return_value=FakeModel()
        ), self.assertRaises(InterruptedError):
            correct_text("This is an example of a longer English sentence.", ".", progress, lambda: cancelled)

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

    def test_document_round_trip_preserves_lines_and_paragraphs(self):
        sources = (
            "Primera línea.\nSegunda línea.\n\nOtro párrafo.",
            "Uno.\n\n\n\nDos.\n",
        )
        with tempfile.TemporaryDirectory() as temp:
            for source in sources:
                for suffix in (".txt", ".docx", ".odt"):
                    with self.subTest(source=source, suffix=suffix):
                        path = Path(temp) / ("result" + suffix)
                        write_document(path, source)
                        self.assertEqual(read_document(path), source)

    def test_txt_preserves_existing_blank_lines(self):
        source = "Uno.\n\n\nDos.\n"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "result.txt"
            write_document(path, source)
            self.assertEqual(read_document(path), source)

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


class ModelDownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = TranscriptionService(self.temp.name)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def write_model(self, data_dir, name):
        directory = Path(data_dir) / "correction_models" / name
        directory.mkdir(parents=True, exist_ok=True)
        for file in ("config.json", "tokenizer.json", "model.safetensors"):
            (directory / file).write_bytes(b"test")
        (directory / "installed.json").write_text(json.dumps({"revision": MODELS[name]["revision"]}), encoding="utf-8")

    def join_download(self):
        self.service._download_thread.join(5)
        self.assertFalse(self.service._download_thread.is_alive())
        return self.service.state()["model_download"]

    def test_live_progress_duplicate_request_and_verified_completion(self):
        started = threading.Event()
        release = threading.Event()

        def download(data_dir, name, progress):
            progress("downloading", 1, 3, "Un archivo completado.")
            started.set()
            if not release.wait(5):
                raise TimeoutError("La prueba no libero la descarga.")
            self.write_model(data_dir, name)
            progress("verifying", 0, None, "Verificando archivos.")

        with patch("ui.web.install_model", side_effect=download) as install:
            self.service.install_correction_model("small")
            try:
                self.assertTrue(started.wait(5))
                snapshot = self.service.state()["model_download"]
                self.assertEqual((snapshot["status"], snapshot["phase"]), ("running", "downloading"))
                self.assertEqual((snapshot["completed_files"], snapshot["total_files"]), (1, 3))
                self.assertGreaterEqual(snapshot["elapsed_seconds"], 0)
                self.service.install_correction_model("small")
                with self.assertRaisesRegex(ValueError, "Ya hay"):
                    self.service.install_correction_model("medium")
                self.assertEqual(install.call_count, 1)
            finally:
                release.set()
                finished = self.join_download()
        self.assertEqual(finished["status"], "done")
        self.assertTrue(self.service.state()["correction_models"]["small"]["installed"])
        self.assertEqual(len(snapshot["logs"]), 2)
        self.assertIn("verificado", finished["message"])
        self.assertGreater(len(finished["logs"]), len(snapshot["logs"]))
        self.assertEqual(finished["elapsed_seconds"], self.service.state()["model_download"]["elapsed_seconds"])
        with patch("ui.web.install_model") as install:
            self.service.install_correction_model("small")
            install.assert_not_called()
        self.assertEqual(self.service.state()["model_download"]["status"], "done")

    def test_error_is_visible_and_retry_clears_previous_failure(self):
        with patch("ui.web.install_model", side_effect=OSError("Sin espacio en disco")):
            self.service.install_correction_model("small")
            failed = self.join_download()
        self.assertEqual(failed["status"], "error")
        self.assertIn("Sin espacio", failed["error"])
        self.assertTrue(any("Sin espacio" in line for line in failed["logs"]))
        self.assertFalse(self.service.state()["correction_models"]["small"]["installed"])

        def retry(data_dir, name, progress):
            self.write_model(data_dir, name)

        with patch("ui.web.install_model", side_effect=retry):
            self.service.install_correction_model("small")
            finished = self.join_download()
        self.assertEqual(finished["status"], "done")
        self.assertIsNone(finished["error"])
        self.assertFalse(any("Sin espacio" in line for line in finished["logs"]))

    def test_incomplete_download_never_reports_success(self):
        with patch("huggingface_hub.snapshot_download"):
            self.service.install_correction_model("small")
            failed = self.join_download()
        self.assertEqual(failed["status"], "error")
        self.assertIn("incompleta", failed["error"])
        directory = Path(self.temp.name) / "correction_models" / "small"
        self.assertFalse((directory / "installed.json").exists())


class CorrectionMemoryTests(unittest.TestCase):
    def test_native_memory_failures_have_platform_specific_advice(self):
        for platform, label, advice in (
            ("win32", "Windows", "archivo de paginación"),
            ("linux", "Linux", "swap"),
            ("darwin", "macOS", "Monitor de Actividad"),
        ):
            for error in (MemoryError(), OSError(errno.ENOMEM, "Cannot allocate memory")):
                with self.subTest(platform=platform, error=type(error).__name__):
                    message = correction_error_message(error, "large", platform)
                    self.assertIn(label, message)
                    self.assertIn(advice, message)
                    self.assertIn("Mediano", message)
                    self.assertIn("original sigue disponible", message)

    def test_wrapped_runtime_allocation_errors_are_recognized(self):
        native_windows = OSError("No se pudo reservar memoria.")
        native_windows.winerror = 1455
        for platform, error in (
            ("win32", native_windows),
            ("win32", RuntimeError("No hay memoria (os error 1455)")),
            ("win32", RuntimeError("[WinError 8] Not enough memory resources")),
            ("win32", RuntimeError("No hay memoria (os error 14)")),
            ("linux", RuntimeError("mmap failed (os error 12)")),
            ("linux", RuntimeError("DefaultCPUAllocator: can't allocate memory: you tried to allocate 100 bytes")),
            ("linux", RuntimeError("DefaultCPUAllocator: not enough memory: you tried to allocate 100 bytes")),
            ("darwin", RuntimeError("std::bad_alloc")),
            ("darwin", RuntimeError("MPS backend out of memory")),
        ):
            with self.subTest(platform=platform, error=str(error)):
                self.assertIn("memoria disponible", correction_error_message(error, "large", platform))

    def test_other_errors_keep_their_original_diagnostic(self):
        for platform, error in (
            ("linux", OSError(errno.ENOSPC, "No space left on device")),
            ("linux", OSError(errno.ENOENT, "out of memory.txt")),
            ("linux", OSError(errno.ENOSPC, "Cache path: (os error 12)")),
            ("win32", FileNotFoundError(errno.ENOENT, "Missing file: WinError 8.txt")),
            ("darwin", PermissionError(errno.EACCES, "Permission denied")),
            ("linux", RuntimeError("Exec format error (os error 8)")),
            ("win32", RuntimeError("Invalid access (os error 12)")),
            ("win32", RuntimeError("No se pudo cargar modelo1455")),
        ):
            with self.subTest(platform=platform, error=str(error)):
                self.assertEqual(correction_error_message(error, "large", platform), str(error))

    def test_memory_cause_is_recognized_but_suppressed_context_is_not(self):
        wrapped = RuntimeError("No se pudieron cargar los pesos.")
        wrapped.__cause__ = OSError(errno.ENOMEM, "Cannot allocate memory")
        self.assertIn("swap", correction_error_message(wrapped, "large", "linux"))
        unrelated = ValueError("Configuración incorrecta")
        unrelated.__context__ = MemoryError()
        unrelated.__suppress_context__ = True
        self.assertEqual(correction_error_message(unrelated, "large", "linux"), str(unrelated))

    def test_recommendation_does_not_suggest_a_larger_model(self):
        message = correction_error_message(MemoryError(), "medium", "linux")
        self.assertIn("Selecciona Pequeño", message)
        self.assertNotIn("Mediano", message)
        message = correction_error_message(MemoryError(), "small", "darwin")
        self.assertNotIn("Selecciona", message)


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
        self.assertTrue(any("Leyendo" in line for line in job["correction_logs"]))
        self.assertTrue(any("Guardando" in line for line in job["correction_logs"]))
        self.assertFalse(job["correction_has_rejected_changes"])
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
        self.assertTrue(any("fallo del modelo" in line for line in job["correction_logs"]))
        self.assertEqual(self.service.output_path(job_id).read_text(encoding="utf-8"), "local transcript")
        with self.assertRaises(ValueError):
            self.service.output_path(job_id, corrected=True)

    def test_memory_failure_has_actionable_diagnostic(self):
        self.service.set_settings({"correction_model": "large"})
        for error in (
            OSError(errno.ENOMEM, "Cannot allocate memory"),
            MemoryError(),
        ):
            with self.subTest(error=type(error).__name__):
                job_id = self.add_job(f"memory-{type(error).__name__}.wav")
                with patch("ui.web.model_installed", return_value=True), patch(
                    "ui.web.correct_text", side_effect=error
                ):
                    self.service.start_queue()
                    job = self.wait_for(
                        job_id,
                        lambda item: item["correction_status"] == "error" and self.service.state()["active_id"] is None,
                    )
                self.assertIn("memoria disponible", job["correction_error"])
                self.assertIn("float32", job["correction_error"])
                self.assertIn("Mediano", job["correction_error"])
                self.assertTrue(any("memoria disponible" in line for line in job["correction_logs"]))
                self.assertTrue(any("Detalle técnico" in line for line in job["correction_logs"]))
                self.assertEqual(self.service.settings["correction_model"], "large")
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
        self.assertTrue(job["correction_has_rejected_changes"])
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
