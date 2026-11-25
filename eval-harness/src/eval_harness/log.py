# (C) %COMPANY%
"""JSON Lines logging: one JSON object per log record, to the console and to
this run's own log file.

This reshapes what is logged; it never adds to it. The rule everywhere else
still holds -- messages name paths, sizes, hashes and the field that failed,
never file contents or untrusted text -- so a structured record carries
nothing a plain one didn't. A traceback is JSON-escaped into its record
instead of sprawling across lines, which is the point: `jq` can read the log
of a failed run.

The run log is named for the case and the second the run started, and lands
in logs/ beside that run's evidence log. Both names come from run_file_name,
so they pair exactly. That directory is gitignored because the evidence log
holds answer keys; these files name a case slug, which is itself
answer-revealing, so they stay there too.
"""

import config
import files
import json
import logging
import re
import traceback

from datetime import datetime, timezone
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
LOGS_DIR = config.EVAL_HARNESS_DIR / "logs"
# Matches main.RUN_ID_TIME_FORMAT, so a run log's name shares its prefix with
# the run_id recorded in every grade: one grep ties the two together.
FILENAME_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
FILENAME_FORMAT = "{prefix}-{time}-{slug}.jsonl"
GRADING_PREFIX = "grading"
RECORD_TIME_FORMAT = "%Y-%m-%dT%H:%M:%S.%fZ"
# A slug becomes part of a filename, so it is restricted rather than trusted:
# answers_dir comes from the command line.
SLUG_ALLOWED = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SLUG_UNKNOWN = "unknown-case"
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


def case_slug(answers_dir: str) -> str:
    """Return the case slug for answers_dir: its directory name if that is a
    plain, filename-safe name, else SLUG_UNKNOWN.

    The slug only names the log file. An unusable one is replaced rather than
    returned as an error: losing the run's log name is not worth failing a
    grading run over. Silent on purpose -- it runs before the log file is
    attached, so open_run_log reports the fallback once the file can record it.
    """
    LOGGER.debug("case_slug(%s)", answers_dir)
    name = Path(answers_dir).name
    if not SLUG_ALLOWED.fullmatch(name):
        return SLUG_UNKNOWN
    return name


def run_file_name(prefix: str, answers_dir: str, started_at: datetime) -> str:
    """Return the filename for one of a run's files: {prefix}-{time}-{slug}.jsonl.

    Every file a run writes is named through here, from the same started_at
    and answers_dir, so they differ only in their prefix: one glob on
    *-{time}-{slug}.jsonl collects everything one run produced, and the time
    matches the run_id inside the grades.
    """
    LOGGER.debug("run_file_name(%s, %s)", prefix, answers_dir)
    return FILENAME_FORMAT.format(
        prefix=prefix,
        time=started_at.astimezone(timezone.utc).strftime(FILENAME_TIME_FORMAT),
        slug=case_slug(answers_dir),
    )


def run_log_name(answers_dir: str, started_at: datetime) -> str:
    """Return the filename for a run's log: grading-{time}-{slug}.jsonl."""
    LOGGER.debug("run_log_name(%s)", answers_dir)
    return run_file_name(GRADING_PREFIX, answers_dir, started_at)


def configure_console() -> None:
    """Send the root logger to the console as JSON Lines, at DEFAULT_LEVEL.

    Called once, first thing in main(), before anything can log. The level is
    raised or lowered afterwards from --log-level.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonlFormatter())
    logging.basicConfig(level=DEFAULT_LEVEL, handlers=[handler])


def open_run_log(answers_dir: str, started_at: datetime, logs_dir: Path = LOGS_DIR) -> Path | Exception:
    """Attach this run's log file to the root logger and return its path, or
    the error.

    Console output is unaffected: the file is a second handler carrying the
    same records in the same format. Opened as early in run() as the case
    slug is known, so everything after it is in both places; this function's
    own debug lines, emitted while building the name, reach the console only.

    Anything a reader needs to interpret the file is logged after the handler
    is attached, so it is in the file: the path, and the fallback slug when
    the directory name couldn't be used. A file called unknown-case has to
    say why inside itself.
    """
    LOGGER.debug("open_run_log(%s)", answers_dir)
    path = logs_dir / run_log_name(answers_dir, started_at)
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding=files.UTF8)
    except OSError as err:
        LOGGER.error("cannot open the run log %s", path, exc_info=err)
        return err
    handler.setFormatter(JsonlFormatter())
    logging.getLogger().addHandler(handler)
    LOGGER.info("run log: %s", path)
    if case_slug(answers_dir) == SLUG_UNKNOWN:
        LOGGER.warning(
            "the answers directory name %r is not a usable case slug, so this log is named %r",
            Path(answers_dir).name, SLUG_UNKNOWN)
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
