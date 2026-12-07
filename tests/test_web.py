import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from unittest.mock import patch

from ui.event_bus import EventType
from ui.web import CHUNK_SIZE, TranscriptionService, _safe_filename, create_local_server, start_local_server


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


class LocalWebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = TranscriptionService(self.temp.name, worker_factory=FakeWorker)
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

    def test_launcher_waits_for_loopback_server_before_opening_browser(self):
        self.assertEqual(self.url.split(":")[1].strip("/"), "127.0.0.1")
        with patch("webbrowser.open", return_value=True) as open_browser:
            from ui.web import start_local_server
            server, url, thread = start_local_server(
                self.service, open_browser=True, web_root=self.web_root,
            )
            try:
                open_browser.assert_called_once_with(url)
                with urlopen(url + "health", timeout=2) as response:
                    self.assertEqual(response.status, 200)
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

    def test_static_server_rejects_paths_outside_frontend_root(self):
        secret = Path(self.temp.name) / "secret.txt"
        secret.write_text("not public", encoding="utf-8")
        with self.assertRaises(HTTPError) as error:
            self.request("/..%2fsecret.txt")
        self.assertEqual(error.exception.code, 404)
        error.exception.close()

    def test_upload_stream_queues_file_and_rejects_unsafe_names(self):
        self.assertEqual(_safe_filename("..\\private.wav"), "private.wav")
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
        self.assertFalse(staging.exists())
        self.assertEqual((self.service.output_dir / "sample.txt").read_text(), "local transcript")
        with urlopen(self.origin + f"/api/jobs/{job_id}/output") as output:
            self.assertEqual(output.read(), b"local transcript")


if __name__ == "__main__":
    unittest.main()
