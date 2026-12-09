# (C) %COMPANY%
"""Metrics utility entry point: turn a set of run directories into one report.

Offline. Reads at most two files per directory -- the grading log and
run.json -- and calls nothing: no model, no credentials, no network. It
runs wherever a run directory can be copied to.

The report goes to stdout and every message to stderr, so a redirected
report holds the report and nothing else.

The negative-control designation lives here, on whoever reads the results,
and never on the judge harness. A flag that tells a grader what result to
expect is a flag that can be acted on, and blinding is the property an
evaluation harness has to keep. The cost is that whoever runs this has to
remember which directory was the control: nothing inside a run directory
records it, and a score of zero cannot be used to tell.
"""

import argparse
import logging
import render
import suite
import sys

from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
EXIT_VOID = 1
ARG_RUN_DIRS = "run_dirs"
ARG_CONTROL_SHORT = "-nc"
ARG_CONTROL_FLAG = "--negative-control"
ARG_CONTROL = "negative_control"
NARGS_ONE_OR_MORE = "+"
ACTION_APPEND = "append"
METAVAR_RUN_DIR = "RUN_DIR"
PROG_DESCRIPTION = (
    "Read the run directories a grading run leaves behind and print one report. "
    "Offline: no model calls, no credentials, no network."
)
HELP_RUN_DIRS = (
    "A run directory to analyze. Give one or more, all of one case; "
    "the order given is the order of the report's columns."
)
HELP_CONTROL = (
    "A run directory to analyze as a negative control: a run whose answer file and rubric "
    "come from different cases, where nothing can legitimately earn credit. Repeatable. "
    "Never counted as a run. Nothing in a directory records that it is one, so this flag "
    "is the only thing that says so."
)
LOG_FORMAT = "%(levelname)s %(message)s"
DEFAULT_LOG_LEVEL = logging.WARNING
ERR_VOID = "VOID: the runs given cannot be measured; see the reasons above"


# TYPES
@dataclass(frozen=True)
class Args:
    """The utility's command-line arguments: directories, and nothing else.

    Everything the report needs beyond these is in the directories
    themselves, which is what keeps a second copy of a run's settings --
    one that could disagree with the grades -- out of the report.
    """

    run_dirs: tuple[str, ...]
    controls: tuple[str, ...]


# PUBLIC FUNCTIONS
def main() -> None:
    """Print the report, or exit non-zero. The only broad try in the program."""
    logging.basicConfig(level=DEFAULT_LOG_LEVEL, format=LOG_FORMAT, stream=sys.stderr)
    LOGGER.debug("main()")
    try:
        error = run(sys.argv[1:])
    except Exception:
        LOGGER.exception("unexpected error")
        sys.exit(EXIT_VOID)
    if isinstance(error, Exception):
        LOGGER.critical("cannot report: %s", error)
        sys.exit(EXIT_VOID)


def run(argv: list[str]) -> None | Exception:
    """Report on the directories in argv (without the program name).

    A void report is still printed before the error is returned: why a run
    can't be measured is the finding, and it belongs on stdout with the
    rest of the report.
    """
    LOGGER.debug("run()")
    args = parse_args(argv)
    loaded = suite.load(args.run_dirs, args.controls)
    if isinstance(loaded, Exception):
        return loaded
    printed = render.report(loaded.runs, loaded.controls)
    print_lines(printed.lines)
    if printed.void:
        return ValueError(ERR_VOID)
    return None


def parse_args(argv: list[str]) -> Args:
    """Parse argv (without the program name) into Args.

    argparse exits the program itself on bad arguments, the same way the
    judge harness's parser does.
    """
    LOGGER.debug("parse_args(%s)", argv)
    namespace = build_parser().parse_args(argv)
    controls = getattr(namespace, ARG_CONTROL)
    return Args(
        run_dirs=tuple(getattr(namespace, ARG_RUN_DIRS)),
        controls=() if controls is None else tuple(controls),
    )


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser: run directories, and negative controls."""
    LOGGER.debug("build_parser()")
    parser = argparse.ArgumentParser(description=PROG_DESCRIPTION)
    parser.add_argument(ARG_RUN_DIRS, nargs=NARGS_ONE_OR_MORE,
                        metavar=METAVAR_RUN_DIR, help=HELP_RUN_DIRS)
    parser.add_argument(ARG_CONTROL_SHORT, ARG_CONTROL_FLAG, dest=ARG_CONTROL,
                        action=ACTION_APPEND, metavar=METAVAR_RUN_DIR, help=HELP_CONTROL)
    return parser


def print_lines(lines: tuple[str, ...]) -> None:
    """Write the report to stdout, one line at a time."""
    LOGGER.debug("print_lines(%d lines)", len(lines))
    for line in lines:
        print(line)


# INLINE RUN
if __name__ == "__main__":
    main()
