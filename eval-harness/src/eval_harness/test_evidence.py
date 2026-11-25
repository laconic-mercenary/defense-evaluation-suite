# (C) %COMPANY%
"""Tests for evidence.py."""

import evidence
import json
import log
import logging
import tempfile
import unittest

from datetime import datetime, timezone
from pathlib import Path

# CONSTS
STARTED_AT = datetime(2026, 11, 25, 4, 12, 33, tzinfo=timezone.utc)
ANSWERS_DIR = "/home/x/forensic-agent-answers/case-insider-dns-tunnel-exfil"
EXPECTED_NAME = "evidence-20261125T041233Z-case-insider-dns-tunnel-exfil.jsonl"
RECORD = evidence.CallRecord(
    run_id="20261125T041233Z-a1b2c3", answer_file="/cases/foo/QUESTION_ANSWERS.md",
    question=1, repeat=1, system_message="grade one answer", user_message="Q1",
    raw_reply='{"band": "full"}', error=None,
)


# TYPES
class EvidenceLogNameTest(unittest.TestCase):
    """Tests for evidence_log_name."""

    def test_filename_format(self) -> None:
        """The name is evidence-{utc time}-{slug}.jsonl."""
        self.assertEqual(evidence.evidence_log_name(ANSWERS_DIR, STARTED_AT), EXPECTED_NAME)

    def test_pairs_with_the_grading_log(self) -> None:
        """Both names differ only in their prefix, so one run's files glob together."""
        grading = log.run_log_name(ANSWERS_DIR, STARTED_AT)
        self.assertEqual(
            grading.removeprefix(log.GRADING_PREFIX),
            evidence.evidence_log_name(ANSWERS_DIR, STARTED_AT).removeprefix(evidence.EVIDENCE_PREFIX),
        )

    def test_unusable_slug_falls_back(self) -> None:
        """An unusable directory name names the evidence log too."""
        self.assertIn(log.SLUG_UNKNOWN, evidence.evidence_log_name("/cases/bad name", STARTED_AT))


class OpenEvidenceLogTest(unittest.TestCase):
    """Tests for open_evidence_log."""

    def tearDown(self) -> None:
        """Detach whatever handler the test attached, so tests don't share a file."""
        for handler in list(evidence.EVIDENCE_LOGGER.handlers):
            evidence.EVIDENCE_LOGGER.removeHandler(handler)
            handler.close()

    def test_creates_the_file_and_records_a_call(self) -> None:
        """The file is created in logs_dir and a recorded call is one JSON line."""
        with tempfile.TemporaryDirectory() as tmp:
            logs_dir = Path(tmp) / "logs"
            path = evidence.open_evidence_log(ANSWERS_DIR, STARTED_AT, logs_dir)
            self.assertEqual(path, logs_dir / EXPECTED_NAME)
            evidence.record_call(RECORD)
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["run_id"], RECORD.run_id)

    def test_does_not_reach_the_normal_log(self) -> None:
        """Evidence records never propagate to the root logger."""
        with tempfile.TemporaryDirectory() as tmp:
            evidence.open_evidence_log(ANSWERS_DIR, STARTED_AT, Path(tmp) / "logs")
            self.assertFalse(evidence.EVIDENCE_LOGGER.propagate)

    def test_a_second_call_keeps_the_first_file(self) -> None:
        """Opening twice in one process does not switch files mid-run."""
        with tempfile.TemporaryDirectory() as tmp:
            first = evidence.open_evidence_log(ANSWERS_DIR, STARTED_AT, Path(tmp) / "logs")
            second = evidence.open_evidence_log("/cases/other-case", STARTED_AT, Path(tmp) / "logs")
            evidence.record_call(RECORD)
            self.assertEqual(first.read_text(encoding="utf-8").strip().count("\n"), 0)
            self.assertFalse(second.exists())

    def test_returns_the_error_when_the_directory_cannot_be_made(self) -> None:
        """A logs directory that can't exist returns the OSError."""
        with tempfile.NamedTemporaryFile() as blocker:
            result = evidence.open_evidence_log(ANSWERS_DIR, STARTED_AT, Path(blocker.name) / "logs")
            self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
