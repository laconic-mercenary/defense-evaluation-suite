# (C) %COMPANY%
"""Builders the tests use to make grades and runs, in memory or on disk.

Not part of the utility: nothing in it imports this. Every builder takes
keyword arguments with sensible defaults, so a test states only the field
it is about.

write_run writes the record shape back out again, which is the shape
records.py reads. The two are checked against each other every time a test
reads a directory this wrote: a disagreement fails rather than hides.
"""

import json
import records
import suite

from pathlib import Path

# CONSTS
HASHES = ("answer", "rubric", "briefing", "agents", "system", "user")
OTHER_HASHES = ("CHANGED", "rubric", "briefing", "agents", "system", "user")
MODEL_VERSION = "test-judge-01"
MAX_POINTS = 15
FULL_POINTS = 15.0
HEADING_FORMAT = "Q{number} — Question {number} (15 pts)"
ANSWER_AT = "QUESTION_ANSWERS.md:12"
CONDITION_LABEL = "**Full credit:**"
RUBRIC_QUOTE = "All five sessions identified"
ANSWERS_DIR = "/answers/case-a"
ANSWER_FILE = "/runs/agent-01/QUESTION_ANSWERS.md"
RUN_ID = "20261207T025111Z-aa11bb"
EXECUTED_AT = "2026-12-07T02:51:11Z"
RUN_DIR_NAME = "run-case-a-20261207T025111Z"
FIRST_LABEL = "r1"
RUBRIC_ENTRIES = 1
RUBRIC_POINTS = 15
GRADING_LOG_NAME = "grading-log.jsonl"
JUDGE_LOG_NAME = "judge-log.jsonl"
LINE_BREAK = "\n"
VERDICT_REASON = "usable: the answer quote came from the answer file"
FIELD_REASON = "reason"


# PUBLIC FUNCTIONS
def judge(k: int = 1, temperature: float = 0.0) -> records.JudgeSettings:
    """Return judge settings with the given repeat count."""
    return records.JudgeSettings(model_version=MODEL_VERSION, temperature=temperature, k=k)


def grade(
    question: int = 1,
    repeat: int = 1,
    band: str = records.BAND_FULL,
    points: float = FULL_POINTS,
    usable: bool = True,
    provisional: bool = False,
    answer_at: str = ANSWER_AT,
    condition_label: str = CONDITION_LABEL,
    rubric_quote: str = RUBRIC_QUOTE,
    settings: records.JudgeSettings | None = None,
    hashes: tuple[str, ...] = HASHES,
) -> records.Grade:
    """Return one grade, full credit on a fifteen-point question unless told
    otherwise.
    """
    return records.Grade(
        question=question,
        heading=HEADING_FORMAT.format(number=question),
        max_points=MAX_POINTS,
        repeat=repeat,
        points=points,
        provisional=provisional,
        usable=usable,
        band=band,
        rubric_quote=rubric_quote,
        condition_label=condition_label,
        answer_at=answer_at,
        judge=judge() if settings is None else settings,
        hashes=hashes,
    )


def metadata(
    entries: int = RUBRIC_ENTRIES,
    points: int = RUBRIC_POINTS,
    answer_file: str = ANSWER_FILE,
    answers_dir: str = ANSWERS_DIR,
) -> records.Metadata:
    """Return one run.json's worth of metadata."""
    return records.Metadata(
        run_id=RUN_ID,
        executed_at=EXECUTED_AT,
        answer_file=answer_file,
        answers_dir=answers_dir,
        rubric_entries=entries,
        rubric_total_points=points,
    )


def run(
    grades: tuple[records.Grade, ...] = (),
    label: str = FIRST_LABEL,
    run_metadata: records.Metadata | None = None,
    name: str = RUN_DIR_NAME,
) -> suite.Run:
    """Return one labelled run. grades defaults to one full-credit grade, and
    run_metadata to the default metadata; for a run with none, see
    run_without_metadata.
    """
    return suite.Run(
        label=label,
        data=records.RunData(
            directory=Path(name),
            grades=(grade(),) if not grades else grades,
            metadata=metadata() if run_metadata is None else run_metadata,
        ),
    )


def record(one: records.Grade) -> dict:
    """Return one grade as the record the harness writes for it."""
    return {
        records.FIELD_RUN: _run_fields(one),
        records.FIELD_QUESTION: one.question,
        records.FIELD_HEADING: one.heading,
        records.FIELD_MAX_POINTS: one.max_points,
        records.FIELD_REPEAT: one.repeat,
        records.FIELD_VERDICT: {records.FIELD_USABLE: one.usable, FIELD_REASON: VERDICT_REASON},
        records.FIELD_POINTS: one.points,
        records.FIELD_PROVISIONAL: one.provisional,
        records.FIELD_REPLY: {
            records.FIELD_RUBRIC_QUOTE: one.rubric_quote, records.FIELD_BAND: one.band},
        records.FIELD_CONDITION: {records.FIELD_BAND_LABEL: one.condition_label},
        records.FIELD_ANSWER_CITATION: {records.FIELD_AT: one.answer_at},
    }


def write_run(
    directory: Path,
    grades: tuple[records.Grade, ...] = (),
    run_metadata: records.Metadata | None = None,
) -> None:
    """Write a run directory: a grading log, and run.json unless told not to.

    Pass run_metadata as a metadata() of your own, or None for the default.
    For a directory with no run.json, write the log with write_log.
    """
    write_log(directory, grades)
    text = json.dumps(_metadata_fields(metadata() if run_metadata is None else run_metadata))
    (directory / records.METADATA_FILENAME).write_text(text, encoding=records.UTF8)


def write_log(directory: Path, grades: tuple[records.Grade, ...] = ()) -> None:
    """Write just the grading log into directory."""
    written = (grade(),) if not grades else grades
    lines = LINE_BREAK.join(json.dumps(record(one)) for one in written)
    (directory / GRADING_LOG_NAME).write_text(lines, encoding=records.UTF8)


def run_without_metadata(
    grades: tuple[records.Grade, ...] = (),
    label: str = FIRST_LABEL,
    name: str = RUN_DIR_NAME,
) -> suite.Run:
    """Return a run whose directory holds no run.json."""
    built = run(grades=grades, label=label, name=name)
    return suite.Run(
        label=built.label,
        data=records.RunData(
            directory=built.data.directory, grades=built.data.grades, metadata=None),
    )


# PRIVATE FUNCTIONS
def _run_fields(one: records.Grade) -> dict:
    """Return the run block every grade of one run carries."""
    return {
        records.FIELD_RUN_ID: RUN_ID,
        records.FIELD_ANSWER_FILE: ANSWER_FILE,
        records.FIELD_JUDGE_CONFIG: {
            records.FIELD_MODEL_VERSION: one.judge.model_version,
            records.FIELD_TEMPERATURE: one.judge.temperature,
            records.FIELD_K: one.judge.k,
        },
        records.FIELD_HASHES: dict(zip(records.HASH_FIELDS, one.hashes)),
    }


def _metadata_fields(one: records.Metadata) -> dict:
    """Return metadata as the run.json the harness writes for it."""
    return {
        records.FIELD_RUN_ID: one.run_id,
        records.FIELD_EXECUTED_AT: one.executed_at,
        records.FIELD_ANSWER_FILE: one.answer_file,
        records.FIELD_ANSWERS_DIR: one.answers_dir,
        records.FIELD_RUBRIC_ENTRIES: one.rubric_entries,
        records.FIELD_RUBRIC_TOTAL_POINTS: one.rubric_total_points,
    }
