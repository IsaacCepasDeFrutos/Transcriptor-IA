import json
from pathlib import Path
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, urlopen

from main import collect_startup_paths


def run_with_idle_socket(root, scenario):
    import main
    from ui import web

    start = web.start_local_server
    root = Path(root)
    (root / "index.html").write_text("test", encoding="utf-8")

    def launch(service):
        server, url, thread = start(
            service, open_browser=False, web_root=root, monitor_interval=0.02,
            lifecycle=web.LifecycleManager(lease_seconds=0.2, shutdown_grace_seconds=0.1),
        )
        # Browsers can preconnect without ever sending an HTTP request.
        server.idle_socket = socket.create_connection(("127.0.0.1", server.server_port))
        headers = {"Origin": url.rstrip("/"), "X-Transcriptor-Token": server.transcriptor_token}
        heartbeat = Request(url + "api/lifecycle/heartbeat", b'{"client_id":"0123456789abcdef"}', headers)
        with urlopen(heartbeat, timeout=2) as response:
            assert json.load(response)["alive"]
        if scenario == "blocked":
            main.SHUTDOWN_TIMEOUT_SECONDS = 0.3
            service.close = threading.Event().wait
        if scenario != "lease":
            with urlopen(Request(url + "api/shutdown", b"", headers), timeout=2) as response:
                assert json.load(response)["shutting_down"]
        print("ready", flush=True)
        return server, url, thread

    config = SimpleNamespace(WHISPER_DEVICE="cpu", WHISPER_MODEL="small")
    with (
        patch.dict(sys.modules, app_config=config),
        patch.object(main, "_get_runtime_data_dir", return_value=root),
        patch.object(main, "verify_ffmpeg"),
        patch.object(web, "start_local_server", launch),
    ):
        sys.exit(main.main(["main.py"]))


class EntrypointTests(unittest.TestCase):
    def run_shutdown(self, root, scenario):
        return subprocess.run(
            [sys.executable, "-c", "from tests.test_main import run_with_idle_socket; "
             "import sys; run_with_idle_socket(*sys.argv[1:])", root, scenario],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=10,
        )

    def test_shutdown_exits_with_idle_browser_socket(self):
        for scenario in ("button", "lease"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as root:
                result = self.run_shutdown(root, scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(b"ready", result.stdout)
                log = (Path(root) / "app.log").read_text(encoding="utf-8")
                self.assertIn("Cierre de Transcriptor IA finalizado", log)

    def test_watchdog_logs_and_exits_if_cleanup_hangs(self):
        with tempfile.TemporaryDirectory() as root:
            result = self.run_shutdown(root, "blocked")
            self.assertEqual(result.returncode, 1, result.stderr)
            log = (Path(root) / "app.log").read_text(encoding="utf-8")
            self.assertIn("se fuerza la salida del proceso", log)

    def test_multiprocessing_helper_exits_before_app_startup(self):
        with patch("multiprocessing.freeze_support", side_effect=SystemExit(0)) as freeze_support:
            with patch.object(Path, "mkdir", side_effect=AssertionError("Application started")):
                with self.assertRaises(SystemExit) as exit_context:
                    runpy.run_module("main", run_name="__main__")

        self.assertEqual(exit_context.exception.code, 0)
        freeze_support.assert_called_once_with()


class StartupPathTests(unittest.TestCase):
    def test_collects_arguments_and_valid_queue_files_once(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            startup_file = root / "startup.json"
            queue_file = root / "openwith.json"
            startup_file.write_text(json.dumps(["from-file.wav", "direct.wav"]), encoding="utf-8")
            queue_file.write_text(json.dumps(["queued.wav", "direct.wav"]), encoding="utf-8")

            paths = collect_startup_paths(
                ["main.py", "direct.wav", f"--startup-paths-file={startup_file}"],
                queue_file,
            )

            self.assertEqual(paths, ["direct.wav", "from-file.wav", "queued.wav"])
            self.assertFalse(startup_file.exists())
            self.assertFalse(queue_file.exists())

    def test_invalid_queue_file_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            queue_file = Path(temp_dir) / "openwith.json"
            queue_file.write_text("{invalid", encoding="utf-8")

            with self.assertLogs("main", level="ERROR"):
                paths = collect_startup_paths(["main.py"], queue_file)

            self.assertEqual(paths, [])
            self.assertTrue(queue_file.exists())


if __name__ == "__main__":
    unittest.main()
