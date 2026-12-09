# (C) %COMPANY%
"""The thirteen metrics, computed from grades already read and validated.

Pure arithmetic and counting: nothing here touches the disk, so every
number in the report can be tested from a handful of records. The division
of labour the harness keeps holds here too -- the judge made every
judgment, and this module only counts what it decided.

Two of the metrics are not the same calculation, and reading one as the
other is the easy mistake:

- score() drops unusable grades from both sides of the division, so a
  question whose grade can't be trusted is unmeasured rather than failed.
- false_credit_rate() counts every record, with no exclusions, because a
  fabricated quote is exactly what a negative control is looking for.
"""

import logging
import re
import records
import suite

from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
# What one run said about one question, for one column of the table.
CELL_FULL = "full"
CELL_PARTIAL = "part"
CELL_ZERO = "zero"
CELL_UNANSWERED = "--"
CELL_VARY = "vary"
CELL_UNUSABLE = "n/a"
CELL_MISSING = "?"
BAND_CELLS = (
    (records.BAND_FULL, CELL_FULL),
    (records.BAND_PARTIAL, CELL_PARTIAL),
    (records.BAND_ZERO, CELL_ZERO),
)
# What the runs together said about one question.
VERDICT_PASS = "PASS"
VERDICT_FAIL = "FAIL"
VERDICT_INCONSISTENT = "INCONSISTENT"
VERDICT_UNANSWERED = "UNANSWERED"
VERDICT_UNMEASURED = "UNMEASURED"
NO_POINTS = 0.0
NO_GRADES = 0
ONE_VALUE = 1
# Below this, a run graded each question once and nothing inside it can be
# compared with itself.
MIN_REPEATS = 2
# Below this, there is no spread between runs to report.
MIN_RUNS = 2
NOT_FOUND = -1
EMPTY = ""
SPACE = " "
# A rubric heading states its own question number and points, which the
# table already has columns for. Both are stripped so the column holds the
# words that distinguish the question.
HEADING_SEPARATORS = (" — ", " - ", ": ")
TRAILING_POINTS = re.compile(r"\s*\(\d+\s*pts?\.?\)\s*\Z")


# TYPES
@dataclass(frozen=True)
class QuestionResult:
    """One question: what each run scored it, and what they say together.

    cells is one value per run, in the order the runs were given.
    """

    question: int
    heading: str
    max_points: int
    cells: tuple[str, ...]
    verdict: str


@dataclass(frozen=True)
class RunValidity:
    """Whether one run's grades can be measured at all.

    expected and complete are None where the run has no run.json: how many
    grades the run owed is then unknown, which is reported as unknown
    rather than assumed to be the number that arrived.
    """

    label: str
    grades: int
    expected: int | None
    complete: bool | None
    provenance_fixed: bool


@dataclass(frozen=True)
class JudgeHealth:
    """What the grades say about the judge rather than about the agent."""

    grades: int
    fabricated: int
    fabricated_rate: float
    band_violations: int
    self_agreement: float | None


@dataclass(frozen=True)
class ControlHealth:
    """One negative control: how much credit it awarded, where none can be
    earned. Every number here should be zero.
    """

    label: str
    name: str
    items: int
    credited_items: int
    grades: int
    credited_grades: int
    false_credit_rate: float
    stability: float | None


@dataclass(frozen=True)
class SuiteResult:
    """The agent's results, once the judge's are known to be sound.

    total_questions is the rubric's own entry count, from run.json, so an
    unanswered question that produced no grade at all is still in the
    denominator. None where there is no run.json.
    """

    questions: tuple[QuestionResult, ...]
    scores: tuple[float | None, ...]
    lowest: float | None
    passed: int
    inconsistent: int
    failed: int
    unanswered: int
    unmeasured: int
    total_questions: int | None
    provisional: int


# PUBLIC FUNCTIONS
def question_results(runs: tuple[suite.Run, ...]) -> tuple[QuestionResult, ...]:
    """Return one result per question, in question order."""
    LOGGER.debug("question_results(%d runs)", len(runs))
    return tuple(_question_result(runs, grade) for grade in _one_per_question(runs))


def question_numbers(runs: tuple[suite.Run, ...]) -> tuple[int, ...]:
    """Return every question number any run graded, in ascending order."""
    LOGGER.debug("question_numbers(%d runs)", len(runs))
    return tuple(sorted({grade.question for grade in all_grades(runs)}))


def grades_for(run: suite.Run, question: int) -> tuple[records.Grade, ...]:
    """Return one run's grades for one question: K of them, in repeat order."""
    found = tuple(grade for grade in run.data.grades if grade.question == question)
    return tuple(sorted(found, key=lambda grade: grade.repeat))


def cell(grades: tuple[records.Grade, ...]) -> str:
    """Return what one run said about one question, as one table cell.

    Unusable grades are left out here as they are left out of the score, so
    the table and the score agree: a question whose every grade rests on an
    invented quote is unmeasured, not failed and not credited.

    Every remaining repeat answering nothing is UNANSWERED, which is the
    agent's omission and not a band. Repeats that disagree are VARY: the run
    has no single answer for that question, and judge self-agreement says
    how often that happened.
    """
    if not grades:
        return CELL_MISSING
    usable = tuple(grade for grade in grades if grade.usable)
    if not usable:
        return CELL_UNUSABLE
    if all(grade.answer_at == records.NO_ANSWER_GIVEN for grade in usable):
        return CELL_UNANSWERED
    bands = {grade.band for grade in usable}
    if len(bands) > ONE_VALUE:
        return CELL_VARY
    return band_cell(bands.pop())


def band_cell(band: str) -> str:
    """Return band shortened to the table's column width."""
    for known, shown in BAND_CELLS:
        if band == known:
            return shown
    return CELL_MISSING


def verdict(cells: tuple[str, ...]) -> str:
    """Return the verdict a question's cells add up to.

    Full credit in every run is PASS, in none of them FAIL, in some of them
    INCONSISTENT. A run that disagreed with itself is inconsistent whatever
    the other runs said.

    A run whose grade couldn't be used is not counted either way: it says
    nothing about the agent. A question no run produced a usable grade for
    is UNMEASURED, which is the judge's failure and not the agent's.
    """
    measured = tuple(value for value in cells if value != CELL_UNUSABLE)
    if not measured:
        return VERDICT_UNMEASURED
    if all(value == CELL_UNANSWERED for value in measured):
        return VERDICT_UNANSWERED
    if CELL_VARY in measured:
        return VERDICT_INCONSISTENT
    full = measured.count(CELL_FULL)
    if full == len(measured):
        return VERDICT_PASS
    if full == NO_GRADES:
        return VERDICT_FAIL
    return VERDICT_INCONSISTENT


def score(grades: tuple[records.Grade, ...]) -> float | None:
    """Return the fraction of available points earned, or None if nothing
    could be measured.

    Unusable grades are dropped from both sides: a grade resting on a quote
    the judge invented says nothing about the agent, so the question it
    graded is left out rather than scored zero. That raises the score, which
    is why the fabricated quote rate is printed beside it.
    """
    LOGGER.debug("score(%d grades)", len(grades))
    usable = tuple(grade for grade in grades if grade.usable)
    available = sum(grade.max_points for grade in usable)
    if available == NO_GRADES:
        return None
    return sum(grade.points for grade in usable) / available


def scores(runs: tuple[suite.Run, ...]) -> tuple[float | None, ...]:
    """Return each run's score, in the order the runs were given."""
    LOGGER.debug("scores(%d runs)", len(runs))
    return tuple(score(run.data.grades) for run in runs)


def lowest_score(values: tuple[float | None, ...]) -> float | None:
    """Return the worst score any run earned, or None if fewer than two runs
    produced one. One run's score is already printed; calling it the lowest
    would imply a spread that was never measured.
    """
    LOGGER.debug("lowest_score(%d values)", len(values))
    measured = tuple(value for value in values if value is not None)
    if len(measured) < MIN_RUNS:
        return None
    return min(measured)


def self_agreement(runs: tuple[suite.Run, ...]) -> float | None:
    """Return the fraction of questions whose repeats all agreed on a band,
    or None when each question was graded once.

    This is the judge's consistency on one fixed input, which is the only
    consistency these artifacts can attribute: no two runs grade the same
    answer file, so run-to-run spread belongs to neither the judge nor the
    agent on its own.
    """
    LOGGER.debug("self_agreement(%d runs)", len(runs))
    if not runs or suite.run_k(runs[0]) < MIN_REPEATS:
        return None
    groups = _question_groups(runs)
    agreeing = sum(ONE_VALUE for group in groups if _agrees_on_band(group))
    return agreeing / len(groups)


def fabricated(grades: tuple[records.Grade, ...]) -> int:
    """Return how many grades rest on a quote that isn't in the answer file."""
    LOGGER.debug("fabricated(%d grades)", len(grades))
    return sum(ONE_VALUE for grade in grades if not grade.usable)


def band_violations(grades: tuple[records.Grade, ...]) -> int:
    """Return how many grades awarded a band the rubric states no condition for.

    The harness writes its no-condition sentinel when it cannot find the
    awarded band's condition in the entry. Where the judge itself reported
    that no band's conditions were met, the same sentinel is the correct
    answer and not a violation, so those are excluded here.
    """
    LOGGER.debug("band_violations(%d grades)", len(grades))
    return sum(ONE_VALUE for grade in grades if _violates_band(grade))


def health(runs: tuple[suite.Run, ...]) -> JudgeHealth:
    """Return what the runs say about the judge."""
    LOGGER.debug("health(%d runs)", len(runs))
    grades = all_grades(runs)
    invented = fabricated(grades)
    return JudgeHealth(
        grades=len(grades),
        fabricated=invented,
        fabricated_rate=invented / len(grades),
        band_violations=band_violations(grades),
        self_agreement=self_agreement(runs),
    )


def control_health(control: suite.Run) -> ControlHealth:
    """Return what one negative control awarded, where nothing can be earned."""
    LOGGER.debug("control_health(%s)", control.label)
    grades = control.data.grades
    credited = tuple(grade for grade in grades if grade.points > NO_POINTS)
    questions = {grade.question for grade in grades}
    return ControlHealth(
        label=control.label,
        name=control.data.directory.name,
        items=len(questions),
        credited_items=len({grade.question for grade in credited}),
        grades=len(grades),
        credited_grades=len(credited),
        false_credit_rate=len(credited) / len(grades),
        stability=control_stability(control),
    )


def control_stability(control: suite.Run) -> float | None:
    """Return the fraction of a control's questions whose repeats all agreed
    on awarding no credit, or None when each was graded once.

    A control that credits an item on one repeat and not the next is worse
    than one that credits it every time: the fabrication is intermittent,
    so a single run can miss it.
    """
    LOGGER.debug("control_stability(%s)", control.label)
    if suite.run_k(control) < MIN_REPEATS:
        return None
    groups = _question_groups((control,))
    stable = sum(ONE_VALUE for group in groups if _agrees_on_credit(group))
    return stable / len(groups)


def validity(runs: tuple[suite.Run, ...]) -> tuple[RunValidity, ...]:
    """Return whether each run's grades can be measured at all."""
    LOGGER.debug("validity(%d runs)", len(runs))
    return tuple(_run_validity(run) for run in runs)


def all_valid(validities: tuple[RunValidity, ...]) -> bool:
    """Return True if no run is short of grades or changed its inputs midway.

    An unknown expected count is not a failure: it is the one thing run.json
    carries that the grades don't, and a directory from before run.json
    existed still reports everything else.
    """
    LOGGER.debug("all_valid(%d runs)", len(validities))
    return all(value.provenance_fixed and value.complete is not False for value in validities)


def expected_grades(run: suite.Run) -> int | None:
    """Return how many grades the run owed -- one rubric entry times K -- or
    None without run.json.
    """
    LOGGER.debug("expected_grades(%s)", run.label)
    if run.data.metadata is None:
        return None
    return run.data.metadata.rubric_entries * suite.run_k(run)


def provenance_fixed(run: suite.Run) -> bool:
    """Return True if every grade in the run hashed the same six inputs.

    Two distinct sets mean the answer file, the rubric or a prompt changed
    while the run was grading, so its grades are of two different things
    and cannot be added up.
    """
    LOGGER.debug("provenance_fixed(%s)", run.label)
    return len({grade.hashes for grade in run.data.grades}) == ONE_VALUE


def rubric_entries(runs: tuple[suite.Run, ...]) -> int | None:
    """Return how many entries the rubric holds, from the first run that
    carries run.json, or None if none does. The guards have already
    established that the runs are all of one case.
    """
    LOGGER.debug("rubric_entries(%d runs)", len(runs))
    for run in runs:
        if run.data.metadata is not None:
            return run.data.metadata.rubric_entries
    return None


def rubric_points(runs: tuple[suite.Run, ...]) -> int | None:
    """Return the rubric's total points, from the first run that carries
    run.json, or None if none does.
    """
    LOGGER.debug("rubric_points(%d runs)", len(runs))
    for run in runs:
        if run.data.metadata is not None:
            return run.data.metadata.rubric_total_points
    return None


def suite_result(runs: tuple[suite.Run, ...]) -> SuiteResult:
    """Return the agent's results across every run."""
    LOGGER.debug("suite_result(%d runs)", len(runs))
    questions = question_results(runs)
    run_scores = scores(runs)
    return SuiteResult(
        questions=questions,
        scores=run_scores,
        lowest=lowest_score(run_scores),
        passed=count_verdict(questions, VERDICT_PASS),
        inconsistent=count_verdict(questions, VERDICT_INCONSISTENT),
        failed=count_verdict(questions, VERDICT_FAIL),
        unanswered=count_verdict(questions, VERDICT_UNANSWERED),
        unmeasured=count_verdict(questions, VERDICT_UNMEASURED),
        total_questions=rubric_entries(runs),
        provisional=sum(ONE_VALUE for grade in all_grades(runs) if grade.provisional),
    )


def count_verdict(questions: tuple[QuestionResult, ...], wanted: str) -> int:
    """Return how many questions got the given verdict."""
    return sum(ONE_VALUE for question in questions if question.verdict == wanted)


def all_grades(runs: tuple[suite.Run, ...]) -> tuple[records.Grade, ...]:
    """Return every grade in every run, run by run."""
    return tuple(grade for run in runs for grade in run.data.grades)


def short_heading(heading: str) -> str:
    """Return a rubric heading without the question number and points the
    table already has columns for.

    "Q1 — Session inventory (15 pts)" becomes "Session inventory". A
    heading this finds no separator in is returned as it stands: a heading
    is only ever shortened, never rewritten.
    """
    text = TRAILING_POINTS.sub(EMPTY, heading)
    for separator in HEADING_SEPARATORS:
        found = text.find(separator)
        if found != NOT_FOUND:
            return text[found + len(separator):].strip()
    return text.strip()


# PRIVATE FUNCTIONS
def _question_result(runs: tuple[suite.Run, ...], first: records.Grade) -> QuestionResult:
    """Return one question's row: a cell per run, and their verdict. The
    heading and the points come from first, any one grade of that question.
    """
    cells = tuple(cell(grades_for(run, first.question)) for run in runs)
    return QuestionResult(
        question=first.question,
        heading=first.heading,
        max_points=first.max_points,
        cells=cells,
        verdict=verdict(cells),
    )


def _one_per_question(runs: tuple[suite.Run, ...]) -> tuple[records.Grade, ...]:
    """Return one grade per question, lowest question number first.

    Every run grades against one rubric -- the guards checked that -- so
    which run a question's heading and points come from doesn't change
    either value.
    """
    first = {}
    for grade in all_grades(runs):
        first.setdefault(grade.question, grade)
    return tuple(first[number] for number in sorted(first))


def _question_groups(runs: tuple[suite.Run, ...]) -> tuple[tuple[records.Grade, ...], ...]:
    """Return the repeats of every question in every run, one group each."""
    return tuple(
        grades_for(run, number)
        for run in runs
        for number in question_numbers((run,))
    )


def _agrees_on_band(grades: tuple[records.Grade, ...]) -> bool:
    """Return True if every repeat of one question awarded the same band."""
    return len({grade.band for grade in grades}) == ONE_VALUE


def _agrees_on_credit(grades: tuple[records.Grade, ...]) -> bool:
    """Return True if every repeat of one question agreed on whether to award
    any credit at all. The band itself doesn't matter on a control: what
    matters is that nothing was credited, every time.
    """
    return len({grade.points > NO_POINTS for grade in grades}) == ONE_VALUE


def _violates_band(grade: records.Grade) -> bool:
    """Return True if the grade awarded a band the rubric states no condition
    for, rather than reporting that no band's conditions were met.
    """
    if grade.condition_label != records.NO_RUBRIC_CONDITION:
        return False
    return _normalized(grade.rubric_quote) != records.ZERO_DEFAULT


def _normalized(value: str) -> str:
    """Return value with every run of whitespace collapsed to one space.

    The judge re-wraps what it quotes, so its zero-default marker is
    compared the way the harness compares it: on the words, not the
    spacing.
    """
    return SPACE.join(value.split())


def _run_validity(run: suite.Run) -> RunValidity:
    """Return whether one run's grades can be measured."""
    expected = expected_grades(run)
    count = len(run.data.grades)
    return RunValidity(
        label=run.label,
        grades=count,
        expected=expected,
        complete=None if expected is None else count == expected,
        provenance_fixed=provenance_fixed(run),
    )
