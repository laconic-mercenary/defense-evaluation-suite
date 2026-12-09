# (C) %COMPANY%
"""Reading one run directory: its grading log, and run.json if it is there.

A run directory is external data -- it is copied, archived and read back
long after the run -- so every field a metric reads is validated here and
nowhere else. A record that doesn't parse ends the report instead of being
skipped: a rate computed over an unknown subset of the grades reads like a
measurement and isn't one.

The field names below are the whole contract between this utility and the
harness that wrote the files. They are spelled out once, so a change to the
harness's record shape breaks in one place. Nothing here imports the
harness: the utility runs wherever a directory can be copied to, with no
configuration and no .env.
"""

import json
import logging

from dataclasses import dataclass
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
# Matched by prefix rather than by name, which accepts the legacy
# grading-log-{time}-{case}.jsonl from before one-directory-per-run.
GRADING_LOG_GLOB = "grading-log*"
JUDGE_LOG_GLOB = "judge-log*"
METADATA_FILENAME = "run.json"
UTF8 = "utf-8"
ONE_FILE = 1
FIRST_LINE = 1
# The grade record's fields, as report.GradeRecord writes them.
FIELD_RUN = "run"
FIELD_QUESTION = "question"
FIELD_HEADING = "heading"
FIELD_MAX_POINTS = "max_points"
FIELD_REPEAT = "repeat"
FIELD_POINTS = "points"
FIELD_PROVISIONAL = "provisional"
FIELD_VERDICT = "verdict"
FIELD_USABLE = "usable"
FIELD_REPLY = "reply"
FIELD_BAND = "band"
FIELD_RUBRIC_QUOTE = "rubric_quote"
FIELD_CONDITION = "condition"
FIELD_BAND_LABEL = "band_label"
FIELD_ANSWER_CITATION = "answer_citation"
FIELD_AT = "at"
FIELD_JUDGE_CONFIG = "judge_config"
FIELD_MODEL_VERSION = "model_version"
FIELD_TEMPERATURE = "temperature"
FIELD_K = "k"
FIELD_HASHES = "hashes"
# run.json's fields, as run_dir.RunMetadata writes them.
FIELD_RUN_ID = "run_id"
FIELD_EXECUTED_AT = "executed_at"
FIELD_ANSWER_FILE = "answer_file"
FIELD_ANSWERS_DIR = "answers_dir"
FIELD_RUBRIC_ENTRIES = "rubric_entries"
FIELD_RUBRIC_TOTAL_POINTS = "rubric_total_points"
# The six hashed inputs, in the order report.Hashes holds them.
FIELD_RUBRIC = "rubric"
FIELD_BRIEFING = "briefing"
FIELD_GRADER_AGENTS = "grader_agents"
FIELD_SYSTEM_PROMPT = "system_prompt"
FIELD_USER_PROMPT = "user_prompt"
HASH_FIELDS = (
    FIELD_ANSWER_FILE, FIELD_RUBRIC, FIELD_BRIEFING,
    FIELD_GRADER_AGENTS, FIELD_SYSTEM_PROMPT, FIELD_USER_PROMPT,
)
# Grade's own names where they differ from the record's nesting.
KEY_CONDITION_LABEL = "condition_label"
KEY_ANSWER_AT = "answer_at"
# What a value must be. A tuple, because JSON writes 0.0 as 0 and both are
# the same number here.
KIND_STR = (str,)
KIND_INT = (int,)
KIND_BOOL = (bool,)
KIND_NUMBER = (int, float)
# Where each value is in the record: (name, key path, allowed types).
GRADE_FIELDS = (
    (FIELD_QUESTION, (FIELD_QUESTION,), KIND_INT),
    (FIELD_HEADING, (FIELD_HEADING,), KIND_STR),
    (FIELD_MAX_POINTS, (FIELD_MAX_POINTS,), KIND_INT),
    (FIELD_REPEAT, (FIELD_REPEAT,), KIND_INT),
    (FIELD_POINTS, (FIELD_POINTS,), KIND_NUMBER),
    (FIELD_PROVISIONAL, (FIELD_PROVISIONAL,), KIND_BOOL),
    (FIELD_USABLE, (FIELD_VERDICT, FIELD_USABLE), KIND_BOOL),
    (FIELD_BAND, (FIELD_REPLY, FIELD_BAND), KIND_STR),
    (FIELD_RUBRIC_QUOTE, (FIELD_REPLY, FIELD_RUBRIC_QUOTE), KIND_STR),
    (KEY_CONDITION_LABEL, (FIELD_CONDITION, FIELD_BAND_LABEL), KIND_STR),
    (KEY_ANSWER_AT, (FIELD_ANSWER_CITATION, FIELD_AT), KIND_STR),
)
JUDGE_FIELDS = (
    (FIELD_MODEL_VERSION, (FIELD_RUN, FIELD_JUDGE_CONFIG, FIELD_MODEL_VERSION), KIND_STR),
    (FIELD_TEMPERATURE, (FIELD_RUN, FIELD_JUDGE_CONFIG, FIELD_TEMPERATURE), KIND_NUMBER),
    (FIELD_K, (FIELD_RUN, FIELD_JUDGE_CONFIG, FIELD_K), KIND_INT),
)
METADATA_FIELDS = (
    (FIELD_RUN_ID, (FIELD_RUN_ID,), KIND_STR),
    (FIELD_EXECUTED_AT, (FIELD_EXECUTED_AT,), KIND_STR),
    (FIELD_ANSWER_FILE, (FIELD_ANSWER_FILE,), KIND_STR),
    (FIELD_ANSWERS_DIR, (FIELD_ANSWERS_DIR,), KIND_STR),
    (FIELD_RUBRIC_ENTRIES, (FIELD_RUBRIC_ENTRIES,), KIND_INT),
    (FIELD_RUBRIC_TOTAL_POINTS, (FIELD_RUBRIC_TOTAL_POINTS,), KIND_INT),
)
# The harness's own sentinels, copied because the grading log is the only
# thing shared between the two programs. Each must stay equal to the
# constant named beside it.
NO_ANSWER_GIVEN = "none: the agent gave no answer to this question"      # report.NO_ANSWER_GIVEN
NO_RUBRIC_CONDITION = "none: no band's conditions were met"              # report.NO_RUBRIC_CONDITION
ZERO_DEFAULT = "Zero - default"                                          # reply.ZERO_DEFAULT
BAND_FULL = "full"                                                       # reply.BAND_FULL
BAND_PARTIAL = "partial"                                                 # reply.BAND_PARTIAL
BAND_ZERO = "zero"                                                       # reply.BAND_ZERO
FIELD_PATH_JOINER = "."
NAME_JOINER = ", "
ERR_NOT_A_DIRECTORY = "not a directory: {path}"
ERR_NO_GRADING_LOG = "no grading log ({glob}) in {path}"
ERR_FAILED_BEFORE_GRADING = "the run failed before it graded anything (a judge log, no grading log): {path}"
ERR_MANY_GRADING_LOGS = "more than one grading log in {path}: {names}"
ERR_EMPTY_GRADING_LOG = "the grading log holds no grades: {path}"
ERR_LINE = "{path} line {number}: {problem}"
ERR_NOT_AN_OBJECT = "not a JSON object"
ERR_MISSING_FIELD = "no field {field}"
ERR_WRONG_TYPE = "field {field} is not {kinds}"


# TYPES
@dataclass(frozen=True)
class JudgeSettings:
    """The judge's settings, as every grade in a run records them.

    Read from the grades, not from run.json, which deliberately holds no
    judge settings: these belong to the grades they produced.
    """

    model_version: str
    temperature: float
    k: int


@dataclass(frozen=True)
class Grade:
    """One grade: one question, one repeat. The fields the metrics read.

    points means nothing unless usable, so anything summing points filters
    on usable first. An unusable grade is a judge failure, never an agent
    one.
    """

    question: int
    heading: str
    max_points: int
    repeat: int
    points: float
    provisional: bool
    usable: bool
    band: str
    rubric_quote: str
    condition_label: str
    answer_at: str
    judge: JudgeSettings
    hashes: tuple[str, ...]


@dataclass(frozen=True)
class Metadata:
    """run.json: how the grading run was invoked, and what it expected to grade."""

    run_id: str
    executed_at: str
    answer_file: str
    answers_dir: str
    rubric_entries: int
    rubric_total_points: int


@dataclass(frozen=True)
class RunData:
    """One run directory, read. metadata is None when it holds no run.json,
    which costs two numbers and is not an error: a directory from before
    run.json existed still reports.
    """

    directory: Path
    grades: tuple[Grade, ...]
    metadata: Metadata | None


# PUBLIC FUNCTIONS
def read_run(directory: Path) -> RunData | Exception:
    """Return everything the metrics read from directory, or the first error."""
    LOGGER.debug("read_run(%s)", directory)
    if not directory.is_dir():
        LOGGER.error("cannot read the run directory %s", directory)
        return ValueError(ERR_NOT_A_DIRECTORY.format(path=directory))
    grades = read_grades(directory)
    if isinstance(grades, Exception):
        LOGGER.error("cannot read the run directory %s", directory)
        return grades
    metadata = read_metadata(directory)
    if isinstance(metadata, Exception):
        LOGGER.error("cannot read the run directory %s", directory)
        return metadata
    return RunData(directory=directory, grades=grades, metadata=metadata)


def find_grading_log(directory: Path) -> Path | Exception:
    """Return the one grading log in directory, or the error.

    Two matches is an error, not a choice: two runs' files were moved into
    one directory, and either one would report the wrong run's results. No
    match where a judge log exists is a run that died before grading, which
    is reported as that rather than as a directory with nothing in it.
    """
    LOGGER.debug("find_grading_log(%s)", directory)
    found = sorted(directory.glob(GRADING_LOG_GLOB))
    if len(found) > ONE_FILE:
        names = NAME_JOINER.join(path.name for path in found)
        return ValueError(ERR_MANY_GRADING_LOGS.format(path=directory, names=names))
    if not found:
        return _missing_grading_log(directory)
    return found[0]


def read_grades(directory: Path) -> tuple[Grade, ...] | Exception:
    """Return every grade in directory's grading log, in file order, or the
    first error. An empty log is an error: there is nothing to measure.
    """
    LOGGER.debug("read_grades(%s)", directory)
    path = find_grading_log(directory)
    if isinstance(path, Exception):
        return path
    text = read_text(path)
    if isinstance(text, Exception):
        return text
    grades = parse_grades(path, text)
    if isinstance(grades, Exception):
        return grades
    if not grades:
        return ValueError(ERR_EMPTY_GRADING_LOG.format(path=path))
    return grades


def read_metadata(directory: Path) -> Metadata | None | Exception:
    """Return directory's run.json, None if it has none, or the error if it
    has one that doesn't parse.

    Absent and unreadable are different: the first costs two numbers, the
    second means the file says something this utility can't read, and
    guessing past it would report the wrong expected grade count.
    """
    LOGGER.debug("read_metadata(%s)", directory)
    path = directory / METADATA_FILENAME
    if not path.is_file():
        LOGGER.warning("no %s in %s: some numbers cannot be reported", METADATA_FILENAME, directory)
        return None
    text = read_text(path)
    if isinstance(text, Exception):
        return text
    return parse_metadata(path, text)


def parse_grades(path: Path, text: str) -> tuple[Grade, ...] | Exception:
    """Return text's non-blank lines parsed as grades, or the first error,
    naming the line it was on.
    """
    LOGGER.debug("parse_grades(%s, %d chars)", path, len(text))
    grades = []
    for number, line in enumerate(text.splitlines(), start=FIRST_LINE):
        if not line.strip():
            continue
        grade = parse_grade(line)
        if isinstance(grade, Exception):
            LOGGER.error("cannot parse %s line %d", path, number)
            return ValueError(ERR_LINE.format(path=path, number=number, problem=grade))
        grades.append(grade)
    return tuple(grades)


def parse_grade(line: str) -> Grade | Exception:
    """Return one grading-log line as a Grade, or the error."""
    record = parse_object(line)
    if isinstance(record, Exception):
        return record
    values = read_fields(record, GRADE_FIELDS)
    if isinstance(values, Exception):
        return values
    judge = read_fields(record, JUDGE_FIELDS)
    if isinstance(judge, Exception):
        return judge
    hashes = _hashes(record)
    if isinstance(hashes, Exception):
        return hashes
    values[FIELD_POINTS] = float(values[FIELD_POINTS])
    judge[FIELD_TEMPERATURE] = float(judge[FIELD_TEMPERATURE])
    return Grade(**values, judge=JudgeSettings(**judge), hashes=hashes)


def parse_metadata(path: Path, text: str) -> Metadata | Exception:
    """Return text as run.json's metadata, or the error."""
    LOGGER.debug("parse_metadata(%s, %d chars)", path, len(text))
    record = parse_object(text)
    if isinstance(record, Exception):
        LOGGER.error("cannot parse %s", path)
        return record
    values = read_fields(record, METADATA_FIELDS)
    if isinstance(values, Exception):
        LOGGER.error("cannot parse %s", path)
        return values
    return Metadata(**values)


def parse_object(text: str) -> dict | Exception:
    """Return text parsed as a JSON object, or the error."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as err:
        return err
    if not isinstance(value, dict):
        return ValueError(ERR_NOT_AN_OBJECT)
    return value


def read_fields(record: dict, spec: tuple) -> dict | Exception:
    """Return the values spec names, keyed by their field names, or the first
    error. spec entries are (name, key path, allowed types).
    """
    values = {}
    for name, path, kinds in spec:
        value = read_at(record, path, kinds)
        if isinstance(value, Exception):
            return value
        values[name] = value
    return values


def read_at(record: dict, path: tuple[str, ...], kinds: tuple[type, ...]) -> object | Exception:
    """Return the value at path in record if it is one of kinds, or the error."""
    value = record
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return KeyError(ERR_MISSING_FIELD.format(field=_field_name(path)))
        value = value[key]
    if not isinstance(value, kinds):
        names = NAME_JOINER.join(kind.__name__ for kind in kinds)
        return TypeError(ERR_WRONG_TYPE.format(field=_field_name(path), kinds=names))
    return value


def read_text(path: Path) -> str | Exception:
    """Return the file at path decoded as UTF-8, or the error."""
    LOGGER.debug("read_text(%s)", path)
    try:
        return path.read_text(encoding=UTF8)
    except (OSError, UnicodeDecodeError) as err:
        LOGGER.error("cannot read %s", path, exc_info=err)
        return err


def judge_settings(grades: tuple[Grade, ...]) -> JudgeSettings:
    """Return the judge settings a run's grades were produced under.

    Taken from the first grade. Whether every grade agrees is Input
    provenance's question, over the hashes; the settings themselves cannot
    change inside a run, which is built once before any call.
    """
    LOGGER.debug("judge_settings(%d grades)", len(grades))
    return grades[0].judge


# PRIVATE FUNCTIONS
def _missing_grading_log(directory: Path) -> Exception:
    """Return the error for a directory with no grading log, saying which
    kind of nothing it is: a run that failed before grading, or a directory
    that holds no run.
    """
    if sorted(directory.glob(JUDGE_LOG_GLOB)):
        return ValueError(ERR_FAILED_BEFORE_GRADING.format(path=directory))
    return ValueError(ERR_NO_GRADING_LOG.format(glob=GRADING_LOG_GLOB, path=directory))


def _hashes(record: dict) -> tuple[str, ...] | Exception:
    """Return the six input hashes of one grade, in HASH_FIELDS order, or the
    error. A tuple, so two grades' provenance is compared as one value.
    """
    values = []
    for field in HASH_FIELDS:
        value = read_at(record, (FIELD_RUN, FIELD_HASHES, field), KIND_STR)
        if isinstance(value, Exception):
            return value
        values.append(value)
    return tuple(values)


def _field_name(path: tuple[str, ...]) -> str:
    """Return a key path as one dotted name, for an error message."""
    return FIELD_PATH_JOINER.join(path)
