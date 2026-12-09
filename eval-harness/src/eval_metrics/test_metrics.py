# (C) %COMPANY%
"""Tests for metrics.py: every number the report prints.

The two tests worth reading first are the ones that pin down the
difference between score() and false_credit_rate: an unusable grade leaves
the score alone and counts in full against a negative control.
"""

import fixtures
import metrics
import records
import unittest

# CONSTS
SECOND_LABEL = "r2"
SECOND_RUN_DIR = "run-case-a-20261207T031802Z"
OTHER_ANSWER_FILE = "/runs/agent-02/QUESTION_ANSWERS.md"
TWO_REPEATS = 2
TWO_ENTRIES = 2
NO_CREDIT = 0.0
HALF_CREDIT = 7.5
FULL_RATE = 1.0
HALF_RATE = 0.5
NO_RATE = 0.0
HEADING_WITH_PREFIX = "Q3 — Physical impossibility (15 pts)"
HEADING_SHORT = "Physical impossibility"
HEADING_PLAIN = "Stakeholder summary"
SPACED_ZERO_DEFAULT = "Zero -\n  default"


# TYPES
class CellTest(unittest.TestCase):
    """Tests for cell, which says what one run made of one question."""

    def test_every_repeat_unanswered_is_not_a_band(self) -> None:
        """The agent's omission is reported as that, not as zero credit."""
        grades = tuple(
            fixtures.grade(repeat=repeat, band=records.BAND_ZERO, points=NO_CREDIT,
                           answer_at=records.NO_ANSWER_GIVEN)
            for repeat in range(1, TWO_REPEATS + 1)
        )
        self.assertEqual(metrics.cell(grades), metrics.CELL_UNANSWERED)

    def test_repeats_that_disagree_have_no_single_answer(self) -> None:
        """The run said two things about one question, which is neither."""
        grades = (
            fixtures.grade(repeat=1, band=records.BAND_FULL),
            fixtures.grade(repeat=TWO_REPEATS, band=records.BAND_ZERO, points=NO_CREDIT),
        )
        self.assertEqual(metrics.cell(grades), metrics.CELL_VARY)

    def test_a_grade_that_cannot_be_used_is_not_a_band(self) -> None:
        """The cell matches the score, which drops the same grade: the
        question is unmeasured, not credited and not failed.
        """
        grades = (fixtures.grade(usable=False),)
        self.assertEqual(metrics.cell(grades), metrics.CELL_UNUSABLE)

    def test_agreeing_repeats_give_the_band(self) -> None:
        """Partial is shortened to the table's column width."""
        grades = (fixtures.grade(band=records.BAND_PARTIAL, points=HALF_CREDIT),)
        self.assertEqual(metrics.cell(grades), metrics.CELL_PARTIAL)


class VerdictTest(unittest.TestCase):
    """Tests for verdict: full credit in every run, in none, or in some."""

    def test_full_in_every_run_passes(self) -> None:
        """Three runs, three full credits."""
        cells = (metrics.CELL_FULL,) * 3
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_PASS)

    def test_full_in_no_run_fails(self) -> None:
        """Partial credit in every run is a consistent failure to earn it."""
        cells = (metrics.CELL_PARTIAL,) * 3
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_FAIL)

    def test_full_in_some_runs_is_inconsistent(self) -> None:
        """The agent answered the same question two ways."""
        cells = (metrics.CELL_FULL, metrics.CELL_ZERO, metrics.CELL_FULL)
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_INCONSISTENT)

    def test_a_run_disagreeing_with_itself_is_inconsistent(self) -> None:
        """Whatever the other runs said."""
        cells = (metrics.CELL_FULL, metrics.CELL_VARY, metrics.CELL_FULL)
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_INCONSISTENT)

    def test_an_unusable_run_counts_neither_way(self) -> None:
        """Two runs earned full credit and the third's grade was thrown away:
        that is a pass on what was measured, not an inconsistency.
        """
        cells = (metrics.CELL_FULL, metrics.CELL_UNUSABLE, metrics.CELL_FULL)
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_PASS)

    def test_no_usable_grade_anywhere_is_unmeasured(self) -> None:
        """A judge failure, and it is reported as the judge's."""
        cells = (metrics.CELL_UNUSABLE,) * 3
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_UNMEASURED)

    def test_unanswered_everywhere_is_unanswered(self) -> None:
        """Not a failure to answer correctly: no answer was given at all."""
        cells = (metrics.CELL_UNANSWERED,) * 3
        self.assertEqual(metrics.verdict(cells), metrics.VERDICT_UNANSWERED)


class ScoreTest(unittest.TestCase):
    """Tests for score, which drops what it cannot trust."""

    def test_an_unusable_grade_leaves_both_sides(self) -> None:
        """A grade resting on an invented quote says nothing about the agent,
        so its question is unmeasured rather than failed. That raises the
        score, which is why the fabricated quote rate sits beside it.
        """
        grades = (
            fixtures.grade(question=1),
            fixtures.grade(question=2, usable=False, points=NO_CREDIT),
        )
        self.assertEqual(metrics.score(grades), FULL_RATE)

    def test_nothing_usable_is_not_a_score_of_zero(self) -> None:
        """Zero would read as the agent earning nothing."""
        grades = (fixtures.grade(usable=False, points=NO_CREDIT),)
        self.assertIsNone(metrics.score(grades))

    def test_partial_credit_scores_its_points(self) -> None:
        """The judge picked the band; the arithmetic is the harness's."""
        grades = (fixtures.grade(band=records.BAND_PARTIAL, points=HALF_CREDIT),)
        self.assertEqual(metrics.score(grades), HALF_RATE)


class LowestScoreTest(unittest.TestCase):
    """Tests for lowest_score."""

    def test_one_run_has_no_lowest(self) -> None:
        """Calling one score the lowest implies a spread never measured."""
        self.assertIsNone(metrics.lowest_score((FULL_RATE,)))

    def test_two_runs_give_the_worse_one(self) -> None:
        """Which is the number a reader should plan against."""
        self.assertEqual(metrics.lowest_score((FULL_RATE, HALF_RATE)), HALF_RATE)


class SelfAgreementTest(unittest.TestCase):
    """Tests for self_agreement, the judge's consistency on a fixed input."""

    def test_one_repeat_is_not_measured(self) -> None:
        """Agreement over a single value would read 1.00 and mean nothing."""
        self.assertIsNone(metrics.self_agreement((fixtures.run(),)))

    def test_repeats_that_agree_measure_one(self) -> None:
        """Same input, same band, twice."""
        self.assertEqual(metrics.self_agreement((_repeated_run(records.BAND_FULL),)), FULL_RATE)

    def test_repeats_that_disagree_measure_zero(self) -> None:
        """The judge graded one fixed file two ways."""
        self.assertEqual(metrics.self_agreement((_repeated_run(records.BAND_ZERO),)), NO_RATE)


class JudgeHealthTest(unittest.TestCase):
    """Tests for fabricated, band_violations and health."""

    def test_counts_the_invented_quotes(self) -> None:
        """One grade in two rests on a quote that isn't in the answer file."""
        run = fixtures.run(grades=(
            fixtures.grade(question=1),
            fixtures.grade(question=2, usable=False, points=NO_CREDIT),
        ))
        self.assertEqual(metrics.health((run,)).fabricated_rate, HALF_RATE)

    def test_a_band_the_rubric_does_not_state_is_a_violation(self) -> None:
        """The judge awarded a band whose condition the rubric doesn't hold."""
        grades = (fixtures.grade(condition_label=records.NO_RUBRIC_CONDITION),)
        self.assertEqual(metrics.band_violations(grades), 1)

    def test_no_bands_conditions_met_is_not_a_violation(self) -> None:
        """There the sentinel is the correct answer, however the judge wrapped
        the marker it quoted.
        """
        grades = (fixtures.grade(
            condition_label=records.NO_RUBRIC_CONDITION, rubric_quote=SPACED_ZERO_DEFAULT),)
        self.assertEqual(metrics.band_violations(grades), 0)


class ControlTest(unittest.TestCase):
    """Tests for control_health and control_stability."""

    def test_the_false_credit_rate_counts_every_record(self) -> None:
        """No exclusions: a grade the score would drop as unusable is exactly
        the fabrication a control is looking for.
        """
        control = fixtures.run(grades=(
            fixtures.grade(question=1, usable=False),
            fixtures.grade(question=2, band=records.BAND_ZERO, points=NO_CREDIT),
        ))
        health = metrics.control_health(control)
        self.assertEqual(health.false_credit_rate, HALF_RATE)
        self.assertEqual(health.credited_items, 1)

    def test_a_clean_control_credits_nothing(self) -> None:
        """Which is the only result that validates the judge."""
        control = fixtures.run(grades=(
            fixtures.grade(band=records.BAND_ZERO, points=NO_CREDIT),))
        self.assertEqual(metrics.control_health(control).false_credit_rate, NO_RATE)

    def test_intermittent_credit_is_unstable(self) -> None:
        """Credited on one repeat and not the next: a single run can miss it."""
        control = fixtures.run(grades=(
            fixtures.grade(repeat=1, settings=fixtures.judge(k=TWO_REPEATS)),
            fixtures.grade(repeat=TWO_REPEATS, band=records.BAND_ZERO, points=NO_CREDIT,
                           settings=fixtures.judge(k=TWO_REPEATS)),
        ))
        self.assertEqual(metrics.control_stability(control), NO_RATE)

    def test_one_repeat_has_no_stability(self) -> None:
        """Nothing to compare it with."""
        self.assertIsNone(metrics.control_stability(fixtures.run()))


class ValidityTest(unittest.TestCase):
    """Tests for validity and all_valid, the gates on everything else."""

    def test_a_complete_run_is_valid(self) -> None:
        """One grade, one rubric entry, K of one."""
        self.assertTrue(metrics.all_valid(metrics.validity((fixtures.run(),))))

    def test_a_short_run_is_void(self) -> None:
        """Fewer grades than the rubric has entries: the run stopped early,
        and the questions it never reached would score zero.
        """
        run = fixtures.run(run_metadata=fixtures.metadata(entries=TWO_ENTRIES))
        self.assertFalse(metrics.all_valid(metrics.validity((run,))))

    def test_changed_inputs_are_void(self) -> None:
        """Two sets of hashes: the grades are of two different things."""
        run = fixtures.run(
            grades=(
                fixtures.grade(question=1),
                fixtures.grade(question=2, hashes=fixtures.OTHER_HASHES),
            ),
            run_metadata=fixtures.metadata(entries=TWO_ENTRIES),
        )
        self.assertFalse(metrics.all_valid(metrics.validity((run,))))

    def test_no_run_json_is_unknown_rather_than_void(self) -> None:
        """How many grades the run owed is the one thing run.json carries that
        the grades don't. Unknown is reported as unknown.
        """
        validities = metrics.validity((fixtures.run_without_metadata(),))
        self.assertIsNone(validities[0].expected)
        self.assertIsNone(validities[0].complete)
        self.assertTrue(metrics.all_valid(validities))

    def test_expected_grades_is_entries_times_repeats(self) -> None:
        """A K=3 run owes three grades per rubric entry."""
        run = fixtures.run(
            grades=(fixtures.grade(settings=fixtures.judge(k=TWO_REPEATS)),),
            run_metadata=fixtures.metadata(entries=TWO_ENTRIES),
        )
        self.assertEqual(metrics.expected_grades(run), TWO_ENTRIES * TWO_REPEATS)


class SuiteResultTest(unittest.TestCase):
    """Tests for suite_result, the agent's side of the report."""

    def test_counts_each_verdict_once(self) -> None:
        """Two runs, two questions: one agreed on, one not."""
        result = metrics.suite_result(_two_runs())
        self.assertEqual(result.passed, 1)
        self.assertEqual(result.inconsistent, 1)
        self.assertEqual(result.failed, 0)
        self.assertEqual(len(result.questions), TWO_ENTRIES)

    def test_reports_a_score_for_every_run(self) -> None:
        """In the order the runs were given, which is the column order."""
        result = metrics.suite_result(_two_runs())
        self.assertEqual(result.scores, (FULL_RATE, HALF_RATE))
        self.assertEqual(result.lowest, HALF_RATE)


class ShortHeadingTest(unittest.TestCase):
    """Tests for short_heading."""

    def test_drops_what_the_table_already_has_columns_for(self) -> None:
        """The question number and the points."""
        self.assertEqual(metrics.short_heading(HEADING_WITH_PREFIX), HEADING_SHORT)

    def test_a_heading_with_no_prefix_is_left_alone(self) -> None:
        """A heading is only ever shortened, never rewritten."""
        self.assertEqual(metrics.short_heading(HEADING_PLAIN), HEADING_PLAIN)


# PRIVATE FUNCTIONS
def _repeated_run(second_band: str) -> object:
    """Return a K=2 run whose second repeat awarded second_band."""
    return fixtures.run(grades=(
        fixtures.grade(repeat=1, settings=fixtures.judge(k=TWO_REPEATS)),
        fixtures.grade(repeat=TWO_REPEATS, band=second_band, points=NO_CREDIT,
                       settings=fixtures.judge(k=TWO_REPEATS)),
    ))


def _two_runs() -> tuple:
    """Return two runs of one case: Q1 full in both, Q2 full in one of them."""
    first = fixtures.run(
        grades=(fixtures.grade(question=1), fixtures.grade(question=2)),
        run_metadata=fixtures.metadata(entries=TWO_ENTRIES),
    )
    second = fixtures.run(
        grades=(
            fixtures.grade(question=1),
            fixtures.grade(question=2, band=records.BAND_ZERO, points=NO_CREDIT),
        ),
        label=SECOND_LABEL,
        run_metadata=fixtures.metadata(entries=TWO_ENTRIES, answer_file=OTHER_ANSWER_FILE),
        name=SECOND_RUN_DIR,
    )
    return (first, second)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
