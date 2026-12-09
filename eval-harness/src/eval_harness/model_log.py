# (C) %COMPANY%
"""Model log: every prompt sent to the model and every raw reply.

A separate logger that appends JSON Lines to model-log.jsonl in the run's
own directory, beside that run's grades and judge log.
Nothing here reaches the normal log (propagate is off). The file holds
answer keys (rubric entries, briefings): protect it like forensic-agent-answers/.

One file per run rather than one running file: a run's calls are what you
read when a grade looks wrong, and finding them meant seeking through every
run that came before. A run's files also delete as a unit, which matters for
a file that holds answer keys.
"""

import files
import json
import logging

from dataclasses import asdict, dataclass
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
# Must differ from this module's own name ("model_log"): getLogger returns the
# same logger for the same name, so status lines would land in the file.
CALL_LOGGER = logging.getLogger("judge_model_calls")
# Set at import, not only in open_log: a call recorded before the log is open
# must not propagate to the root logger, where a whole prompt would land in
# the judge log and on the console.
CALL_LOGGER.propagate = False
LOG_FILENAME = "model-log.jsonl"
CALL_FORMAT = "%(message)s"


# TYPES
@dataclass(frozen=True)
class CallRecord:
    """One model call. raw_reply is None if the call failed; error says why."""

    run_id: str
    answer_file: str
    question: int
    repeat: int
    system_message: str
    user_message: str
    raw_reply: str | None
    error: str | None


# PUBLIC FUNCTIONS
def open_log(run_dir: Path) -> Path | Exception:
    """Attach this run's model log file to the call logger and return its
    path, or the error.

    Calling this twice in one process keeps the first file: the
    harness grades one run per process, so a second call is a bug, not a new
    run.
    """
    LOGGER.debug("open_log(%s)", run_dir)
    path = run_dir / LOG_FILENAME
    if CALL_LOGGER.handlers:
        LOGGER.warning("the model log is already open, keeping it and ignoring %s", path)
        return path
    handler = _open_handler(path)
    if isinstance(handler, Exception):
        return handler
    handler.setFormatter(logging.Formatter(CALL_FORMAT))
    CALL_LOGGER.addHandler(handler)
    CALL_LOGGER.setLevel(logging.INFO)
    LOGGER.info("model log: %s", path)
    return path


def record_call(record: CallRecord) -> None:
    """Append one model call to the model log as a JSON line."""
    LOGGER.debug("record_call(Q%d, repeat %d)", record.question, record.repeat)
    CALL_LOGGER.info(json.dumps(asdict(record), ensure_ascii=False))


# PRIVATE FUNCTIONS
def _open_handler(path: Path) -> logging.FileHandler | Exception:
    """Return a file handler on path, or the error."""
    try:
        return logging.FileHandler(path, encoding=files.UTF8)
    except OSError as err:
        LOGGER.error("cannot open the model log %s", path, exc_info=err)
        return err
