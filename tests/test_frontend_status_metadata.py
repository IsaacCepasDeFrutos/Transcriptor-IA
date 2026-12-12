from collections import deque
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
from unittest.mock import Mock

from ui.event_bus import EventBus, EventType
from ui.web import TranscriptionService
from transcribe.text_correction import CorrectionResult


class StatusMetadataTests(unittest.TestCase):
    def setUp(self):
        self.service = TranscriptionService.__new__(TranscriptionService)
        self.service._events = EventBus()
        self.service._lock = threading.RLock()
        self.service._correction_pending = deque()
        self.record = {
            "id": "test", "status": "running", "message": "starting",
            "message_is_detail": False, "progress": 0, "eta": None,
            "cancel_requested": False, "correction_cancel": threading.Event(),
        }
        self.service._jobs = {"test": self.record}

    def test_worker_progress_and_error_metadata(self):
        detail = "segment 2/5; diagnostic"
        self.service._events.emit(EventType.JOB_UPDATE, {"status": detail, "progress": 0.4})
        self.service._consume_events(self.record)
        self.assertTrue(self.record["message_is_detail"])
        self.assertEqual(self.record["message"], detail)
        self.service._events.emit(EventType.ERROR, "raw diagnostic")
        self.service._consume_events(self.record)
        self.assertFalse(self.record["message_is_detail"])
        self.assertEqual(self.record["error"], "raw diagnostic")

    def test_pause_resume_and_cancel_clear_previous_detail_marker(self):
        worker = Mock()
        self.record["worker"] = worker
        self.record["message_is_detail"] = True
        self.service.pause("test")
        self.assertFalse(self.record["message_is_detail"])
        self.service.resume("test")
        self.assertFalse(self.record["message_is_detail"])
        self.record["message_is_detail"] = True
        self.service.cancel("test")
        self.assertFalse(self.record["message_is_detail"])
        worker.cancel.assert_called_once()

    def test_correction_queue_and_cancel_are_routine(self):
        self.service._enqueue_correction(self.record, "small")
        self.assertFalse(self.record["correction_message_is_detail"])
        self.service.cancel_correction("test")
        self.assertFalse(self.record["correction_message_is_detail"])
        self.assertTrue(self.record["correction_logs"])

    def test_rejected_correction_keeps_warning_as_detail(self):
        self.service._enqueue_correction(self.record, "small")
        self.service.data_dir = Path(".")
        self.record["output"] = Path("original.txt")
        with patch("ui.web.model_installed", return_value=True), \
             patch("ui.web.read_document", return_value="original"), \
             patch("ui.web.correct_text", return_value=CorrectionResult(text="original", has_rejected_changes=True)), \
             patch("ui.web.write_document"), patch("ui.web.os.replace"), \
             patch.object(Path, "exists", return_value=False), patch.object(Path, "unlink"):
            self.service._run_correction(self.record)
        self.assertTrue(self.record["correction_message_is_detail"])
        self.assertTrue(self.record["correction_has_rejected_changes"])
        self.assertIn(self.record["correction_message"], self.record["correction_logs"][-1])

    def test_interrupted_correction_clears_detail_marker(self):
        self.service._enqueue_correction(self.record, "small")
        self.service.data_dir = Path(".")
        self.record.update(output=Path("original.txt"), correction_message_is_detail=True)
        with patch("ui.web.model_installed", return_value=True), \
             patch("ui.web.read_document", return_value="original"), \
             patch("ui.web.correct_text", side_effect=InterruptedError):
            self.service._run_correction(self.record)
        self.assertEqual(self.record["correction_status"], "cancelled")
        self.assertFalse(self.record["correction_message_is_detail"])

    def test_shutdown_resets_job_marker_without_hiding_correction_detail(self):
        worker = Mock()
        self.service._worker = worker
        self.service._active_id = "test"
        self.service._dispatcher = None
        self.service._models = Mock()
        self.service._remove_staging = Mock()
        self.record.update(
            staging="unused", message_is_detail=True,
            correction_status="running", correction_message="correction detail",
            correction_message_is_detail=True,
        )
        self.service.close()
        self.assertFalse(self.record["message_is_detail"])
        self.assertTrue(self.record["correction_cancel"].is_set())
        self.assertTrue(self.record["correction_message_is_detail"])
        self.assertEqual(self.record["correction_message"], "correction detail")
        worker.cancel.assert_called_once()

    def test_queued_correction_shutdown_retains_its_routine_marker(self):
        self.service._enqueue_correction(self.record, "small")
        self.record["staging"] = "unused"
        self.service._worker = None
        self.service._active_id = None
        self.service._dispatcher = None
        self.service._models = Mock()
        self.service._remove_staging = Mock()
        self.service.close()
        self.assertEqual(self.record["correction_status"], "cancelled")
        self.assertFalse(self.record["correction_message_is_detail"])


if __name__ == "__main__":
    unittest.main()
