# (C) %COMPANY%
"""Grading log: the grades themselves, one JSON line per grade.

The same lines report.emit prints to stdout, written to a file as well, so
forgetting the shell redirect no longer loses a run's results. Both come
from one serialization, so the file and stdout are byte-identical and a
diff between them is a valid check.

This is a run's result, not a diagnostic: every metric reads it and both
reports are built from it. It holds bands, points and verbatim rubric
conditions, so protect it like forensic-agent-answers/.

Opened before the first model call, so a run that cannot write its grades
fails before spending anything rather than part way through.
"""

import files
import logging

from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
# Must differ from this module's own name ("grading_log"): getLogger returns
# the same logger for the same name, so status lines would land in the file.
GRADE_LOGGER = logging.getLogger("judge_grades")
# Set at import, not only in open_log: a grade recorded before the log is
# open must not propagate to the root logger, where a whole grade would land
# in the judge log and on the console.
GRADE_LOGGER.propagate = False
LOG_FILENAME = "grading-log.jsonl"
GRADE_FORMAT = "%(message)s"


# PUBLIC FUNCTIONS
def open_log(run_dir: Path) -> Path | Exception:
    """Attach this run's grading log file to the grade logger and return its
    path, or the error.

    Calling this twice in one process keeps the first file: the
    harness grades one run per process, so a second call is a bug, not a new
    run.
    """
    LOGGER.debug("open_log(%s)", run_dir)
    path = run_dir / LOG_FILENAME
    if GRADE_LOGGER.handlers:
        LOGGER.warning("the grading log is already open, keeping it and ignoring %s", path)
        return path
    handler = _open_handler(path)
    if isinstance(handler, Exception):
        return handler
    handler.setFormatter(logging.Formatter(GRADE_FORMAT))
    GRADE_LOGGER.addHandler(handler)
    GRADE_LOGGER.setLevel(logging.INFO)
    LOGGER.info("grading log: %s", path)
    return path


def record_grade(line: str) -> None:
    """Append one already-serialized grade to the grading log."""
    GRADE_LOGGER.info(line)


# PRIVATE FUNCTIONS
def _open_handler(path: Path) -> logging.FileHandler | Exception:
    """Return a file handler on path, or the error."""
    try:
        return logging.FileHandler(path, encoding=files.UTF8)
    except OSError as err:
        LOGGER.error("cannot open the grading log %s", path, exc_info=err)
        return err
