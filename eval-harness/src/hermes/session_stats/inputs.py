# (C) %COMPANY%
"""Program inputs: command-line arguments for session_stats."""

import argparse
import logging

from dataclasses import dataclass
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
PROG_DESCRIPTION = (
    "Read one Hermes session's non-functional metrics (cost, latency, reliability, context "
    "pressure, tool economy, run provenance) from a state.db."
)
ARG_DB_PATH = "db_path"
ARG_DB_PATH_HELP = "Path to Hermes's state.db"
ARG_SESSION_ID_FLAG = "--sessionid"
ARG_SESSION_ID = "session_id"
ARG_SESSION_ID_HELP = "Session ID to report on (required unless a time window identifies exactly one)"
ARG_START_TIME_FLAG = "--starttime"
ARG_START_TIME = "start_time"
ARG_START_TIME_HELP = "Start of the search window, as epoch seconds"
ARG_END_TIME_FLAG = "--endtime"
ARG_END_TIME = "end_time"
ARG_END_TIME_HELP = "End of the search window, as epoch seconds"
ARG_TRANSCRIPT_FLAG = "--transcript"
ARG_TRANSCRIPT = "transcript"
ARG_TRANSCRIPT_HELP = (
    "Also print every message, content included. The content holds the evidence the agent read "
    "and the answers it wrote: treat the output as answer-key material."
)
NO_WINDOW_OR_ID_PROBLEM = f"give {ARG_SESSION_ID_FLAG}, or both {ARG_START_TIME_FLAG} and {ARG_END_TIME_FLAG}"
HALF_WINDOW_PROBLEM = f"{ARG_START_TIME_FLAG} and {ARG_END_TIME_FLAG} go together: give both or neither"


# TYPES
@dataclass(frozen=True)
class Args:
    """The program's command-line arguments, as given (not yet validated)."""

    db_path: str
    session_id: str | None
    start_time: float | None
    end_time: float | None
    transcript: bool


# PUBLIC FUNCTIONS
def parse_args(argv: list[str]) -> Args:
    """Parse argv (without the program name) into Args."""
    LOGGER.debug("parse_args(%s)", argv)
    namespace = _build_parser().parse_args(argv)
    return Args(
        db_path=getattr(namespace, ARG_DB_PATH),
        session_id=getattr(namespace, ARG_SESSION_ID),
        start_time=getattr(namespace, ARG_START_TIME),
        end_time=getattr(namespace, ARG_END_TIME),
        transcript=getattr(namespace, ARG_TRANSCRIPT),
    )


def validate_args(args: Args) -> Args | Exception:
    """Return args if the database exists and the session is identifiable,
    or the first error.
    """
    LOGGER.debug("validate_args(%s)", args)
    problem = _args_problem(args)
    if problem is not None:
        LOGGER.error("cannot use these arguments: %s", problem)
        return ValueError(problem)
    return args


def has_window(args: Args) -> bool:
    """Return True if args carries a complete time window."""
    LOGGER.debug("has_window(%s, %s)", args.start_time, args.end_time)
    return args.start_time is not None and args.end_time is not None


# PRIVATE FUNCTIONS
def _args_problem(args: Args) -> str | None:
    """Return why args is invalid, or None if it is valid."""
    db_problem = _db_path_problem(args.db_path)
    if db_problem is not None:
        return db_problem
    return _selection_problem(args)


def _db_path_problem(db_path: str) -> str | None:
    """Return why db_path can't be read, or None if it can."""
    db_file = Path(db_path)
    if not db_file.exists():
        return f"no such file: {db_path}"
    if not db_file.is_file():
        return f"not a regular file: {db_path}"
    return None


def _selection_problem(args: Args) -> str | None:
    """Return why args doesn't identify a session, or None if it does."""
    half_window = (args.start_time is None) != (args.end_time is None)
    if half_window:
        return HALF_WINDOW_PROBLEM
    if args.session_id is None and not has_window(args):
        return NO_WINDOW_OR_ID_PROBLEM
    if has_window(args) and args.start_time >= args.end_time:
        return f"start_time ({args.start_time}) must be before end_time ({args.end_time})"
    return None


def _build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    parser = argparse.ArgumentParser(description=PROG_DESCRIPTION)
    parser.add_argument(ARG_DB_PATH, help=ARG_DB_PATH_HELP)
    parser.add_argument(ARG_SESSION_ID_FLAG, dest=ARG_SESSION_ID, default=None, help=ARG_SESSION_ID_HELP)
    parser.add_argument(ARG_START_TIME_FLAG, dest=ARG_START_TIME, type=float, default=None, help=ARG_START_TIME_HELP)
    parser.add_argument(ARG_END_TIME_FLAG, dest=ARG_END_TIME, type=float, default=None, help=ARG_END_TIME_HELP)
    parser.add_argument(ARG_TRANSCRIPT_FLAG, dest=ARG_TRANSCRIPT, action="store_true", help=ARG_TRANSCRIPT_HELP)
    return parser
