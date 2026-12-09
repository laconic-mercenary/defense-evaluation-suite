# (C) %COMPANY%
"""The report: numbers already computed, turned into lines of text.

Every label and template the report prints is here, so the layout can be
changed without touching a metric, and a metric can be tested without
reading text. Nothing here computes anything a metric doesn't give it.

The report is in English only. There is no --lang flag -- the utility
takes nothing but directories -- and a table of counts aimed at a report
reader is not the harness's operator-facing text; a second half-translated
copy of these labels would be worse than one honest one. If a language
flag is ever wanted here, these constants are the string table it needs.
"""

import logging
import metrics
import records
import suite

from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
BLANK = ""
EMPTY = ""
VALUE_JOINER = "   "
# Metric rows: a label, padded, then its value.
ROW_FORMAT = "  {label:<54}{value}"
SECTION_VALUE_FORMAT = "{label:<56}{value}"
# The SUITE header's own, narrower rows.
SUITE_ROW_FORMAT = "  {label:<11}{value}"
RUN_MAP_FORMAT = "    {label:<4}{directory}   <-  {answer_file}"
# The test-case table. CASES_PREFIX_WIDTH is the width PREFIX_FORMAT
# produces, and the two must be changed together: it is what lines the
# header's run labels up with the cells underneath them.
PREFIX_FORMAT = "  Q{question:<4}{points:>3} pts  {heading:<{width}.{width}}"
HEADING_WIDTH = 30
CASES_PREFIX_WIDTH = 46
CELL_FORMAT = "{value:>{width}}"
CELL_WIDTH = 6
VERDICT_FORMAT = "   {verdict}"
RATE_FORMAT = "{value:.2f}"
PERCENT_FORMAT = "{value:.0f}"
FULL_PERCENT = 100
# SUITE
LINE_SUITE_FORMAT = "SUITE   {case}"
LABEL_JUDGE = "judge"
LABEL_RUBRIC = "rubric"
LABEL_RUNS = "runs"
LABEL_NOTE = "note"
VALUE_JUDGE_FORMAT = "{model}   temp {temperature}   K {k}"
VALUE_RUBRIC_FORMAT = "{entries} entries, {points} points"
NOTE_ONE_RUN = "1 run -- no spread between runs to measure"
UNKNOWN_ANSWER_FILE = "(answer file unknown: no run.json)"
# RUN VALIDITY
LABEL_VALIDITY = "RUN VALIDITY"
LABEL_GRADES_PER_RUN = "grades per run"
LABEL_PROVENANCE = "input provenance"
LABEL_REASON = "reason"
VALID = "VALID"
VOID = "VOID"
PROVENANCE_FIXED = "fixed"
PROVENANCE_CHANGED = "CHANGED"
UNKNOWN_EXPECTED = "?"
VALUE_GRADES_FORMAT = "{label} {grades} of {expected}"
VALUE_LABELLED_FORMAT = "{label} {value}"
REASON_INCOMPLETE_FORMAT = "{label} holds {grades} grades of the {expected} the run owed"
REASON_PROVENANCE_FORMAT = "{label} hashed more than one set of inputs: its grades are of two different things"
VOID_NOTE = "the rest of the report is not printed: an invalid run cannot be measured"
# JUDGE HEALTH
LABEL_HEALTH = "JUDGE HEALTH"
LABEL_FABRICATED = "fabricated quote rate"
LABEL_BAND = "band conformance"
LABEL_SELF_AGREEMENT = "self-agreement"
LABEL_FALSE_CREDIT = "false credit rate"
VALUE_FABRICATED_FORMAT = "{rate}  ({count} of {grades} grades)"
VALUE_BAND_FORMAT = "{count} violations"
VALUE_FALSE_CREDIT_FORMAT = "{rate}  ({count} of {grades} control grades)"
WARNING_FALSE_CREDIT = "  ** credit was awarded where none can be earned: every score this judge produced is in doubt"
NOT_MEASURED_ONE_REPEAT = "not measured (K=1)"
NOT_MEASURED_ONE_RUN = "not measured (1 run)"
NO_CONTROL = "no negative control provided"
NOT_AVAILABLE = "not available (no run.json)"
NOT_MEASURED_NO_USABLE = "not measured (no usable grades)"
# TEST CASES
LABEL_CASES = "TEST CASES"
LABEL_VERDICT = "verdict"
# SUITE RESULT
LABEL_RESULT = "SUITE RESULT"
LABEL_VERDICTS = "pass / inconsistent / fail / unanswered / unmeasured"
LABEL_UNANSWERED = "unanswered"
LABEL_SCORE = "score"
LABEL_LOWEST = "lowest score"
LABEL_PROVISIONAL = "provisional grades"
VALUE_VERDICTS_FORMAT = "{passed} / {inconsistent} / {failed} / {unanswered} / {unmeasured}  of {total}"
VALUE_UNANSWERED_FORMAT = "{count} of {total}  ({percent}%)"
VALUE_UNANSWERED_GRADED_FORMAT = "{count} of {graded} graded  (no run.json: the rubric's own count is unknown)"
# NEGATIVE CONTROL
LINE_CONTROL_FORMAT = "NEGATIVE CONTROL   {name}"
LABEL_CREDITED = "credited items"
LABEL_STABILITY = "stability"
VALUE_CREDITED_FORMAT = "{credited} of {items}"


# TYPES
@dataclass(frozen=True)
class Report:
    """The finished report, and whether it stopped early.

    void means a validity gate failed: the lines hold the SUITE header, the
    validity section and the reasons, and nothing after them. The caller
    prints the lines either way and exits non-zero on void.
    """

    lines: tuple[str, ...]
    void: bool


# PUBLIC FUNCTIONS
def report(runs: tuple[suite.Run, ...], controls: tuple[suite.Run, ...]) -> Report:
    """Return the whole report.

    The sections gate each other: a run that can't be measured makes the
    judge's numbers meaningless, so a void run stops the report at the
    validity section rather than printing a table that reads as a result.
    """
    LOGGER.debug("report(%d runs, %d controls)", len(runs), len(controls))
    validities = metrics.validity(runs)
    lines = suite_section(runs) + validity_section(validities)
    if not metrics.all_valid(validities):
        return Report(lines=lines + (BLANK, VOID_NOTE), void=True)
    lines += health_section(runs, controls)
    lines += cases_section(runs)
    lines += result_section(runs)
    for control in controls:
        lines += control_section(control)
    return Report(lines=lines, void=False)


def suite_section(runs: tuple[suite.Run, ...]) -> tuple[str, ...]:
    """Return the header: the case, the judge, the rubric, and which
    directory each run column came from.

    The run map is what ties a column back to a directory and to the agent
    run whose answers it graded. Without it the columns trace to nothing.
    """
    LOGGER.debug("suite_section(%d runs)", len(runs))
    judge = judge_settings(runs)
    lines = (
        LINE_SUITE_FORMAT.format(case=suite.case_name(runs[0])),
        _suite_row(LABEL_JUDGE, VALUE_JUDGE_FORMAT.format(
            model=judge.model_version, temperature=judge.temperature, k=judge.k)),
        _suite_row(LABEL_RUBRIC, _rubric_value(runs)),
        _suite_row(LABEL_RUNS, len(runs)),
    ) + tuple(_run_map(run) for run in runs)
    if len(runs) < metrics.MIN_RUNS:
        return lines + (_suite_row(LABEL_NOTE, NOTE_ONE_RUN),)
    return lines


def validity_section(validities: tuple[metrics.RunValidity, ...]) -> tuple[str, ...]:
    """Return the validity section: the two gates, per run, and a reason for
    every run that failed one.
    """
    LOGGER.debug("validity_section(%d runs)", len(validities))
    state = VALID if metrics.all_valid(validities) else VOID
    return (
        BLANK,
        SECTION_VALUE_FORMAT.format(label=LABEL_VALIDITY, value=state),
        _row(LABEL_GRADES_PER_RUN, _joined(tuple(_grades_value(one) for one in validities))),
        _row(LABEL_PROVENANCE, _joined(tuple(_provenance_value(one) for one in validities))),
    ) + tuple(_row(LABEL_REASON, reason) for reason in _reasons(validities))


def health_section(
    runs: tuple[suite.Run, ...], controls: tuple[suite.Run, ...]
) -> tuple[str, ...]:
    """Return the judge's own numbers. Printed, not gated on: the coverage
    threshold the fabricated quote rate derives from is not yet calibrated.
    """
    LOGGER.debug("health_section(%d runs, %d controls)", len(runs), len(controls))
    health = metrics.health(runs)
    lines = (
        BLANK,
        LABEL_HEALTH,
        _row(LABEL_FABRICATED, VALUE_FABRICATED_FORMAT.format(
            rate=_rate(health.fabricated_rate), count=health.fabricated, grades=health.grades)),
        _row(LABEL_BAND, VALUE_BAND_FORMAT.format(count=health.band_violations)),
        _row(LABEL_SELF_AGREEMENT, _optional_rate(health.self_agreement, NOT_MEASURED_ONE_REPEAT)),
        _row(LABEL_FALSE_CREDIT, _false_credit_value(controls)),
    )
    if _credited_grades(controls) > metrics.NO_GRADES:
        return lines + (WARNING_FALSE_CREDIT,)
    return lines


def cases_section(runs: tuple[suite.Run, ...]) -> tuple[str, ...]:
    """Return the per-question table: one row per question, one cell per run."""
    LOGGER.debug("cases_section(%d runs)", len(runs))
    header = LABEL_CASES.ljust(CASES_PREFIX_WIDTH) + _cells(tuple(run.label for run in runs))
    rows = tuple(_case_row(question) for question in metrics.question_results(runs))
    return (BLANK, header + VERDICT_FORMAT.format(verdict=LABEL_VERDICT)) + rows


def result_section(runs: tuple[suite.Run, ...]) -> tuple[str, ...]:
    """Return the agent's results: the verdict counts, the scores, and how
    many of the grades behind them rest on the provisional partial value.
    """
    LOGGER.debug("result_section(%d runs)", len(runs))
    result = metrics.suite_result(runs)
    return (
        BLANK,
        LABEL_RESULT,
        _row(LABEL_VERDICTS, _verdicts_value(result)),
        _row(LABEL_UNANSWERED, _unanswered_value(result)),
        _row(LABEL_SCORE, _scores_value(runs, result.scores)),
        _row(LABEL_LOWEST, _optional_rate(result.lowest, NOT_MEASURED_ONE_RUN)),
        _row(LABEL_PROVISIONAL, result.provisional),
    )


def control_section(control: suite.Run) -> tuple[str, ...]:
    """Return one negative control's numbers. Every one should be zero."""
    LOGGER.debug("control_section(%s)", control.label)
    health = metrics.control_health(control)
    return (
        BLANK,
        LINE_CONTROL_FORMAT.format(name=health.name),
        _row(LABEL_CREDITED, VALUE_CREDITED_FORMAT.format(
            credited=health.credited_items, items=health.items)),
        _row(LABEL_FALSE_CREDIT, _rate(health.false_credit_rate)),
        _row(LABEL_STABILITY, _optional_rate(health.stability, NOT_MEASURED_ONE_REPEAT)),
    )


def judge_settings(runs: tuple[suite.Run, ...]) -> records.JudgeSettings:
    """Return the judge settings the report prints, from the first run.

    One line for the suite, because every run of one suite is meant to be
    the same design; the guards check K, which is the part that changes
    what the numbers mean.
    """
    LOGGER.debug("judge_settings(%d runs)", len(runs))
    return records.judge_settings(runs[0].data.grades)


# PRIVATE FUNCTIONS
def _row(label: str, value: object) -> str:
    """Return one metric row: its label, padded, then its value."""
    return ROW_FORMAT.format(label=label, value=value)


def _suite_row(label: str, value: object) -> str:
    """Return one row of the narrower SUITE header."""
    return SUITE_ROW_FORMAT.format(label=label, value=value)


def _joined(values: tuple[str, ...]) -> str:
    """Return one row's per-run values, side by side."""
    return VALUE_JOINER.join(values)


def _rate(value: float) -> str:
    """Return a rate or a score to two places."""
    return RATE_FORMAT.format(value=value)


def _optional_rate(value: float | None, absent: str) -> str:
    """Return a rate, or why it wasn't measured.

    A metric that couldn't be measured says so rather than printing a
    number: self-agreement over one repeat would read 1.00, which looks
    like a measurement and is only arithmetic on a single value.
    """
    if value is None:
        return absent
    return _rate(value)


def _rubric_value(runs: tuple[suite.Run, ...]) -> str:
    """Return the rubric's size, or why it isn't known."""
    entries = metrics.rubric_entries(runs)
    points = metrics.rubric_points(runs)
    if entries is None or points is None:
        return NOT_AVAILABLE
    return VALUE_RUBRIC_FORMAT.format(entries=entries, points=points)


def _run_map(run: suite.Run) -> str:
    """Return one line of the run map: a column label, its directory, and the
    answer file it graded.
    """
    answer_file = UNKNOWN_ANSWER_FILE if run.data.metadata is None else run.data.metadata.answer_file
    return RUN_MAP_FORMAT.format(
        label=run.label, directory=run.data.directory.name, answer_file=answer_file)


def _grades_value(validity: metrics.RunValidity) -> str:
    """Return one run's grade count against what it owed."""
    expected = UNKNOWN_EXPECTED if validity.expected is None else validity.expected
    return VALUE_GRADES_FORMAT.format(
        label=validity.label, grades=validity.grades, expected=expected)


def _provenance_value(validity: metrics.RunValidity) -> str:
    """Return whether one run's hashed inputs held still."""
    state = PROVENANCE_FIXED if validity.provenance_fixed else PROVENANCE_CHANGED
    return VALUE_LABELLED_FORMAT.format(label=validity.label, value=state)


def _reasons(validities: tuple[metrics.RunValidity, ...]) -> tuple[str, ...]:
    """Return one reason per failed gate, naming the run it failed in."""
    reasons = []
    for validity in validities:
        if validity.complete is False:
            reasons.append(REASON_INCOMPLETE_FORMAT.format(
                label=validity.label, grades=validity.grades, expected=validity.expected))
        if not validity.provenance_fixed:
            reasons.append(REASON_PROVENANCE_FORMAT.format(label=validity.label))
    return tuple(reasons)


def _false_credit_value(controls: tuple[suite.Run, ...]) -> str:
    """Return the false credit rate across every control given, or that none
    was. Its absence is printed rather than left out: a suite reported with
    no control has had nothing checking the judge at all.
    """
    if not controls:
        return NO_CONTROL
    grades = sum(len(control.data.grades) for control in controls)
    credited = _credited_grades(controls)
    return VALUE_FALSE_CREDIT_FORMAT.format(
        rate=_rate(credited / grades), count=credited, grades=grades)


def _credited_grades(controls: tuple[suite.Run, ...]) -> int:
    """Return how many control grades awarded any credit at all."""
    return sum(metrics.control_health(control).credited_grades for control in controls)


def _cells(values: tuple[str, ...]) -> str:
    """Return one table row's cells, each in its own column."""
    return EMPTY.join(CELL_FORMAT.format(value=value, width=CELL_WIDTH) for value in values)


def _case_row(question: metrics.QuestionResult) -> str:
    """Return one question's row of the test-case table."""
    prefix = PREFIX_FORMAT.format(
        question=question.question, points=question.max_points,
        heading=metrics.short_heading(question.heading), width=HEADING_WIDTH)
    return prefix + _cells(question.cells) + VERDICT_FORMAT.format(verdict=question.verdict)


def _verdicts_value(result: metrics.SuiteResult) -> str:
    """Return the verdict counts over the questions that were graded.

    Every question has exactly one verdict, so the five counts add up to
    the total: a question that vanished from both sides would be the one
    thing this line cannot show.
    """
    return VALUE_VERDICTS_FORMAT.format(
        passed=result.passed, inconsistent=result.inconsistent, failed=result.failed,
        unanswered=result.unanswered, unmeasured=result.unmeasured,
        total=len(result.questions))


def _unanswered_value(result: metrics.SuiteResult) -> str:
    """Return the unanswered count as a share of the rubric's own questions.

    The denominator is the rubric's entry count, not the number of
    questions graded, so a question the run never reached is counted as
    unanswered rather than disappearing from both sides.
    """
    if result.total_questions is None:
        return VALUE_UNANSWERED_GRADED_FORMAT.format(
            count=result.unanswered, graded=len(result.questions))
    percent = PERCENT_FORMAT.format(value=result.unanswered * FULL_PERCENT / result.total_questions)
    return VALUE_UNANSWERED_FORMAT.format(
        count=result.unanswered, total=result.total_questions, percent=percent)


def _scores_value(runs: tuple[suite.Run, ...], scores: tuple[float | None, ...]) -> str:
    """Return every run's score, labelled by column."""
    values = tuple(
        VALUE_LABELLED_FORMAT.format(
            label=run.label, value=_optional_rate(score, NOT_MEASURED_NO_USABLE))
        for run, score in zip(runs, scores)
    )
    return _joined(values)
