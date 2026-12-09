# (C) %COMPANY%
"""Tests for suite.py: the guards, and the labels the report's columns use.

Each guard prevents one table that would look like a measurement and not
be one, so each test says which table that is.
"""

import fixtures
import suite
import unittest

# CONSTS
SECOND_LABEL = "r2"
SECOND_RUN_DIR = "run-case-b-20261207T031802Z"
OTHER_ANSWERS_DIR = "/answers/case-b"
OTHER_ANSWER_FILE = "/runs/agent-02/QUESTION_ANSWERS.md"
TWO_REPEATS = 2
CASE_NAME = "case-a"
FIRST_CONTROL_LABEL = "nc1"


# TYPES
class OneCaseGuardTest(unittest.TestCase):
    """Two cases cannot be one suite."""

    def test_refuses_two_answers_directories(self) -> None:
        """Their questions are different questions; one table cannot hold both."""
        runs = (_run(), _run(answers_dir=OTHER_ANSWERS_DIR, answer_file=fixtures.ANSWER_FILE))
        refused = suite.check_guards(runs)
        self.assertIsInstance(refused, Exception)
        self.assertIn(OTHER_ANSWERS_DIR, str(refused))

    def test_accepts_one_case(self) -> None:
        """Two runs of one case, each on its own answer file."""
        self.assertIsNone(suite.check_guards((_run(), _run(answer_file=fixtures.ANSWER_FILE))))


class OneDesignGuardTest(unittest.TestCase):
    """A K=1 run and a K=3 run answer different questions."""

    def test_refuses_two_repeat_counts(self) -> None:
        """Averaging them would hide which run was repeated."""
        runs = (_run(), _run(k=TWO_REPEATS, answer_file=fixtures.ANSWER_FILE))
        refused = suite.check_guards(runs)
        self.assertIsInstance(refused, Exception)
        self.assertIn(str(TWO_REPEATS), str(refused))


class DistinctAnswersGuardTest(unittest.TestCase):
    """Grading one answer file twice measures the judge, not the agent."""

    def test_refuses_the_same_answer_file_twice(self) -> None:
        """The spread between the runs would be judge variance reported as
        agent inconsistency. The refusal says how to run that test properly.
        """
        runs = (_run(answer_file=fixtures.ANSWER_FILE), _run(answer_file=fixtures.ANSWER_FILE))
        refused = suite.check_guards(runs)
        self.assertIsInstance(refused, Exception)
        self.assertIn(fixtures.ANSWER_FILE, str(refused))


class WithoutMetadataTest(unittest.TestCase):
    """What the guards can and can't check without run.json."""

    def test_a_run_without_run_json_is_not_guarded_on_its_case(self) -> None:
        """Nothing in it says which case it is, so it is not refused for it."""
        runs = (fixtures.run_without_metadata(), _run())
        self.assertIsNone(suite.check_guards(runs))

    def test_the_case_falls_back_to_the_directory_name(self) -> None:
        """The harness names a run directory after the case, so the name is
        the next best source.
        """
        self.assertEqual(
            suite.case_name(fixtures.run_without_metadata()), fixtures.RUN_DIR_NAME)

    def test_the_case_comes_from_the_answers_directory(self) -> None:
        """Which is what the run actually graded against."""
        self.assertEqual(suite.case_name(_run()), CASE_NAME)


class LabelTest(unittest.TestCase):
    """Tests for the labels the report's columns are read by."""

    def test_runs_and_controls_are_labelled_apart(self) -> None:
        """A control is never one of the runs, and never one of the columns."""
        self.assertEqual(suite.RUN_LABEL_FORMAT.format(number=1), fixtures.FIRST_LABEL)
        self.assertEqual(suite.CONTROL_LABEL_FORMAT.format(number=1), FIRST_CONTROL_LABEL)

    def test_reports_how_many_times_each_question_was_graded(self) -> None:
        """Read from the grades, where the judge's settings are recorded."""
        self.assertEqual(suite.run_k(_run(k=TWO_REPEATS)), TWO_REPEATS)


# PRIVATE FUNCTIONS
def _run(
    answers_dir: str = fixtures.ANSWERS_DIR,
    answer_file: str = OTHER_ANSWER_FILE,
    k: int = 1,
) -> object:
    """Return one run, by default of case A on its own answer file.

    The default answer file differs from fixtures' own, so two calls make
    two runs that pass the distinct-answers guard.
    """
    return fixtures.run(
        grades=(fixtures.grade(settings=fixtures.judge(k=k)),),
        label=SECOND_LABEL,
        run_metadata=fixtures.metadata(answers_dir=answers_dir, answer_file=answer_file),
        name=SECOND_RUN_DIR,
    )


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
