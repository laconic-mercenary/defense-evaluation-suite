# (C) %COMPANY%
"""A run's own directory: where everything one grading run produces lands.

One directory per grading run, named run-{slug}-{time}, holding the three
JSON Lines files, a copy of the answer file that was graded, and run.json
describing how the run was invoked. The time is in the directory name, so
the files inside it need no timestamp of their own.

Creation fails rather than reuses: two runs writing into one directory
would interleave their grades and their logs, and the result could not be
attributed to either. A run that dies early still leaves its directory and
its judge log, which is how a failed grading run is told from one that was
never started.

The directory holds answer keys (the rubric conditions quoted in grades,
the prompts in the model log): protect it like forensic-agent-answers/.
Even the directory name states a case, so runs/ is gitignored.
"""

import config
import files
import json
import logging
import re

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
RUNS_DIR = config.EVAL_HARNESS_DIR / "runs"
DIR_NAME_FORMAT = "run-{slug}-{time}"
# Matches main.RUN_ID_TIME_FORMAT, so the directory name shares its time with
# the run_id recorded in every grade: one grep ties the two together.
DIR_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
# A slug becomes part of a directory name, so it is restricted rather than
# trusted: answers_dir comes from the command line.
SLUG_ALLOWED = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]*\Z")
SLUG_UNKNOWN = "unknown-case"
METADATA_FILENAME = "run.json"
ANSWER_FILENAME = "QUESTION_ANSWERS.md"
METADATA_INDENT = 2


# TYPES
@dataclass(frozen=True)
class RunMetadata:
    """How one grading run was invoked, written to run.json.

    Never holds the judge's HTTP headers: command is the argument list,
    which cannot carry them, and no field is added that could. The judge's
    settings are not here either -- every grade already records them, tied
    to the grades they produced.

    rubric_entries and rubric_total_points are what the run expected to
    grade, so a short grading log can be told from a short rubric without
    reading the rubric itself.
    """

    run_id: str
    executed_at: str
    command: tuple[str, ...]
    answer_file: str
    answers_dir: str
    rubric_entries: int
    rubric_total_points: int


# PUBLIC FUNCTIONS
def case_slug(answers_dir: str) -> str:
    """Return the case slug for answers_dir: its directory name if that is a
    plain, filename-safe name, else SLUG_UNKNOWN.

    The slug only names the directory. An unusable one is replaced rather
    than returned as an error: losing the run's directory name is not worth
    failing a grading run over. create reports the fallback once there is a
    log file to report it in.
    """
    LOGGER.debug("case_slug(%s)", answers_dir)
    name = Path(answers_dir).name
    if not SLUG_ALLOWED.fullmatch(name):
        return SLUG_UNKNOWN
    return name


def dir_name(answers_dir: str, started_at: datetime) -> str:
    """Return the directory name for a run: run-{slug}-{utc time}."""
    LOGGER.debug("dir_name(%s)", answers_dir)
    return DIR_NAME_FORMAT.format(
        slug=case_slug(answers_dir),
        time=started_at.astimezone(timezone.utc).strftime(DIR_TIME_FORMAT),
    )


def create(answers_dir: str, started_at: datetime, runs_dir: Path = RUNS_DIR) -> Path | Exception:
    """Create this run's directory and return its path, or the error.

    Fails if the directory already exists: a second run in the same second
    on the same case would otherwise write its grades and logs in beside
    the first run's, and neither set could be attributed.
    """
    LOGGER.debug("create(%s)", answers_dir)
    path = runs_dir / dir_name(answers_dir, started_at)
    try:
        path.mkdir(parents=True, exist_ok=False)
    except OSError as err:
        LOGGER.error("cannot create the run directory %s", path, exc_info=err)
        return err
    return path


def write_metadata(run_dir: Path, metadata: RunMetadata) -> Path | Exception:
    """Write metadata to run.json in run_dir and return its path, or the error."""
    LOGGER.debug("write_metadata(%s)", run_dir)
    path = run_dir / METADATA_FILENAME
    text = json.dumps(asdict(metadata), ensure_ascii=False, indent=METADATA_INDENT)
    written = files.write_bytes(str(path), text.encode(files.UTF8))
    if isinstance(written, Exception):
        LOGGER.error("cannot write the run metadata %s", path)
        return written
    LOGGER.info("run metadata: %s", path)
    return path


def write_answer_copy(run_dir: Path, answer_text: str) -> Path | Exception:
    """Write the graded answer text to QUESTION_ANSWERS.md in run_dir and
    return its path, or the error.

    A copy, not a link: a link stays writable through the original name, so
    the archived answers could change after they were graded. What is
    written is the text the run read and hashed, so the copy matches the
    answer_file hash on every grade in this directory.
    """
    LOGGER.debug("write_answer_copy(%s, %d chars)", run_dir, len(answer_text))
    path = run_dir / ANSWER_FILENAME
    written = files.write_bytes(str(path), answer_text.encode(files.UTF8))
    if isinstance(written, Exception):
        LOGGER.error("cannot write the answer file copy %s", path)
        return written
    LOGGER.info("answer file copy: %s", path)
    return path
