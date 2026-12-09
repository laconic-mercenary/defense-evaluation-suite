# (C) %COMPANY%
"""Tests for model_log.py."""

import model_log
import json
import logging
import tempfile
import unittest

from pathlib import Path

# CONSTS
RECORD = model_log.CallRecord(
    run_id="20261125T041233Z-a1b2c3", answer_file="/cases/foo/QUESTION_ANSWERS.md",
    question=1, repeat=1, system_message="grade one answer", user_message="Q1",
    raw_reply='{"band": "full"}', error=None,
)


# TYPES
class OpenModelLogTest(unittest.TestCase):
    """Tests for open_log."""

    def tearDown(self) -> None:
        """Detach whatever handler the test attached, so tests don't share a file."""
        for handler in list(model_log.CALL_LOGGER.handlers):
            model_log.CALL_LOGGER.removeHandler(handler)
            handler.close()

    def test_creates_the_file_and_records_a_call(self) -> None:
        """The file is created in the run directory and a recorded call is one JSON line."""
        with tempfile.TemporaryDirectory() as tmp:
            path = model_log.open_log(Path(tmp))
            self.assertEqual(path, Path(tmp) / model_log.LOG_FILENAME)
            model_log.record_call(RECORD)
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["run_id"], RECORD.run_id)

    def test_does_not_reach_the_normal_log(self) -> None:
        """Model call records never propagate to the root logger."""
        with tempfile.TemporaryDirectory() as tmp:
            model_log.open_log(Path(tmp))
            self.assertFalse(model_log.CALL_LOGGER.propagate)

    def test_a_second_call_keeps_the_first_file(self) -> None:
        """Opening twice in one process does not switch files mid-run."""
        with tempfile.TemporaryDirectory() as tmp:
            first = model_log.open_log(Path(tmp))
            second = model_log.open_log(Path(tmp) / "second")
            model_log.record_call(RECORD)
            self.assertEqual(first.read_text(encoding="utf-8").strip().count("\n"), 0)
            self.assertFalse(second.exists())

    def test_returns_the_error_when_the_directory_cannot_be_made(self) -> None:
        """A run directory that doesn't exist returns the OSError."""
        with tempfile.TemporaryDirectory() as tmp:
            result = model_log.open_log(Path(tmp) / "missing")
            self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
