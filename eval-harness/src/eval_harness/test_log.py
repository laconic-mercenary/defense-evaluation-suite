# (C) %COMPANY%
"""Tests for log.py."""

import json
import log
import logging
import tempfile
import unittest

from datetime import datetime
from pathlib import Path

# CONSTS
LOGGER_NAME = "test_logger"
MESSAGE = "input file %s sha256=%s"
MESSAGE_ARGS = ("/cases/foo/QUESTION_ANSWERS.md", "abc123")
MESSAGE_RENDERED = "input file /cases/foo/QUESTION_ANSWERS.md sha256=abc123"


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


class OpenRunLogTest(unittest.TestCase):
    """Tests for open_run_log."""

    def tearDown(self) -> None:
        """Detach any handler this test attached to the root logger."""
        for handler in list(logging.getLogger().handlers):
            if isinstance(handler, logging.FileHandler):
                logging.getLogger().removeHandler(handler)
                handler.close()

    def test_creates_the_file_and_logs_json_to_it(self) -> None:
        """The judge log is created in the run directory, and a record written
        after it parses.
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = log.open_run_log(Path(tmp))
            self.assertEqual(path, Path(tmp) / log.JUDGE_LOG_FILENAME)
            logging.getLogger(LOGGER_NAME).error("cannot read input file %s", "x.md")
            lines = path.read_text(encoding="utf-8").strip().splitlines()
            self.assertTrue(all(json.loads(line) for line in lines))
            self.assertEqual(json.loads(lines[-1])[log.FIELD_MESSAGE], "cannot read input file x.md")

    def test_the_log_names_itself_inside_itself(self) -> None:
        """The file records its own path, so a log found on its own says where
        it came from. At INFO, the level main() sets before anything logs.
        """
        root = logging.getLogger()
        previous = root.level
        root.setLevel(logging.INFO)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = log.open_run_log(Path(tmp))
                messages = [json.loads(line)[log.FIELD_MESSAGE]
                            for line in path.read_text(encoding="utf-8").strip().splitlines()]
                self.assertTrue(any(str(path) in message for message in messages))
        finally:
            root.setLevel(previous)

    def test_returns_the_error_when_the_file_cannot_be_opened(self) -> None:
        """A run directory that doesn't exist returns the OSError."""
        with tempfile.TemporaryDirectory() as tmp:
            result = log.open_run_log(Path(tmp) / "missing")
            self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
