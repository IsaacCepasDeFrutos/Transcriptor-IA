import http.client
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from unittest.mock import patch
import sys

from transcribe.text_correction import CorrectionResult
from ui.event_bus import EventType
from ui.web import (
    CHUNK_SIZE,
    ClientLeaseRegistry,
    TranscriptionService,
    _safe_filename,
    _safe_relative_filename,
    create_local_server,
    default_web_root,
    start_local_server,
    whisper_model_path,
)


class GeneratedStream:
    def __init__(self, length):
        self.remaining = length
        self.max_read = 0

    def read(self, size):
        self.max_read = max(self.max_read, size)
        chunk = b"x" * min(size, self.remaining)
        self.remaining -= len(chunk)
        return chunk


class FakeWorker(threading.Thread):
    def __init__(self, job, event_bus):
        super().__init__()
        self.job = job
        self.event_bus = event_bus
        self.paused = False

    def run(self):
        output = self.job.file_path.with_suffix(".txt")
        output.write_text("local transcript", encoding="utf-8")
        self.job.output_path = output
        self.job.finish()
        self.event_bus.emit(EventType.PROGRESS, 1.0)
        self.event_bus.emit(EventType.DONE, self.job)

    def cancel(self):
        pass

    def pause_with_checkpoint(self, **kwargs):
        self.paused = True

    def resume(self):
        self.paused = False


class ControlledWorker(FakeWorker):
    def __init__(self, job, event_bus):
        super().__init__(job, event_bus)
        self.cancelled = threading.Event()
        self.started = threading.Event()

    def run(self):
        self.started.set()
        self.cancelled.wait(timeout=5)
        self.event_bus.emit(EventType.ERROR, "Tarea cancelada por el usuario")

    def cancel(self):
        self.cancelled.set()


class ClientLeaseTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.registry = ClientLeaseRegistry(
            lease_seconds=10,
            shutdown_grace_seconds=5,
            startup_grace_seconds=20,
            clock=lambda: self.now,
        )

    def test_startup_grace_prevents_shutdown_before_first_page_load(self):
        self.assertFalse(self.registry.should_shutdown())
        self.now = 19
        self.assertFalse(self.registry.should_shutdown())
        self.now = 20
        self.assertTrue(self.registry.should_shutdown())

    def test_multiple_tabs_and_reload_keep_the_service_alive(self):
        self.registry.heartbeat("a" * 32)
        self.registry.heartbeat("b" * 32)
        self.now = 9
        self.registry.heartbeat("a" * 32)
        self.now = 11
        self.assertFalse(self.registry.should_shutdown())
        self.now = 18
        self.assertFalse(self.registry.should_shutdown())
        self.now = 27
        self.assertFalse(self.registry.should_shutdown())
        self.now = 32
        self.assertTrue(self.registry.should_shutdown())

    def test_heartbeat_during_expiry_grace_cancels_shutdown(self):
        self.registry.heartbeat("a" * 32)
        self.now = 10
        self.assertFalse(self.registry.should_shutdown())
        self.now = 14
        self.registry.heartbeat("a" * 32)
        self.now = 23
        self.assertFalse(self.registry.should_shutdown())
        self.now = 24
        self.assertFalse(self.registry.should_shutdown())
        self.now = 28
        self.assertFalse(self.registry.should_shutdown())
        self.now = 29
        self.assertTrue(self.registry.should_shutdown())

    def test_rejects_malformed_client_identifiers(self):
        for client_id in ("", "short", "x" * 129, "invalid id"):
            with self.subTest(client_id=client_id), self.assertRaises(ValueError):
                self.registry.heartbeat(client_id)


class PackagedPathTests(unittest.TestCase):
    def test_frozen_web_root_finds_macos_resources_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
                bundle = Path(temp_dir) / "TranscriptorIA.app" / "Contents"
                frameworks = bundle / "Frameworks"
                executable = bundle / "MacOS" / "TranscriptorIA"
                web_root = bundle / "Resources" / "web"
                frameworks.mkdir(parents=True)
                executable.parent.mkdir()
                web_root.mkdir(parents=True)
                (web_root / "index.html").write_text("packaged", encoding="utf-8")

                with (
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(sys, "_MEIPASS", str(frameworks), create=True),
                    patch.object(sys, "executable", str(executable)),
                ):
                    self.assertEqual(default_web_root(), web_root)

    def test_frozen_web_root_prefers_pyinstaller_internal_data(self):
        with tempfile.TemporaryDirectory() as temp_dir:
                internal = Path(temp_dir) / "_internal"
                web_root = internal / "web"
                web_root.mkdir(parents=True)
                (web_root / "index.html").write_text("packaged", encoding="utf-8")

                with (
                    patch.object(sys, "frozen", True, create=True),
                    patch.object(sys, "_MEIPASS", str(internal), create=True),
                ):
                    self.assertEqual(default_web_root(), web_root)


class LocalWebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = TranscriptionService(
            self.temp.name,
            worker_factory=FakeWorker,
            media_validator=lambda _path: {"valid": True, "error": None},
        )
        self.web_root = Path(self.temp.name) / "web"
        self.web_root.mkdir()
        (self.web_root / "index.html").write_text(
            '<meta name="transcriptor-token" content="__TRANSCRIPTOR_TOKEN__"><script src="/main.js"></script>',
            encoding="utf-8",
        )
        (self.web_root / "main.js").write_text("app bundle", encoding="utf-8")
        self.server, self.url, self.thread = start_local_server(
            self.service, open_browser=False, web_root=self.web_root,
        )
        self.origin = self.url.rstrip("/")
        self.token = self.server.transcriptor_token

    def tearDown(self):
        if self.thread.is_alive():
            self.server.shutdown()
        self.server.server_close()
        self.service.close()
        self.temp.cleanup()

    def request(self, path, method="GET", body=None, headers=None):
        request = Request(self.origin + path, data=body, method=method, headers=headers or {})
        return urlopen(request, timeout=2)

    def auth(self, extra=None):
        headers = {"Origin": self.origin, "X-Transcriptor-Token": self.token}
        headers.update(extra or {})
        return headers

    def test_uninstall_models_is_authenticated_and_preserves_other_files(self):
        cache = Path(self.temp.name) / "cache"
        with patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache)}):
            whisper = whisper_model_path("large")
            self.assertEqual(whisper.name, "large-v3.pt")
            whisper.parent.mkdir(parents=True)
            whisper.write_bytes(b"weights")
            other = whisper.with_name("small.pt")
            other.write_bytes(b"other weights")
            correction = Path(self.temp.name) / "correction_models" / "large"
            correction.mkdir(parents=True)
            (correction / "model.safetensors").write_bytes(b"partial weights")
            output = self.service.output_dir / "original.txt"
            output.write_text("original", encoding="utf-8")
            state = self.service.state()
            self.assertTrue(state["whisper_models"]["large"]["installed"])
            self.assertTrue(state["correction_models"]["large"]["removable"])
            settings = dict(self.service.settings)
            for kind in ("whisper", "correction"):
                body = json.dumps({"kind": kind, "model": "large"}).encode()
                with self.assertRaises(HTTPError) as error:
                    self.request("/api/models/uninstall", "POST", body)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
                with self.request("/api/models/uninstall", "POST", body, self.auth()) as response:
                    self.assertTrue(json.load(response)["removed"])
            self.assertFalse(whisper.exists())
            self.assertFalse(correction.exists())
            self.assertTrue(other.is_file())
            self.assertEqual(output.read_text(encoding="utf-8"), "original")
            self.assertEqual(self.service.settings, settings)
            self.assertFalse(self.service.state()["whisper_models"]["large"]["installed"])
            self.assertFalse(self.service.state()["correction_models"]["large"]["removable"])

    def test_uninstall_rejects_busy_invalid_missing_and_redirected_models(self):
        target = Path(self.temp.name) / "correction_models" / "small"
        target.mkdir(parents=True)
        (target / "weights").write_bytes(b"weights")
        for kind, name in (("bad", "small"), ("correction", "../small"), ("whisper", [])):
            with self.subTest(kind=kind, name=name), self.assertRaises(ValueError):
                self.service.uninstall_model(kind, name)
        with self.assertRaisesRegex(ValueError, "ya no"):
            self.service.uninstall_model("correction", "medium")
        self.service._model_download.update(status="running", model="small")
        with self.assertRaisesRegex(ValueError, "descarga"):
            self.service.uninstall_model("correction", "small")
        self.service._model_download.update(status="done")
        self.service._active_id = "active"
        with self.assertRaisesRegex(ValueError, "trabajos"):
            self.service.uninstall_model("correction", "small")
        self.service._active_id = None
        job_id = self.service.add_stream("queued.wav", io.BytesIO(b"audio"), 5)
        with self.assertRaisesRegex(ValueError, "trabajos"):
            self.service.uninstall_model("correction", "small")
        self.service.cancel(job_id)
        self.service._jobs[job_id]["correction_status"] = "queued"
        with self.assertRaisesRegex(ValueError, "trabajos"):
            self.service.uninstall_model("correction", "small")
        self.service._jobs[job_id]["correction_status"] = "cancelled"
        with patch.object(Path, "resolve", return_value=Path(self.temp.name) / "outside" / "small"):
            with self.assertRaisesRegex(ValueError, "redirigida"):
                self.service.uninstall_model("correction", "small")
        with patch("ui.web.shutil.rmtree", side_effect=PermissionError("Modelo bloqueado")):
            with self.assertRaisesRegex(PermissionError, "bloqueado"):
                self.service.uninstall_model("correction", "small")
        self.assertTrue((target / "weights").exists())
        self.service.uninstall_model("correction", "small")
        self.assertEqual(self.service.state()["model_download"]["status"], "idle")

    def test_corrected_output_has_separate_authenticated_action_and_download(self):
        self.service.set_settings({"auto_correct": False})
        response = self.request(
            "/api/files", "POST", b"audio",
            self.auth({"X-Filename": "correction.wav", "Content-Length": "5"}),
        )
        job_id = json.load(response)["id"]
        self.request("/api/start", "POST", b"", self.auth({"Content-Length": "0"})).close()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = self.service.state()
            job = state["jobs"][0]
            if job["status"] == "done" and state["active_id"] is None:
                break
            time.sleep(0.01)
        self.assertEqual(job["status"], "done")
        with patch("ui.web.model_installed", return_value=True), patch(
            "ui.web.correct_text", return_value=CorrectionResult("Texto corregido.")
        ):
            self.request(f"/api/jobs/{job_id}/correct", "POST", b"", self.auth()).close()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                job = self.service.state()["jobs"][0]
                if job["correction_status"] in {"done", "error"}:
                    break
                time.sleep(0.01)
        self.assertEqual(job["correction_status"], "done")
        with self.request(f"/api/jobs/{job_id}/output") as response:
            self.assertEqual(response.read(), b"local transcript")
        with self.request(f"/api/jobs/{job_id}/corrected-output") as response:
            self.assertEqual(response.read(), "Texto corregido.".encode("utf-8"))
        with self.assertRaises(HTTPError) as error:
            self.request(f"/api/jobs/{job_id}/correct", "POST", b"")
        self.assertEqual(error.exception.code, 403)
        error.exception.close()

    def test_launcher_waits_for_loopback_server_before_opening_browser(self):
        self.assertEqual(self.url.split(":")[1].strip("/"), "127.0.0.1")
        with patch("webbrowser.open", return_value=True) as open_browser:
            server, url, thread = start_local_server(
                self.service, open_browser=True, web_root=self.web_root,
            )
            try:
                open_browser.assert_called_once_with(url, new=0)
                with urlopen(url + "health", timeout=2) as response:
                    self.assertEqual(response.status, 200)
            finally:
                server.shutdown()
                server.server_close()

    def test_queue_and_model_progress_do_not_open_another_browser_tab(self):
        class ModelLoadingWorker(FakeWorker):
            def run(self):
                self.event_bus.emit(EventType.LOG, "Cargando modelo Whisper")
                super().run()

        self.service.worker_factory = ModelLoadingWorker
        with patch("webbrowser.open", return_value=True) as open_browser:
            server, url, thread = start_local_server(
                self.service, open_browser=True, web_root=self.web_root,
            )
            try:
                open_browser.assert_called_once_with(url, new=0)
                origin = url.rstrip("/")
                token_headers = {
                    "Origin": origin,
                    "X-Transcriptor-Token": server.transcriptor_token,
                }
                upload = Request(
                    origin + "/api/files",
                    data=b"audio",
                    method="POST",
                    headers={**token_headers, "X-Filename": "model.wav", "Content-Length": "5"},
                )
                job_id = json.load(urlopen(upload, timeout=2))["id"]
                start = Request(
                    origin + "/api/start",
                    data=b"",
                    method="POST",
                    headers={**token_headers, "Content-Length": "0"},
                )
                with urlopen(start, timeout=2) as response:
                    self.assertEqual(response.status, 202)
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    job = next(item for item in self.service.state()["jobs"] if item["id"] == job_id)
                    if job["status"] in {"done", "error"}:
                        break
                    time.sleep(0.01)
                self.assertEqual(job["status"], "done")
                self.assertIn("Cargando modelo Whisper", job["logs"])
                open_browser.assert_called_once_with(url, new=0)
            finally:
                server.shutdown()
                server.server_close()

    def test_server_refuses_non_loopback_bind_addresses(self):
        with self.assertRaises(ValueError):
            create_local_server(self.service, host="0.0.0.0")

    def test_page_and_health_are_served_with_private_token(self):
        with urlopen(self.origin + "/", timeout=2) as response:
            page = response.read().decode("utf-8")
        self.assertIn(self.token, page)
        self.assertIn("/main.js", page)
        with urlopen(self.origin + "/main.js", timeout=2) as response:
            self.assertEqual(response.read(), b"app bundle")
            self.assertIn(response.headers.get_content_type(), {"text/javascript", "application/javascript"})
        with urlopen(self.origin + "/health", timeout=2) as response:
            self.assertEqual(json.load(response), {"ready": True})

    def test_authenticated_browser_heartbeat_registers_tab(self):
        response = self.request(
            "/api/lifecycle/heartbeat",
            "POST",
            body := json.dumps({"client_id": "a" * 32}).encode(),
            self.auth({"Content-Length": str(len(body))}),
        )
        self.assertEqual(json.load(response), {"alive": True})
        self.assertFalse(self.server.client_leases.should_shutdown())

        invalid_body = b'{"client_id":"bad"}'
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/lifecycle/heartbeat",
                "POST",
                invalid_body,
                self.auth({"Content-Length": str(len(invalid_body))}),
            )
        self.assertEqual(error.exception.code, 400)
        error.exception.close()

    def test_server_closes_after_last_client_lease_expires_with_grace(self):
        registry = ClientLeaseRegistry(
            lease_seconds=0.3,
            shutdown_grace_seconds=0.1,
            startup_grace_seconds=1,
        )
        server, url, thread = start_local_server(
            self.service,
            open_browser=False,
            web_root=self.web_root,
            lease_registry=registry,
            monitor_interval=0.01,
        )
        client_origin = url.rstrip("/")
        client_id = "c" * 32
        body = json.dumps({"client_id": client_id}).encode()
        request = Request(
            client_origin + "/api/lifecycle/heartbeat",
            data=body,
            method="POST",
            headers={
                "Origin": client_origin,
                "X-Transcriptor-Token": server.transcriptor_token,
                "Content-Length": str(len(body)),
            },
        )
        try:
            with urlopen(request, timeout=2) as response:
                self.assertEqual(json.load(response), {"alive": True})
            time.sleep(0.05)
            self.assertTrue(thread.is_alive())
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive(), "server did not stop after all client leases expired")
        finally:
            if thread.is_alive():
                server.shutdown()
            server.server_close()

    def test_static_server_rejects_paths_outside_frontend_root(self):
        secret = Path(self.temp.name) / "secret.txt"
        secret.write_text("not public", encoding="utf-8")
        with self.assertRaises(HTTPError) as error:
            self.request("/..%2fsecret.txt")
        self.assertEqual(error.exception.code, 404)
        error.exception.close()

    def test_upload_stream_queues_file_and_rejects_unsafe_names(self):
        self.assertEqual(_safe_filename("..\\private.wav"), "private.wav")
        self.assertEqual(
            _safe_relative_filename("grabaciones/reunión/voz.wav").as_posix(),
            "grabaciones/reunión/voz.wav",
        )
        with self.assertRaises(ValueError):
            _safe_filename("../private.txt")
        response = self.request(
            "/api/files", "POST", b"audio bytes",
            self.auth({"X-Filename": quote("grabación.wav", safe=""), "Content-Length": "11"}),
        )
        job_id = json.load(response)["id"]
        record = self.service._jobs[job_id]
        self.assertEqual(record["path"].read_bytes(), b"audio bytes")
        self.assertEqual(self.service.state()["jobs"][0]["status"], "queued")

    def test_server_remains_responsive_while_media_is_validated(self):
        started = threading.Event()
        release = threading.Event()

        def validate(_path):
            started.set()
            if not release.wait(5):
                raise TimeoutError("La prueba no liberó la validación.")
            return {"valid": True, "error": None}

        def upload():
            with self.request(
                "/api/files", "POST", b"audio",
                self.auth({"X-Filename": "sample.wav", "Content-Length": "5"}),
            ) as response:
                return json.load(response)["id"]

        self.service.media_validator = validate
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(upload)
            try:
                self.assertTrue(started.wait(2))
                self.assertFalse(future.done())
                with self.request("/api/state", headers=self.auth()) as response:
                    self.assertEqual(json.load(response)["jobs"], [])
            finally:
                release.set()
            self.assertTrue(future.result(timeout=2))

    def test_folder_upload_preserves_subdirectories_in_staging_and_output(self):
        relative_path = "Curso/subtema/grabación.wav"
        response = self.request(
            "/api/files", "POST", b"audio bytes",
            self.auth({
                "X-Filename": "grabación.wav",
                "X-Relative-Path": quote(relative_path, safe=""),
                "Content-Length": "11",
            }),
        )
        job_id = json.load(response)["id"]
        record = self.service._jobs[job_id]
        self.assertEqual(record["name"], relative_path)
        self.assertEqual(record["path"].relative_to(record["staging"]).as_posix(), relative_path)

        self.request("/api/start", "POST", b"", self.auth({"Content-Length": "0"})).close()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = next(item for item in self.service.state()["jobs"] if item["id"] == job_id)
            if job["status"] in {"done", "error"}:
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "done")
        self.assertTrue((self.service.output_dir / "Curso/subtema/grabación.txt").is_file())

    def test_folder_upload_rejects_traversal_and_cross_platform_names(self):
        initial_count = len(self.service._jobs)
        for unsafe_path in (
            "../escape.wav",
            "folder/../../escape.wav",
            "/absolute/escape.wav",
            "C:/escape.wav",
            "folder/NUL.wav",
            "folder/unsupported.pdf",
        ):
            with self.subTest(path=unsafe_path):
                with self.assertRaises(HTTPError) as error:
                    self.request(
                        "/api/files", "POST", b"audio",
                        self.auth({
                            "X-Filename": "escape.wav",
                            "X-Relative-Path": quote(unsafe_path, safe=""),
                            "Content-Length": "5",
                        }),
                    )
                self.assertEqual(error.exception.code, 400)
                error.exception.close()
        self.assertEqual(len(self.service._jobs), initial_count)

    def test_mixed_nested_folder_upload_queues_only_decodable_media(self):
        self.service.media_validator = lambda path: {
            "valid": path.read_bytes().startswith(b"decoded-media:"),
            "error": "No se pudo decodificar una pista de audio o vídeo.",
        }
        selected_folder = "Curso"
        files = (
            ("audio/voz.wav", b"decoded-media: valid wav"),
            ("documentos/notas.txt", b"texto plano"),
            ("imagenes/foto.png", b"\x89PNG\r\n\x1a\n"),
            ("subcarpeta/no-audio.mp3", b"texto renombrado como mp3"),
        )
        queued = []
        rejected = []
        for relative_path, content in files:
            path = f"{selected_folder}/{relative_path}"
            try:
                response = self.request(
                    "/api/files", "POST", content,
                    self.auth({
                        "X-Filename": Path(path).name,
                        "X-Relative-Path": quote(path, safe=""),
                        "Content-Length": str(len(content)),
                    }),
                )
                queued.append(json.load(response)["id"])
            except HTTPError as error:
                self.assertEqual(error.code, 400)
                error.close()
                rejected.append(path)

        jobs = self.service.state()["jobs"]
        self.assertEqual([job["id"] for job in jobs], queued)
        self.assertEqual([job["name"] for job in jobs], ["Curso/audio/voz.wav"])
        self.assertCountEqual(
            rejected,
            [
                "Curso/documentos/notas.txt",
                "Curso/imagenes/foto.png",
                "Curso/subcarpeta/no-audio.mp3",
            ],
        )
        self.assertEqual(jobs[0]["status"], "queued")

    def test_mutation_requires_origin_and_token(self):
        with self.assertRaises(HTTPError) as error:
            self.request("/api/start", "POST", b"", {"Content-Length": "0"})
        self.assertEqual(error.exception.code, 403)
        error.exception.close()

    def test_settings_validate_and_persist(self):
        settings = dict(self.service.settings, format="SRT", model="base")
        response = self.request(
            "/api/settings", "PUT", json.dumps(settings).encode(),
            self.auth({"Content-Type": "application/json"}),
        )
        self.assertEqual(json.load(response)["settings"]["format"], "SRT")
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/settings", "PUT", b'{"temperature": 9}',
                self.auth({"Content-Type": "application/json"}),
            )
        self.assertEqual(error.exception.code, 400)
        error.exception.close()
        with self.assertRaises(HTTPError) as error:
            self.request(
                "/api/settings", "PUT", b'{"model": []}',
                self.auth({"Content-Type": "application/json"}),
            )
        self.assertEqual(error.exception.code, 400)
        error.exception.close()
        persisted = json.loads((Path(self.temp.name) / "user_config.json").read_text())
        self.assertEqual(persisted["model"], "base")


    def test_large_upload_reads_in_bounded_chunks(self):
        length = CHUNK_SIZE * 2 + 17
        stream = GeneratedStream(length)
        job_id = self.service.add_stream("large.wav", stream, length)
        record = self.service._jobs[job_id]
        self.assertEqual(stream.remaining, 0)
        self.assertLessEqual(stream.max_read, CHUNK_SIZE)
        self.assertEqual(record["path"].stat().st_size, length)

    def test_browser_shutdown_stops_server_without_deadlock_and_keeps_outputs(self):
        self.service.worker_factory = ControlledWorker
        active_response = self.request(
            "/api/files", "POST", b"audio", self.auth({"X-Filename": "active.wav", "Content-Length": "5"}),
        )
        active_id = json.load(active_response)["id"]
        active_staging = self.service._jobs[active_id]["staging"]
        queued_id = self.service.add_stream("queued.wav", io.BytesIO(b"audio"), 5)
        queued_staging = self.service._jobs[queued_id]["staging"]
        existing_output = self.service.output_dir / "kept.txt"
        existing_output.write_text("keep this transcript", encoding="utf-8")
        unknown_temp = self.service.upload_dir / "unrelated"
        unknown_temp.mkdir()
        self.request("/api/start", "POST", b"", self.auth({"Content-Length": "0"})).close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and self.service._jobs[active_id].get("worker") is None:
            time.sleep(0.01)
        worker = self.service._jobs[active_id]["worker"]
        self.assertIsNotNone(worker)
        self.assertTrue(worker.started.wait(timeout=1))
        persistent_client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        persistent_client.request("GET", "/api/state")
        persistent_response = persistent_client.getresponse()
        self.assertEqual(persistent_response.status, 200)
        persistent_response.read()
        self.assertEqual(persistent_response.getheader("Connection"), "close")

        response = self.request("/api/shutdown", "POST", b"", self.auth({"Content-Length": "0"}))
        self.assertEqual(json.load(response), {"shutting_down": True})
        response.close()
        self.thread.join(timeout=2)
        self.assertFalse(self.thread.is_alive(), "shutdown left the HTTP serve loop blocked")
        self.server.server_close()
        self.service.close()
        self.assertFalse(active_staging.exists())
        self.assertFalse(queued_staging.exists())
        self.assertTrue(unknown_temp.exists())
        self.assertEqual(existing_output.read_text(encoding="utf-8"), "keep this transcript")
        persistent_client.close()

    def test_api_pause_resume_cancel_controls_active_job(self):
        self.service.worker_factory = ControlledWorker
        response = self.request(
            "/api/files", "POST", b"audio", self.auth({"X-Filename": "controls.wav", "Content-Length": "5"}),
        )
        job_id = json.load(response)["id"]
        self.request("/api/start", "POST", b"", self.auth({"Content-Length": "0"})).close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and self.service._jobs[job_id].get("worker") is None:
            time.sleep(0.01)
        worker = self.service._jobs[job_id]["worker"]
        self.assertIsNotNone(worker)
        self.assertTrue(worker.started.wait(timeout=1))
        for action, expected in (("pause", "paused"), ("resume", "running"), ("cancel", "cancelling")):
            response = self.request(f"/api/jobs/{job_id}/{action}", "POST", b"", self.auth({"Content-Length": "0"}))
            self.assertEqual(response.status, 200)
            response.close()
            status = next(j for j in self.service.state()["jobs"] if j["id"] == job_id)["status"]
            if action == "cancel":
                self.assertIn(status, {"cancelling", "cancelled"})
            else:
                self.assertEqual(status, expected)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            status = next(j for j in self.service.state()["jobs"] if j["id"] == job_id)["status"]
            if status == "cancelled":
                break
            time.sleep(0.02)
        self.assertEqual(status, "cancelled")

    def test_start_worker_publishes_output_and_cleans_upload(self):
        validation = {"valid": True, "duration": 12.5, "channels": 1, "frame_rate": 16000, "error": None}
        self.service.media_validator = lambda _path: validation
        response = self.request(
            "/api/files", "POST", b"audio", self.auth({"X-Filename": "sample.wav", "Content-Length": "5"}),
        )
        job_id = json.load(response)["id"]
        staging = self.service._jobs[job_id]["staging"]
        response = self.request("/api/start", "POST", b"", self.auth({"Content-Length": "0"}))
        self.assertEqual(response.status, 202)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = next(item for item in self.service.state()["jobs"] if item["id"] == job_id)
            if job["status"] in {"done", "error"}:
                break
            time.sleep(0.02)
        self.assertEqual(job["status"], "done")
        self.assertIs(self.service._jobs[job_id]["job"].validation, validation)
        self.assertFalse(staging.exists())
        self.assertEqual((self.service.output_dir / "sample.txt").read_text(), "local transcript")
        with urlopen(self.origin + f"/api/jobs/{job_id}/output") as output:
            self.assertEqual(output.read(), b"local transcript")


if __name__ == "__main__":
    unittest.main()
