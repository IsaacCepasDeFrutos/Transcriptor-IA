import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_config
from app_config import get_resource_path


class PackagedResourceTests(unittest.TestCase):
    def test_resource_path_uses_pyinstaller_internal_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            internal = Path(temp_dir) / "_internal"
            resource = internal / "ffmpeg"
            resource.mkdir(parents=True)

            with (
                patch("app_config.is_frozen", return_value=True),
                patch.object(sys, "_MEIPASS", str(internal), create=True),
            ):
                self.assertEqual(get_resource_path("ffmpeg"), resource)

    def test_resource_path_finds_macos_bundle_resources(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            contents = Path(temp_dir) / "TranscriptorIA.app" / "Contents"
            frameworks = contents / "Frameworks"
            resources = contents / "Resources" / "web"
            frameworks.mkdir(parents=True)
            resources.mkdir(parents=True)
            executable = contents / "MacOS" / "TranscriptorIA"

            with (
                patch("app_config.is_frozen", return_value=True),
                patch.object(sys, "_MEIPASS", str(frameworks), create=True),
                patch.object(sys, "executable", str(executable)),
            ):
                self.assertEqual(get_resource_path("web"), resources)

    def test_whisper_models_use_the_application_data_cache(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(os.environ):
            cache_dir = Path(temp_dir) / "models"
            with (
                patch("app_config.get_user_data_dir", return_value=Path(temp_dir)),
                patch("app_config.torch.hub.set_dir"),
            ):
                result = app_config.configure_whisper_cache()

            self.assertEqual(result, cache_dir)
            self.assertEqual(os.environ["XDG_CACHE_HOME"], str(cache_dir))


if __name__ == "__main__":
    unittest.main()
