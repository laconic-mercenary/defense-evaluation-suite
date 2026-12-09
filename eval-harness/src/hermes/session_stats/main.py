# (C) %COMPANY%
"""session_stats entry point: read one session's non-functional metrics
from a Hermes state.db.
"""

import collect
import db
import inputs
import logging
import metrics
import report
import resolve
import sys

# CONSTS
LOGGER = logging.getLogger(__name__)
LOG_FORMAT = "%(levelname)s - %(asctime)s: %(message)s"
EXIT_ERROR = 1


# PUBLIC FUNCTIONS
def main() -> None:
    """Run session_stats. The only broad try in the program."""
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    LOGGER.debug("main()")
    try:
        error = run(sys.argv[1:])
    except Exception:
        LOGGER.exception("unexpected error")
        sys.exit(EXIT_ERROR)
    if isinstance(error, Exception):
        LOGGER.critical("run failed", exc_info=error)
        sys.exit(EXIT_ERROR)


def run(argv: list[str]) -> None | Exception:
    """Resolve one session from argv and print its metrics, or return the
    first error.
    """
    LOGGER.debug("run()")
    args = inputs.validate_args(inputs.parse_args(argv))
    if isinstance(args, Exception):
        LOGGER.error("cannot run: the arguments are invalid")
        return args
    conn = db.open_db(args.db_path)
    if isinstance(conn, Exception):
        LOGGER.error("cannot run: the database didn't open")
        return conn
    try:
        return _report_session(conn, args)
    finally:
        db.close_db(conn)


# PRIVATE FUNCTIONS
def _report_session(conn, args: inputs.Args) -> None | Exception:
    """Resolve args to one session, compute its metrics and print the
    report, or return the first error.
    """
    session = resolve.resolve_session(conn, args)
    if isinstance(session, Exception):
        LOGGER.error("cannot report: the session couldn't be resolved")
        return session
    telemetry = collect.collect_telemetry(conn, session)
    if isinstance(telemetry, Exception):
        LOGGER.error("cannot report: the session's rows couldn't be read")
        return telemetry
    _emit(telemetry, args)
    return None


def _emit(telemetry: metrics.Telemetry, args: inputs.Args) -> None:
    """Print telemetry's metrics, with the transcript only if it was asked for."""
    messages = telemetry.messages if args.transcript else None
    report.emit(report.build_report(metrics.build_metrics(telemetry), messages))
    LOGGER.info(
        "reported session %s: %d messages, transcript %s",
        telemetry.session.id, len(telemetry.messages), "included" if args.transcript else "omitted",
    )


# INLINE RUN
if __name__ == "__main__":
    main()
