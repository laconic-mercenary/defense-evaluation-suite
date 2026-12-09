# (C) %COMPANY%
"""The run directories one invocation reports on, and the guards that decide
whether they can be read as one suite.

A guard refuses rather than reports. Each is one comparison, and each
prevents a table that looks like a measurement and isn't: two cases scored
as one, two run designs averaged together, or one answer file graded twice
and the judge's variance labelled as the agent's inconsistency.

Guards apply to the runs only. A negative control is a different case
paired with this one's rubric by design, so it would fail the first guard
on purpose.
"""

import logging
import records

from dataclasses import dataclass
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
RUN_LABEL_FORMAT = "r{number}"
CONTROL_LABEL_FORMAT = "nc{number}"
FIRST_LABEL = 1
ONE_VALUE = 1
NAME_JOINER = ", "
ERR_MANY_CASES = "the run directories are not all of one case; answers directories: {values}"
ERR_MANY_DESIGNS = "the run directories do not share one judge K; values: {values}"
ERR_SAME_ANSWER_FILE = (
    "two run directories graded the same answer file, which measures the judge and not the agent; "
    "run them as one directory, or as one run with K>=2: {values}"
)


# TYPES
@dataclass(frozen=True)
class Run:
    """One run directory, with the label it is reported under."""

    label: str
    data: records.RunData


@dataclass(frozen=True)
class Suite:
    """Everything one invocation reports on: the runs, and any negative
    controls, each already read and validated.
    """

    runs: tuple[Run, ...]
    controls: tuple[Run, ...]


# PUBLIC FUNCTIONS
def load(run_dirs: tuple[str, ...], control_dirs: tuple[str, ...]) -> Suite | Exception:
    """Read every directory given and return them as one suite, or the first
    error. Guards run after reading, so a refusal names real runs.
    """
    LOGGER.debug("load(%d runs, %d controls)", len(run_dirs), len(control_dirs))
    runs = read_runs(run_dirs, RUN_LABEL_FORMAT)
    if isinstance(runs, Exception):
        return runs
    controls = read_runs(control_dirs, CONTROL_LABEL_FORMAT)
    if isinstance(controls, Exception):
        return controls
    refused = check_guards(runs)
    if isinstance(refused, Exception):
        LOGGER.error("cannot report: the run directories are not one suite")
        return refused
    return Suite(runs=runs, controls=controls)


def read_runs(paths: tuple[str, ...], label_format: str) -> tuple[Run, ...] | Exception:
    """Return each path read as a labelled run, in the order given, or the
    first error. The order given is the order of the report's columns.
    """
    LOGGER.debug("read_runs(%d paths)", len(paths))
    runs = []
    for number, path in enumerate(paths, start=FIRST_LABEL):
        data = records.read_run(Path(path))
        if isinstance(data, Exception):
            return data
        runs.append(Run(label=label_format.format(number=number), data=data))
    return tuple(runs)


def check_guards(runs: tuple[Run, ...]) -> None | Exception:
    """Return the first guard that refuses runs as one suite, or None."""
    LOGGER.debug("check_guards(%d runs)", len(runs))
    for check in (_check_one_case, _check_one_design, _check_distinct_answers):
        refused = check(runs)
        if isinstance(refused, Exception):
            return refused
    return None


def case_name(run: Run) -> str:
    """Return the case a run graded against: its answers directory's name,
    falling back to the run directory's own name when there is no run.json.
    """
    LOGGER.debug("case_name(%s)", run.label)
    if run.data.metadata is None:
        return run.data.directory.name
    return Path(run.data.metadata.answers_dir).name


def run_k(run: Run) -> int:
    """Return how many times this run graded each question."""
    LOGGER.debug("run_k(%s)", run.label)
    return records.judge_settings(run.data.grades).k


# PRIVATE FUNCTIONS
def _check_one_case(runs: tuple[Run, ...]) -> None | Exception:
    """Return the error unless every run graded against the same answers
    directory. Runs without run.json are not checked: nothing in them says
    which case they are.
    """
    values = set(_answers_dirs(runs))
    if len(values) > ONE_VALUE:
        return ValueError(ERR_MANY_CASES.format(values=NAME_JOINER.join(sorted(values))))
    return None


def _check_one_design(runs: tuple[Run, ...]) -> None | Exception:
    """Return the error unless every run graded each question the same number
    of times. A K=1 run and a K=3 run answer different questions, and one
    table cannot hold both.
    """
    values = {run_k(run) for run in runs}
    if len(values) > ONE_VALUE:
        return ValueError(ERR_MANY_DESIGNS.format(values=NAME_JOINER.join(str(k) for k in sorted(values))))
    return None


def _check_distinct_answers(runs: tuple[Run, ...]) -> None | Exception:
    """Return the error if two runs graded the same answer file.

    Grading one file twice measures the judge: the spread between the runs
    would be judge variance reported as agent inconsistency. That test is
    worth running -- as one directory, or as one run with K>=2, where judge
    self-agreement reports it as what it is.
    """
    values = _answer_files(runs)
    repeated = sorted({value for value in values if values.count(value) > ONE_VALUE})
    if repeated:
        return ValueError(ERR_SAME_ANSWER_FILE.format(values=NAME_JOINER.join(repeated)))
    return None


def _answers_dirs(runs: tuple[Run, ...]) -> tuple[str, ...]:
    """Return the answers directory of every run that has run.json."""
    return tuple(run.data.metadata.answers_dir for run in runs if run.data.metadata is not None)


def _answer_files(runs: tuple[Run, ...]) -> tuple[str, ...]:
    """Return the graded answer file of every run that has run.json."""
    return tuple(run.data.metadata.answer_file for run in runs if run.data.metadata is not None)
