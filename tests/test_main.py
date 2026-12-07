import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

from main import collect_startup_paths


class EntrypointTests(unittest.TestCase):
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
