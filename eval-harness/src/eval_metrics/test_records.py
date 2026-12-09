# (C) %COMPANY%
"""Tests for records.py: finding a run's files, and reading them.

Every record here is built the way the harness writes one, so a change to
report.GradeRecord's shape fails these tests rather than silently halving
a rate.
"""

import json
import records
import tempfile
import unittest

from pathlib import Path

# CONSTS
GRADING_LOG_NAME = "grading-log.jsonl"
LEGACY_LOG_NAME = "grading-log-20261207T025111Z-case-a.jsonl"
JUDGE_LOG_NAME = "judge-log.jsonl"
# Fields of the record that no metric reads, kept so the fixture is the
# record the harness writes and not a subset of it.
FIELD_REASON = "reason"
VERDICT_REASON = "usable: the answer quote came from the answer file"
QUESTION = 3
MAX_POINTS = 15
POINTS = 7.5
REPEAT = 2
MODEL_VERSION = "test-judge-01"
TEMPERATURE = 0.3
K = 3
HEADING = "Q3 — Physical impossibility (15 pts)"
ANSWER_AT = "QUESTION_ANSWERS.md:42"
CONDITION_LABEL = "**Partial:**"
RUBRIC_QUOTE = "At least one of the two is identified"
HASH_VALUES = ("answer", "rubric", "briefing", "agents", "system", "user")
RUN_ID = "20261207T025111Z-aa11bb"
EXECUTED_AT = "2026-12-07T02:51:11Z"
ANSWER_FILE = "/runs/agent-01/QUESTION_ANSWERS.md"
ANSWERS_DIR = "/answers/case-a"
RUBRIC_ENTRIES = 7
RUBRIC_POINTS = 100
BLANK_LINE = ""
SECOND_LINE = 2


# TYPES
class RecordTest(unittest.TestCase):
    """Tests for parse_grade and parse_grades."""

    def test_reads_every_field_a_metric_needs(self) -> None:
        """A complete record parses, nested fields included."""
        grade = records.parse_grade(json.dumps(_record()))
        self.assertNotIsInstance(grade, Exception)
        self.assertEqual(grade.question, QUESTION)
        self.assertEqual(grade.points, POINTS)
        self.assertEqual(grade.band, records.BAND_PARTIAL)
        self.assertEqual(grade.condition_label, CONDITION_LABEL)
        self.assertEqual(grade.answer_at, ANSWER_AT)
        self.assertEqual(grade.hashes, HASH_VALUES)
        self.assertEqual(grade.judge.k, K)

    def test_a_missing_field_names_itself(self) -> None:
        """A record without a field a metric reads is an error, not a default."""
        record = _record()
        del record[records.FIELD_VERDICT][records.FIELD_USABLE]
        error = records.parse_grade(json.dumps(record))
        self.assertIsInstance(error, Exception)
        self.assertIn(records.FIELD_USABLE, str(error))

    def test_a_wrong_type_is_rejected(self) -> None:
        """A field of the wrong type is an error: a string question number
        would group grades under a question that doesn't exist.
        """
        record = _record()
        record[records.FIELD_QUESTION] = str(QUESTION)
        error = records.parse_grade(json.dumps(record))
        self.assertIsInstance(error, Exception)
        self.assertIn(records.FIELD_QUESTION, str(error))

    def test_a_missing_hash_is_rejected(self) -> None:
        """Input provenance compares all six hashes, so five is an error."""
        record = _record()
        del record[records.FIELD_RUN][records.FIELD_HASHES][records.FIELD_RUBRIC]
        error = records.parse_grade(json.dumps(record))
        self.assertIsInstance(error, Exception)
        self.assertIn(records.FIELD_RUBRIC, str(error))

    def test_an_integer_points_value_reads_as_a_number(self) -> None:
        """JSON writes 0.0 as 0, and both are the same score."""
        record = _record()
        record[records.FIELD_POINTS] = 0
        grade = records.parse_grade(json.dumps(record))
        self.assertNotIsInstance(grade, Exception)
        self.assertEqual(grade.points, 0.0)

    def test_blank_lines_are_skipped(self) -> None:
        """A trailing newline is not a grade."""
        text = "\n".join((json.dumps(_record()), BLANK_LINE))
        grades = records.parse_grades(Path(GRADING_LOG_NAME), text)
        self.assertNotIsInstance(grades, Exception)
        self.assertEqual(len(grades), 1)

    def test_a_bad_line_is_named_by_number(self) -> None:
        """The error says which line of which file to look at."""
        text = "\n".join((json.dumps(_record()), "not json"))
        error = records.parse_grades(Path(GRADING_LOG_NAME), text)
        self.assertIsInstance(error, Exception)
        self.assertIn(str(SECOND_LINE), str(error))
        self.assertIn(GRADING_LOG_NAME, str(error))


class FindGradingLogTest(unittest.TestCase):
    """Tests for find_grading_log, which decides what a directory holds."""

    def test_finds_the_log_by_prefix(self) -> None:
        """A legacy grading-log-{time}-{case}.jsonl is still a grading log."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / LEGACY_LOG_NAME
            path.touch()
            self.assertEqual(records.find_grading_log(Path(directory)), path)

    def test_two_logs_are_an_error(self) -> None:
        """Two runs' files in one directory: either would be the wrong run."""
        with tempfile.TemporaryDirectory() as directory:
            for name in (GRADING_LOG_NAME, LEGACY_LOG_NAME):
                (Path(directory) / name).touch()
            error = records.find_grading_log(Path(directory))
            self.assertIsInstance(error, Exception)
            self.assertIn(LEGACY_LOG_NAME, str(error))

    def test_a_judge_log_alone_is_a_run_that_never_graded(self) -> None:
        """That is void, and it is reported as that rather than as nothing."""
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / JUDGE_LOG_NAME).touch()
            error = records.find_grading_log(Path(directory))
            self.assertIsInstance(error, Exception)
            self.assertEqual(
                str(error), records.ERR_FAILED_BEFORE_GRADING.format(path=Path(directory)))

    def test_an_empty_directory_is_a_different_error(self) -> None:
        """Nothing to measure, and no run that tried: not the same finding."""
        with tempfile.TemporaryDirectory() as directory:
            error = records.find_grading_log(Path(directory))
            self.assertIsInstance(error, Exception)
            self.assertEqual(str(error), records.ERR_NO_GRADING_LOG.format(
                glob=records.GRADING_LOG_GLOB, path=Path(directory)))


class ReadRunTest(unittest.TestCase):
    """Tests for read_run and read_metadata, which touch the disk."""

    def test_reads_a_whole_directory(self) -> None:
        """One grading log and one run.json make one run."""
        with tempfile.TemporaryDirectory() as directory:
            _write_run(Path(directory))
            data = records.read_run(Path(directory))
            self.assertNotIsInstance(data, Exception)
            self.assertEqual(len(data.grades), 1)
            self.assertEqual(data.metadata.rubric_entries, RUBRIC_ENTRIES)

    def test_no_run_json_is_not_an_error(self) -> None:
        """It costs two numbers; it doesn't stop the report."""
        with tempfile.TemporaryDirectory() as directory:
            _write_log(Path(directory))
            data = records.read_run(Path(directory))
            self.assertNotIsInstance(data, Exception)
            self.assertIsNone(data.metadata)

    def test_an_unreadable_run_json_is_an_error(self) -> None:
        """A run.json that doesn't parse says something this can't read, and
        guessing past it would report the wrong expected grade count.
        """
        with tempfile.TemporaryDirectory() as directory:
            _write_log(Path(directory))
            (Path(directory) / records.METADATA_FILENAME).write_text("{", encoding=records.UTF8)
            self.assertIsInstance(records.read_run(Path(directory)), Exception)

    def test_an_empty_log_is_an_error(self) -> None:
        """A file of no grades measures nothing."""
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / GRADING_LOG_NAME).write_text(BLANK_LINE, encoding=records.UTF8)
            self.assertIsInstance(records.read_run(Path(directory)), Exception)

    def test_a_path_that_is_not_a_directory_is_an_error(self) -> None:
        """A file given where a run directory was meant."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / GRADING_LOG_NAME
            path.touch()
            self.assertIsInstance(records.read_run(path), Exception)


class JudgeSettingsTest(unittest.TestCase):
    """Tests for judge_settings."""

    def test_reads_the_settings_from_the_grades(self) -> None:
        """The settings come from the grades they produced, not from run.json,
        which deliberately holds none.
        """
        grade = records.parse_grade(json.dumps(_record()))
        settings = records.judge_settings((grade,))
        self.assertEqual(settings.k, K)
        self.assertEqual(settings.temperature, TEMPERATURE)
        self.assertEqual(settings.model_version, MODEL_VERSION)


# PRIVATE FUNCTIONS
def _record() -> dict:
    """Return one grading-log record, shaped as report.GradeRecord writes it."""
    return {
        records.FIELD_RUN: _run_fields(),
        records.FIELD_QUESTION: QUESTION,
        records.FIELD_HEADING: HEADING,
        records.FIELD_MAX_POINTS: MAX_POINTS,
        records.FIELD_REPEAT: REPEAT,
        records.FIELD_VERDICT: {records.FIELD_USABLE: True, FIELD_REASON: VERDICT_REASON},
        records.FIELD_POINTS: POINTS,
        records.FIELD_PROVISIONAL: True,
        records.FIELD_REPLY: {
            records.FIELD_RUBRIC_QUOTE: RUBRIC_QUOTE, records.FIELD_BAND: records.BAND_PARTIAL},
        records.FIELD_CONDITION: {records.FIELD_BAND_LABEL: CONDITION_LABEL},
        records.FIELD_ANSWER_CITATION: {records.FIELD_AT: ANSWER_AT},
    }


def _run_fields() -> dict:
    """Return the run block every grade of one run carries."""
    return {
        records.FIELD_RUN_ID: RUN_ID,
        records.FIELD_ANSWER_FILE: ANSWER_FILE,
        records.FIELD_JUDGE_CONFIG: {
            records.FIELD_MODEL_VERSION: MODEL_VERSION,
            records.FIELD_TEMPERATURE: TEMPERATURE,
            records.FIELD_K: K,
        },
        records.FIELD_HASHES: dict(zip(records.HASH_FIELDS, HASH_VALUES)),
    }


def _metadata() -> dict:
    """Return one run.json, shaped as run_dir.RunMetadata writes it."""
    return {
        records.FIELD_RUN_ID: RUN_ID,
        records.FIELD_EXECUTED_AT: EXECUTED_AT,
        records.FIELD_ANSWER_FILE: ANSWER_FILE,
        records.FIELD_ANSWERS_DIR: ANSWERS_DIR,
        records.FIELD_RUBRIC_ENTRIES: RUBRIC_ENTRIES,
        records.FIELD_RUBRIC_TOTAL_POINTS: RUBRIC_POINTS,
    }


def _write_log(directory: Path) -> None:
    """Write a one-grade grading log into directory."""
    path = directory / GRADING_LOG_NAME
    path.write_text(json.dumps(_record()), encoding=records.UTF8)


def _write_run(directory: Path) -> None:
    """Write a one-grade grading log and a run.json into directory."""
    _write_log(directory)
    path = directory / records.METADATA_FILENAME
    path.write_text(json.dumps(_metadata()), encoding=records.UTF8)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
