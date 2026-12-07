import json
from pathlib import Path
import tempfile
import unittest

from main import collect_startup_paths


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
