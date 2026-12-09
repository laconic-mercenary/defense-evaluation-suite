# (C) %COMPANY%
"""Judge harness entry point: grade one QUESTION_ANSWERS.md against a case's rubric."""

import config
import grading_log
import inputs
import log
import logging
import model
import model_log
import prompts
import reply
import report
import rubric
import run_dir
import secrets
import sys

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
EXIT_ERROR = 1
FIRST_REPEAT = 1
RUN_ID_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
RUN_ID_FORMAT = "{time}-{suffix}"
RUN_ID_SUFFIX_BYTES = 3
METADATA_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
PROGRAM_NAME = "main.py"


# TYPES
@dataclass(frozen=True)
class RunContext:
    """Everything one run needs, loaded and validated before any grading."""

    judge_config: config.JudgeConfig
    templates: prompts.Prompts
    run_files: inputs.RunFiles
    entries: tuple[rubric.RubricEntry, ...]


@dataclass(frozen=True)
class Session:
    """A prepared run plus what's fixed for all its calls: the markers, the
    system message (identical every call, for prefix caching) and RunInfo.
    """

    context: RunContext
    markers: prompts.Markers
    system_message: str
    run_info: report.RunInfo


# PUBLIC FUNCTIONS
def main() -> None:
    """Run the harness. The only broad try in the program.

    Errors returned by run() are logged and exit with EXIT_ERROR. Exits from
    argparse and config.* pass straight through: SystemExit isn't an
    Exception, so the broad except doesn't catch it.
    """
    log.configure_console()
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
    """Grade one run, given the command-line arguments (without the program name)."""
    LOGGER.debug("run()")
    args = inputs.parse_args(argv)
    logging.getLogger().setLevel(args.log_level.upper())
    started_at = datetime.now(timezone.utc)
    run_id = _new_run_id(started_at)
    directory = _start_run_dir(args.answers_dir, started_at)
    if isinstance(directory, Exception):
        return directory
    context = _load(args)
    if isinstance(context, Exception):
        return context
    session = _start_session(context, directory, _metadata(run_id, started_at, argv, args, context))
    if isinstance(session, Exception):
        LOGGER.error("cannot grade: the session couldn't start")
        return session
    return _grade_entries(session)


# PRIVATE FUNCTIONS
def _prepare(args: inputs.Args, judge_config: config.JudgeConfig) -> RunContext | Exception:
    """Load the prompt templates, the run's files and the rubric entries, or
    return the first error.
    """
    templates = prompts.load_prompts()
    if isinstance(templates, Exception):
        LOGGER.error("cannot prepare the run: the prompt templates didn't load")
        return templates
    run_files = inputs.load_run_files(args)
    if isinstance(run_files, Exception):
        LOGGER.error("cannot prepare the run: the run's files didn't load")
        return run_files
    entries = rubric.read_rubric_entries_as_list(run_files.rubric.text)
    if isinstance(entries, Exception):
        LOGGER.error("cannot prepare the run: the rubric didn't parse")
        return entries
    LOGGER.info("rubric: %d entries, %d points in total", len(entries), sum(e.points for e in entries))
    return RunContext(judge_config=judge_config, templates=templates, run_files=run_files, entries=entries)


def _start_run_dir(answers_dir: str, started_at: datetime) -> Path | Exception:
    """Create this run's directory, attach its judge log, and return the
    directory, or the error.

    First thing a run does, so everything after it is recorded in the file
    as well as on the console. An existing directory is an error, not a
    reuse: see run_dir.create.
    """
    LOGGER.debug("_start_run_dir(%s)", answers_dir)
    directory = run_dir.create(answers_dir, started_at)
    if isinstance(directory, Exception):
        LOGGER.error("cannot grade: the run directory couldn't be created")
        return directory
    opened = log.open_run_log(directory)
    if isinstance(opened, Exception):
        LOGGER.error("cannot grade: the judge log couldn't be opened")
        return opened
    if run_dir.case_slug(answers_dir) == run_dir.SLUG_UNKNOWN:
        LOGGER.warning(
            "the answers directory name %r is not a usable case slug, so this run is named %r",
            Path(answers_dir).name, run_dir.SLUG_UNKNOWN)
    return directory


def _load(args: inputs.Args) -> RunContext | Exception:
    """Load the judge configuration and everything the run reads, or the error.

    Runs after the judge log is attached, so a configuration or input error
    is in the file and not only on the console.
    """
    LOGGER.debug("_load()")
    LOGGER.info(
        "answer file: %s | answers directory: %s | language: %s",
        args.answer_file, args.answers_dir, args.lang)
    judge_config = config.load_config(args.judge_k, args.judge_temperature)
    LOGGER.info("config: %s", judge_config)
    context = _prepare(args, judge_config)
    if isinstance(context, Exception):
        LOGGER.error("cannot grade: the run couldn't be prepared")
    return context


def _metadata(
    run_id: str, started_at: datetime, argv: list[str], args: inputs.Args, context: RunContext
) -> run_dir.RunMetadata:
    """Return the run's metadata: how it was invoked, and what it expected to grade."""
    LOGGER.debug("_metadata(%s)", run_id)
    return run_dir.RunMetadata(
        run_id=run_id,
        executed_at=started_at.astimezone(timezone.utc).strftime(METADATA_TIME_FORMAT),
        command=(PROGRAM_NAME, *argv),
        answer_file=args.answer_file,
        answers_dir=args.answers_dir,
        rubric_entries=len(context.entries),
        rubric_total_points=sum(entry.points for entry in context.entries),
    )


def _start_session(
    context: RunContext, directory: Path, metadata: run_dir.RunMetadata
) -> Session | Exception:
    """Create the run's markers, render the system message, write the run's
    files and open its output logs, or return the first error.

    Everything that can fail without calling the model happens here, so a
    run that cannot record its results fails before spending anything.
    """
    markers = prompts.create_markers(context.run_files.answer.text)
    if isinstance(markers, Exception):
        LOGGER.error("cannot start the session: the run's markers couldn't be created")
        return markers
    system_message = prompts.render_system(context.templates.system, markers)
    if isinstance(system_message, Exception):
        LOGGER.error("cannot start the session: the system message didn't render")
        return system_message
    written = _write_run_files(context, directory, metadata)
    if isinstance(written, Exception):
        return written
    run_info = report.build_run_info(
        metadata.run_id, context.judge_config, context.templates, context.run_files)
    LOGGER.info("run id: %s", run_info.run_id)
    return Session(context=context, markers=markers, system_message=system_message, run_info=run_info)


def _write_run_files(
    context: RunContext, directory: Path, metadata: run_dir.RunMetadata
) -> None | Exception:
    """Write run.json, copy the graded answer file, and open the model and
    grading logs, or return the first error.
    """
    LOGGER.debug("_write_run_files(%s)", directory)
    for write in (
        lambda: run_dir.write_metadata(directory, metadata),
        lambda: run_dir.write_answer_copy(directory, context.run_files.answer.text),
        lambda: model_log.open_log(directory),
        lambda: grading_log.open_log(directory),
    ):
        result = write()
        if isinstance(result, Exception):
            LOGGER.error("cannot start the session: the run's files couldn't be written")
            return result
    return None


def _grade_entries(session: Session) -> None | Exception:
    """Grade every rubric entry K times, in order. Stops at the first error."""
    repeats = range(FIRST_REPEAT, session.context.judge_config.k + FIRST_REPEAT)
    for entry in session.context.entries:
        for repeat in repeats:
            LOGGER.info("grading Q%d (%d pts), repeat %d", entry.number, entry.points, repeat)
            graded = _grade_once(session, entry, repeat)
            if isinstance(graded, Exception):
                LOGGER.error("cannot grade Q%d, repeat %d", entry.number, repeat)
                return graded
    LOGGER.info("run %s complete", session.run_info.run_id)
    return None


def _grade_once(session: Session, entry: rubric.RubricEntry, repeat: int) -> None | Exception:
    """Ask the model to grade entry once, validate the reply, and print the
    grade record, or return the first error.
    """
    raw = _ask_model(session, entry, repeat)
    if isinstance(raw, Exception):
        return raw
    judge_reply = reply.parse_reply(raw, entry)
    if isinstance(judge_reply, Exception):
        return judge_reply
    record = report.build_record(session.run_info, session.context.run_files, entry, repeat, judge_reply)
    if isinstance(record, Exception):
        return record
    report.emit(record)
    _log_grade(record)
    return None


def _log_grade(record: report.GradeRecord) -> None:
    """Log one finished grade: the band, and how well its answer quote held up.

    An unusable grade warns rather than errors: the record is already
    emitted and the run carries on, which is the point of recording it. A
    restated quote says so once per grade, so a run's log shows how loosely
    this judge quotes. An answer the agent never gave is reported by
    reply._check_empty_answer_quote instead, before the band is scored.
    """
    LOGGER.info("Q%d, repeat %d: %s (confidence %s)",
                record.question, record.repeat, record.reply.band, record.reply.confidence)
    if not record.verdict.usable:
        LOGGER.warning("Q%d, repeat %d: %s; recorded, not scored",
                       record.question, record.repeat, record.verdict.reason)
        return
    if record.answer_citation.match == report.MATCH_APPROXIMATE:
        LOGGER.warning("Q%d, repeat %d: the judge restated the answer it quoted (coverage %.2f)",
                       record.question, record.repeat, record.answer_citation.coverage)


def _ask_model(session: Session, entry: rubric.RubricEntry, repeat: int) -> str | Exception:
    """Render entry's user message, call the model, and record the call in
    the model log, failed or not. Returns the raw reply, or the error.
    """
    context = session.context
    user_message = prompts.render_user(context.templates.user, session.markers, context.run_files, entry)
    if isinstance(user_message, Exception):
        return user_message
    raw = model.call_model(context.judge_config, session.system_message, user_message)
    failed = isinstance(raw, Exception)
    model_log.record_call(model_log.CallRecord(
        run_id=session.run_info.run_id, answer_file=context.run_files.answer.path,
        question=entry.number, repeat=repeat,
        system_message=session.system_message, user_message=user_message,
        raw_reply=None if failed else raw, error=repr(raw) if failed else None,
    ))
    return raw


def _new_run_id(started_at: datetime) -> str:
    """Return the run ID for a run that started at started_at: its UTC time
    plus a short random suffix.
    """
    time = started_at.astimezone(timezone.utc).strftime(RUN_ID_TIME_FORMAT)
    return RUN_ID_FORMAT.format(time=time, suffix=secrets.token_hex(RUN_ID_SUFFIX_BYTES))


# INLINE RUN
if __name__ == "__main__":
    main()
