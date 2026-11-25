# (C) %COMPANY%
"""Tests for log.py."""

import json
import log
import logging
import unittest

from datetime import datetime, timezone
from pathlib import Path

# CONSTS
LOGGER_NAME = "test_logger"
MESSAGE = "input file %s sha256=%s"
MESSAGE_ARGS = ("/cases/foo/QUESTION_ANSWERS.md", "abc123")
MESSAGE_RENDERED = "input file /cases/foo/QUESTION_ANSWERS.md sha256=abc123"
STARTED_AT = datetime(2026, 11, 25, 4, 12, 33, tzinfo=timezone.utc)
ANSWERS_DIR = "/home/x/forensic-agent-answers/case-insider-dns-tunnel-exfil"
SLUG = "case-insider-dns-tunnel-exfil"
EXPECTED_NAME = "grading-20261125T041233Z-case-insider-dns-tunnel-exfil.jsonl"


# PRIVATE FUNCTIONS
def _record(level: int = logging.INFO, exc_info=None) -> logging.LogRecord:
    """Return a log record carrying MESSAGE and MESSAGE_ARGS."""
    return logging.LogRecord(
        name=LOGGER_NAME, level=level, pathname=__file__, lineno=1,
        msg=MESSAGE, args=MESSAGE_ARGS, exc_info=exc_info,
    )


def _caught() -> tuple:
    """Return exc_info for a real, raised-and-caught error."""
    try:
        raise ValueError("answer_quote isn't from the answer file (Q1, coverage 0.44)")
    except ValueError:
        import sys
        return sys.exc_info()


# TYPES
class JsonlRecordTest(unittest.TestCase):
    """Tests for jsonl_record."""

    def test_is_one_line_of_json(self) -> None:
        """A record becomes exactly one line, and that line parses as JSON."""
        line = log.jsonl_record(_record())
        self.assertNotIn("\n", line)
        self.assertIsInstance(json.loads(line), dict)

    def test_carries_level_logger_and_message(self) -> None:
        """Level, logger name and the %-formatted message are all present."""
        fields = json.loads(log.jsonl_record(_record()))
        self.assertEqual(fields[log.FIELD_LEVEL], "INFO")
        self.assertEqual(fields[log.FIELD_LOGGER], LOGGER_NAME)
        self.assertEqual(fields[log.FIELD_MESSAGE], MESSAGE_RENDERED)

    def test_time_is_iso_utc(self) -> None:
        """The time field parses back as a UTC timestamp."""
        fields = json.loads(log.jsonl_record(_record()))
        parsed = datetime.strptime(fields[log.FIELD_TIME], log.RECORD_TIME_FORMAT)
        self.assertIsInstance(parsed, datetime)

    def test_no_error_field_without_exception(self) -> None:
        """An ordinary record has no error field at all."""
        self.assertNotIn(log.FIELD_ERROR, json.loads(log.jsonl_record(_record())))

    def test_traceback_stays_on_one_line(self) -> None:
        """A traceback is escaped into the record, not spread across lines."""
        line = log.jsonl_record(_record(level=logging.ERROR, exc_info=_caught()))
        self.assertNotIn("\n", line)
        error = json.loads(line)[log.FIELD_ERROR]
        self.assertIn("ValueError", error)
        self.assertIn("\n", error)


class CaseSlugTest(unittest.TestCase):
    """Tests for case_slug."""

    def test_takes_the_directory_name(self) -> None:
        """The slug is the answers directory's own name."""
        self.assertEqual(log.case_slug(ANSWERS_DIR), SLUG)

    def test_ignores_a_trailing_separator(self) -> None:
        """A trailing slash doesn't produce an empty slug."""
        self.assertEqual(log.case_slug(ANSWERS_DIR + "/"), SLUG)

    def test_rejects_a_path_traversal(self) -> None:
        """A name that isn't filename-safe falls back, never builds a path."""
        self.assertEqual(log.case_slug("/cases/.."), log.SLUG_UNKNOWN)

    def test_rejects_an_empty_name(self) -> None:
        """An empty directory name falls back."""
        self.assertEqual(log.case_slug(""), log.SLUG_UNKNOWN)

    def test_rejects_a_name_with_a_space(self) -> None:
        """A space is not allowed in a slug."""
        self.assertEqual(log.case_slug("/cases/my case"), log.SLUG_UNKNOWN)


class RunLogNameTest(unittest.TestCase):
    """Tests for run_log_name."""

    def test_filename_format(self) -> None:
        """The name is grading-{utc time}-{slug}.jsonl."""
        self.assertEqual(log.run_log_name(ANSWERS_DIR, STARTED_AT), EXPECTED_NAME)

    def test_converts_to_utc(self) -> None:
        """A non-UTC start time is named by its UTC equivalent."""
        local = STARTED_AT.astimezone(timezone.max)
        self.assertEqual(log.run_log_name(ANSWERS_DIR, local), EXPECTED_NAME)


class OpenRunLogTest(unittest.TestCase):
    """Tests for open_run_log."""

    def tearDown(self) -> None:
        """Detach any handler this test attached to the root logger."""
        for handler in list(logging.getLogger().handlers):
            if isinstance(handler, logging.FileHandler):
                logging.getLogger().removeHandler(handler)
                handler.close()

    def test_creates_the_file_and_logs_json_to_it(self) -> None:
        """The log file is created, and a record written after it parses."""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            logs_dir = Path(tmp) / "logs"
            path = log.open_run_log(ANSWERS_DIR, STARTED_AT, logs_dir)
            self.assertEqual(path, logs_dir / EXPECTED_NAME)
            logging.getLogger(LOGGER_NAME).error("cannot read input file %s", "x.md")
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertTrue(all(json.loads(line) for line in lines))
            self.assertEqual(json.loads(lines[-1])[log.FIELD_MESSAGE], "cannot read input file x.md")

    def test_an_unknown_case_log_says_why_inside_itself(self) -> None:
        """A log named unknown-case records the fallback in the file, not only
        on the console: the console is gone by the time anyone reads the file.
        """
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = log.open_run_log("/cases/bad name", STARTED_AT, Path(tmp) / "logs")
            messages = [json.loads(line)[log.FIELD_MESSAGE]
                        for line in path.read_text(encoding="utf-8").strip().splitlines()]
            self.assertTrue(any(log.SLUG_UNKNOWN in message for message in messages))

    def test_returns_the_error_when_the_directory_cannot_be_made(self) -> None:
        """A logs directory that can't exist returns the OSError."""
        import tempfile
        with tempfile.NamedTemporaryFile() as blocker:
            result = log.open_run_log(ANSWERS_DIR, STARTED_AT, Path(blocker.name) / "logs")
            self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
