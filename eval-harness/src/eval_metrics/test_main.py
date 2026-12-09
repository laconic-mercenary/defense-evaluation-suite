# (C) %COMPANY%
"""Tests for main.py: the arguments, and the whole utility over real
directories.

These are the only tests that read a run directory end to end, so they are
also what checks that the record the harness writes is the record the
metrics read.
"""

import contextlib
import fixtures
import io
import main
import records
import tempfile
import unittest

from pathlib import Path

# CONSTS
FIRST_RUN_DIR = "run-case-a-20261207T025111Z"
SECOND_RUN_DIR = "run-case-a-20261207T031802Z"
CONTROL_RUN_DIR = "run-case-b-20261207T044500Z"
OTHER_ANSWER_FILE = "/runs/agent-02/QUESTION_ANSWERS.md"
OTHER_ANSWERS_DIR = "/answers/case-b"
JUDGE_LOG_NAME = "judge-log.jsonl"
TWO_ENTRIES = 2
NO_CREDIT = 0.0
NOTHING_PRINTED = ""


# TYPES
class ParseArgsTest(unittest.TestCase):
    """Tests for the command line: directories, and nothing else."""

    def test_reads_the_run_directories_in_order(self) -> None:
        """The order given is the order of the report's columns."""
        args = main.parse_args([FIRST_RUN_DIR, SECOND_RUN_DIR])
        self.assertEqual(args.run_dirs, (FIRST_RUN_DIR, SECOND_RUN_DIR))
        self.assertEqual(args.controls, ())

    def test_negative_controls_are_repeatable_and_are_not_runs(self) -> None:
        """A control is never one of the columns."""
        args = main.parse_args(
            [FIRST_RUN_DIR, main.ARG_CONTROL_SHORT, CONTROL_RUN_DIR,
             main.ARG_CONTROL_FLAG, SECOND_RUN_DIR])
        self.assertEqual(args.run_dirs, (FIRST_RUN_DIR,))
        self.assertEqual(args.controls, (CONTROL_RUN_DIR, SECOND_RUN_DIR))

    def test_at_least_one_run_directory_is_required(self) -> None:
        """There is nothing to report on otherwise."""
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                main.parse_args([])


class RunTest(unittest.TestCase):
    """Tests for the whole utility, over directories on disk."""

    def test_reports_on_one_run(self) -> None:
        """A smoke check after grading: one directory, one report."""
        with tempfile.TemporaryDirectory() as root:
            first = _make_run(Path(root), FIRST_RUN_DIR)
            error, printed = _report([str(first)])
            self.assertIsNone(error)
            self.assertIn(FIRST_RUN_DIR, printed)

    def test_reports_on_a_suite_with_a_control(self) -> None:
        """Three directories, one of them a control, and one table."""
        with tempfile.TemporaryDirectory() as root:
            first = _make_run(Path(root), FIRST_RUN_DIR)
            second = _make_run(Path(root), SECOND_RUN_DIR, answer_file=OTHER_ANSWER_FILE)
            control = _make_control(Path(root), CONTROL_RUN_DIR)
            error, printed = _report(
                [str(first), str(second), main.ARG_CONTROL_SHORT, str(control)])
            self.assertIsNone(error)
            self.assertIn(CONTROL_RUN_DIR, printed)

    def test_a_short_run_is_void_and_still_printed(self) -> None:
        """Why a run can't be measured is the finding, so it is reported
        rather than replaced by an error on stderr.
        """
        with tempfile.TemporaryDirectory() as root:
            first = _make_run(Path(root), FIRST_RUN_DIR, entries=TWO_ENTRIES)
            error, printed = _report([str(first)])
            self.assertIsInstance(error, Exception)
            self.assertIn(FIRST_RUN_DIR, printed)

    def test_a_directory_with_no_grading_log_is_refused(self) -> None:
        """A run that failed before it graded anything is not a score of zero."""
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / FIRST_RUN_DIR
            directory.mkdir()
            (directory / JUDGE_LOG_NAME).touch()
            error, printed = _report([str(directory)])
            self.assertIsInstance(error, Exception)
            self.assertEqual(printed, NOTHING_PRINTED)

    def test_two_runs_of_different_cases_are_refused(self) -> None:
        """One table cannot hold two cases, and a guard says so instead of
        printing one.
        """
        with tempfile.TemporaryDirectory() as root:
            first = _make_run(Path(root), FIRST_RUN_DIR)
            second = _make_run(
                Path(root), SECOND_RUN_DIR,
                answer_file=OTHER_ANSWER_FILE, answers_dir=OTHER_ANSWERS_DIR)
            error, _ = _report([str(first), str(second)])
            self.assertIsInstance(error, Exception)
            self.assertIn(OTHER_ANSWERS_DIR, str(error))


# PRIVATE FUNCTIONS
def _report(argv: list[str]) -> tuple[None | Exception, str]:
    """Run the utility and return what it returned and what it printed."""
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        error = main.run(argv)
    return error, captured.getvalue()


def _make_run(
    root: Path,
    name: str,
    answer_file: str = fixtures.ANSWER_FILE,
    answers_dir: str = fixtures.ANSWERS_DIR,
    entries: int = fixtures.RUBRIC_ENTRIES,
) -> Path:
    """Write a one-grade run directory under root and return its path."""
    directory = root / name
    directory.mkdir()
    fixtures.write_run(
        directory,
        run_metadata=fixtures.metadata(
            entries=entries, answer_file=answer_file, answers_dir=answers_dir),
    )
    return directory


def _make_control(root: Path, name: str) -> Path:
    """Write a run directory that credited nothing: a clean negative control."""
    directory = root / name
    directory.mkdir()
    fixtures.write_run(
        directory,
        grades=(fixtures.grade(band=records.BAND_ZERO, points=NO_CREDIT),),
        run_metadata=fixtures.metadata(answers_dir=OTHER_ANSWERS_DIR),
    )
    return directory


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
