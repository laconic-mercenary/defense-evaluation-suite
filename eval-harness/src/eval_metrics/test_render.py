# (C) %COMPANY%
"""Tests for render.py: what the report says, and that its columns line up.

A column that doesn't line up with its header makes every cell under it
the wrong run's result, so the alignment is tested rather than eyeballed.
"""

import fixtures
import metrics
import records
import render
import unittest

# CONSTS
CELL_RIGHT_EDGE = render.CASES_PREFIX_WIDTH + render.CELL_WIDTH
HEADER_LINE = 1
FIRST_ROW_LINE = 2
SECOND_LABEL = "r2"
SECOND_RUN_DIR = "run-case-a-20261207T031802Z"
OTHER_ANSWER_FILE = "/runs/agent-02/QUESTION_ANSWERS.md"
TWO_ENTRIES = 2
NO_CREDIT = 0.0


# TYPES
class CasesSectionTest(unittest.TestCase):
    """Tests for the per-question table."""

    def test_the_header_lines_up_with_the_cells(self) -> None:
        """The first run's label ends where the first run's cell ends."""
        lines = render.cases_section((fixtures.run(),))
        header, row = lines[HEADER_LINE], lines[FIRST_ROW_LINE]
        self.assertTrue(header[:CELL_RIGHT_EDGE].rstrip().endswith(fixtures.FIRST_LABEL))
        self.assertTrue(row[:CELL_RIGHT_EDGE].rstrip().endswith(metrics.CELL_FULL))

    def test_every_run_gets_a_column(self) -> None:
        """Two runs, two labels in the header."""
        lines = render.cases_section(_two_runs())
        self.assertIn(SECOND_LABEL, lines[HEADER_LINE])

    def test_a_row_carries_its_verdict(self) -> None:
        """Which is what a reader looks at first."""
        lines = render.cases_section((fixtures.run(),))
        self.assertTrue(lines[FIRST_ROW_LINE].endswith(metrics.VERDICT_PASS))


class ValiditySectionTest(unittest.TestCase):
    """Tests for the gate that stops the report."""

    def test_a_void_run_stops_before_the_judge_numbers(self) -> None:
        """An invalid run makes every number after it meaningless, so they
        are not printed at all.
        """
        run = fixtures.run(run_metadata=fixtures.metadata(entries=TWO_ENTRIES))
        report = render.report((run,), ())
        self.assertTrue(report.void)
        self.assertNotIn(render.LABEL_HEALTH, report.lines)
        self.assertIn(render.SECTION_VALUE_FORMAT.format(
            label=render.LABEL_VALIDITY, value=render.VOID), report.lines)

    def test_a_void_run_says_why(self) -> None:
        """Naming the run and the two numbers that disagree."""
        run = fixtures.run(run_metadata=fixtures.metadata(entries=TWO_ENTRIES))
        report = render.report((run,), ())
        reasons = tuple(line for line in report.lines if render.LABEL_REASON in line)
        self.assertEqual(len(reasons), 1)
        self.assertIn(fixtures.FIRST_LABEL, reasons[0])

    def test_a_valid_run_reports_everything(self) -> None:
        """All five sections."""
        report = render.report((fixtures.run(),), ())
        self.assertFalse(report.void)
        for label in (render.LABEL_HEALTH, render.LABEL_RESULT):
            self.assertIn(label, report.lines)


class HealthSectionTest(unittest.TestCase):
    """Tests for the judge's own numbers."""

    def test_a_missing_control_is_printed_rather_than_left_out(self) -> None:
        """A suite reported with no control had nothing checking the judge."""
        lines = render.health_section((fixtures.run(),), ())
        self.assertIn(render.NO_CONTROL, _value_of(lines, render.LABEL_FALSE_CREDIT))

    def test_credit_on_a_control_is_called_out(self) -> None:
        """Any credit where none can be earned puts every score in doubt, so
        the rate alone is not left to be noticed.
        """
        lines = render.health_section((fixtures.run(),), (fixtures.run(),))
        self.assertIn(render.WARNING_FALSE_CREDIT, lines)

    def test_a_clean_control_raises_no_warning(self) -> None:
        """Which is the expected result."""
        control = fixtures.run(grades=(
            fixtures.grade(band=records.BAND_ZERO, points=NO_CREDIT),))
        lines = render.health_section((fixtures.run(),), (control,))
        self.assertNotIn(render.WARNING_FALSE_CREDIT, lines)

    def test_one_repeat_is_not_reported_as_agreement(self) -> None:
        """1.00 over a single value looks like a measurement and isn't one."""
        lines = render.health_section((fixtures.run(),), ())
        self.assertEqual(
            _value_of(lines, render.LABEL_SELF_AGREEMENT), render.NOT_MEASURED_ONE_REPEAT)


class SuiteSectionTest(unittest.TestCase):
    """Tests for the header, and for what is missing without run.json."""

    def test_one_run_says_consistency_was_not_measured(self) -> None:
        """Rather than leaving a reader to infer it from one column."""
        lines = render.suite_section((fixtures.run(),))
        self.assertTrue(any(render.NOTE_ONE_RUN in line for line in lines))

    def test_several_runs_drop_the_note(self) -> None:
        """There is a spread to report."""
        lines = render.suite_section(_two_runs())
        self.assertFalse(any(render.NOTE_ONE_RUN in line for line in lines))

    def test_the_run_map_ties_a_column_to_an_answer_file(self) -> None:
        """Without it the columns trace back to nothing."""
        lines = render.suite_section((fixtures.run(),))
        self.assertTrue(any(fixtures.ANSWER_FILE in line for line in lines))

    def test_no_run_json_says_what_is_missing(self) -> None:
        """The rubric's size is the one thing only run.json holds."""
        lines = render.suite_section((fixtures.run_without_metadata(),))
        self.assertTrue(any(render.NOT_AVAILABLE in line for line in lines))
        self.assertTrue(any(render.UNKNOWN_ANSWER_FILE in line for line in lines))


class ResultSectionTest(unittest.TestCase):
    """Tests for the agent's results."""

    def test_the_unanswered_share_needs_the_rubrics_own_count(self) -> None:
        """A question the run never reached is still unanswered, so the
        denominator is the rubric's, not the number of questions graded.
        """
        lines = render.result_section((fixtures.run_without_metadata(),))
        self.assertIn(
            render.VALUE_UNANSWERED_GRADED_FORMAT.format(count=0, graded=1),
            _value_of(lines, render.LABEL_UNANSWERED))

    def test_one_run_has_no_lowest_score(self) -> None:
        """One score is already printed on the line above it."""
        lines = render.result_section((fixtures.run(),))
        self.assertEqual(_value_of(lines, render.LABEL_LOWEST), render.NOT_MEASURED_ONE_RUN)

    def test_every_score_is_labelled_by_its_column(self) -> None:
        """So a score can be traced to the run that earned it."""
        value = _value_of(render.result_section(_two_runs()), render.LABEL_SCORE)
        self.assertIn(fixtures.FIRST_LABEL, value)
        self.assertIn(SECOND_LABEL, value)


class ControlSectionTest(unittest.TestCase):
    """Tests for a negative control's own section."""

    def test_reports_credited_items_and_the_rate(self) -> None:
        """Both should be zero; the section exists to show that they are."""
        control = fixtures.run(grades=(
            fixtures.grade(band=records.BAND_ZERO, points=NO_CREDIT),))
        lines = render.control_section(control)
        self.assertIn(fixtures.RUN_DIR_NAME, lines[HEADER_LINE])
        self.assertEqual(_value_of(lines, render.LABEL_CREDITED),
                         render.VALUE_CREDITED_FORMAT.format(credited=0, items=1))


# PRIVATE FUNCTIONS
def _value_of(lines: tuple[str, ...], label: str) -> str:
    """Return the value printed on the row with the given label."""
    for line in lines:
        if line.startswith(render.ROW_FORMAT.format(label=label, value=render.EMPTY)):
            return line[len(render.ROW_FORMAT.format(label=label, value=render.EMPTY)):]
    return render.EMPTY


def _two_runs() -> tuple:
    """Return two runs of one case, each on its own answer file."""
    second = fixtures.run(
        label=SECOND_LABEL,
        run_metadata=fixtures.metadata(answer_file=OTHER_ANSWER_FILE),
        name=SECOND_RUN_DIR,
    )
    return (fixtures.run(), second)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
