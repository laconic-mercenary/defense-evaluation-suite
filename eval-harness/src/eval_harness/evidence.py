# (C) %COMPANY%
"""Evidence log: every prompt sent to the model and every raw reply.

A separate logger that appends JSON Lines to one file per run, named like
that run's grading log and sitting beside it, so the two pair on sight.
Nothing here reaches the normal log (propagate is off). The file holds
answer keys (rubric entries, briefings): protect it like forensic-agent-answers/.

One file per run rather than one running file: a run's calls are what you
read when a grade looks wrong, and finding them meant seeking through every
run that came before. The pair also deletes as a unit, which matters for a
file that holds answer keys.
"""

import files
import json
import log
import logging

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
# Must differ from this module's own name ("evidence"): getLogger returns the
# same logger for the same name, so status lines would land in the file.
EVIDENCE_LOGGER = logging.getLogger("judge_evidence_calls")
EVIDENCE_PREFIX = "evidence"
EVIDENCE_FORMAT = "%(message)s"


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
def evidence_log_name(answers_dir: str, started_at: datetime) -> str:
    """Return the filename for a run's evidence log:
    evidence-{time}-{slug}.jsonl, pairing with that run's grading log.
    """
    LOGGER.debug("evidence_log_name(%s)", answers_dir)
    return log.run_file_name(EVIDENCE_PREFIX, answers_dir, started_at)


def open_evidence_log(
    answers_dir: str, started_at: datetime, logs_dir: Path = log.LOGS_DIR
) -> Path | Exception:
    """Attach this run's evidence file to the evidence logger and return its
    path, or the error.

    started_at and answers_dir are the run's, the same ones the grading log
    was named for. Calling this twice in one process keeps the first file:
    the harness grades one run per process, so a second call is a bug, not a
    new run.
    """
    LOGGER.debug("open_evidence_log(%s)", answers_dir)
    path = logs_dir / evidence_log_name(answers_dir, started_at)
    if EVIDENCE_LOGGER.handlers:
        LOGGER.warning("the evidence log is already open, keeping it and ignoring %s", path)
        return path
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding=files.UTF8)
    except OSError as err:
        LOGGER.error("cannot open the evidence log %s", path, exc_info=err)
        return err
    handler.setFormatter(logging.Formatter(EVIDENCE_FORMAT))
    EVIDENCE_LOGGER.addHandler(handler)
    EVIDENCE_LOGGER.setLevel(logging.INFO)
    EVIDENCE_LOGGER.propagate = False
    LOGGER.info("evidence log: %s", path)
    return path


def record_call(record: CallRecord) -> None:
    """Append one model call to the evidence log as a JSON line."""
    LOGGER.debug("record_call(Q%d, repeat %d)", record.question, record.repeat)
    EVIDENCE_LOGGER.info(json.dumps(asdict(record), ensure_ascii=False))
