# (C) %COMPANY%
"""JSON Lines logging: one JSON object per log record, to the console and to
this run's own judge log.

This reshapes what is logged; it never adds to it. The rule everywhere else
still holds -- messages name paths, sizes, hashes and the field that failed,
never file contents or untrusted text -- so a structured record carries
nothing a plain one didn't. A traceback is JSON-escaped into its record
instead of sprawling across lines, which is the point: `jq` can read the log
of a failed run.

The judge log is judge-log.jsonl inside the run's own directory, which
run_dir names and creates. Where a run's files live is that module's
business, not this one's: here the file is simply a second handler on the
root logger.
"""

import files
import json
import logging
import traceback

from datetime import datetime, timezone
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
JUDGE_LOG_FILENAME = "judge-log.jsonl"
RECORD_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
FIELD_TIME = "time"
FIELD_LEVEL = "level"
FIELD_LOGGER = "logger"
FIELD_MESSAGE = "message"
FIELD_ERROR = "error"
DEFAULT_LEVEL = logging.INFO


# TYPES
class JsonlFormatter(logging.Formatter):
    """The standard library's formatting extension point, delegating to
    jsonl_record.

    A class, not a function, because logging requires one here; it holds no
    state and all of the work is in the pure function it calls.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Return record as one JSON line."""
        return jsonl_record(record)


# PUBLIC FUNCTIONS
def jsonl_record(record: logging.LogRecord) -> str:
    """Return record as one line of JSON: time, level, logger and message,
    plus error only when the record carries exception info.

    Pure, so the format is testable without a logger. The error field is
    absent rather than null on the ordinary path: a log line is an event, not
    a fixed-schema record, and `jq 'select(.error)'` is what a reader wants.
    """
    fields = {
        FIELD_TIME: _record_time(record.created),
        FIELD_LEVEL: record.levelname,
        FIELD_LOGGER: record.name,
        FIELD_MESSAGE: record.getMessage(),
    }
    if record.exc_info is not None:
        fields[FIELD_ERROR] = _error_text(record.exc_info)
    return json.dumps(fields, ensure_ascii=False)


def configure_console() -> None:
    """Send the root logger to the console as JSON Lines, at DEFAULT_LEVEL.

    Called once, first thing in main(), before anything can log. The level is
    raised or lowered afterwards from --log-level.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonlFormatter())
    logging.basicConfig(level=DEFAULT_LEVEL, handlers=[handler])


def open_run_log(run_dir: Path) -> Path | Exception:
    """Attach this run's judge log to the root logger and return its path, or
    the error.

    Console output is unaffected: the file is a second handler carrying the
    same records in the same format. Opened as early in run() as the run
    directory exists, so everything after it is in both places.

    Anything a reader needs to interpret the file is logged after the handler
    is attached, so it is in the file -- starting with its own path.
    """
    LOGGER.debug("open_run_log(%s)", run_dir)
    path = run_dir / JUDGE_LOG_FILENAME
    try:
        handler = logging.FileHandler(path, encoding=files.UTF8)
    except OSError as err:
        LOGGER.error("cannot open the judge log %s", path, exc_info=err)
        return err
    handler.setFormatter(JsonlFormatter())
    logging.getLogger().addHandler(handler)
    LOGGER.info("judge log: %s", path)
    return path


# PRIVATE FUNCTIONS
def _record_time(created: float) -> str:
    """Return a log record's creation time as an ISO 8601 UTC string."""
    return datetime.fromtimestamp(created, timezone.utc).strftime(RECORD_TIME_FORMAT)


def _error_text(exc_info: tuple) -> str:
    """Return exc_info as its formatted traceback, newlines and all: json
    escapes them, so the whole traceback stays on the record's one line.
    """
    return "".join(traceback.format_exception(*exc_info)).strip()
