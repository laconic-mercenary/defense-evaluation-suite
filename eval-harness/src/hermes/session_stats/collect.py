# (C) %COMPANY%
"""Gather every row one session's metrics need, in one place.

The only module that issues more than one query per call: it exists so
main.py stays a straight line and so the database boundary is crossed
once per session.
"""

import db
import logging
import metrics

# CONSTS
LOGGER = logging.getLogger(__name__)


# PUBLIC FUNCTIONS
def collect_telemetry(conn, session: db.SessionRow) -> metrics.Telemetry | Exception:
    """Return every row session's metrics are computed from, or the first error."""
    LOGGER.debug("collect_telemetry(%s)", session.id)
    rows = _query_rows(conn, session)
    if isinstance(rows, Exception):
        LOGGER.error("cannot collect telemetry for session %s", session.id)
        return rows
    blobs = _query_blobs(conn, session)
    if isinstance(blobs, Exception):
        LOGGER.error("cannot collect stored prompt and tool pin for session %s", session.id)
        return blobs
    return _telemetry(session, rows, blobs)


# PRIVATE FUNCTIONS
def _query_rows(conn, session: db.SessionRow) -> tuple | Exception:
    """Return (messages, usage, admissions, lineage, archived count), or the
    first error.
    """
    messages = db.query_messages(conn, session.id)
    if isinstance(messages, Exception):
        return messages
    usage = db.query_usage(conn, session.id)
    if isinstance(usage, Exception):
        return usage
    rest = _query_context_rows(conn, session)
    if isinstance(rest, Exception):
        return rest
    return (messages, usage) + rest


def _query_context_rows(conn, session: db.SessionRow) -> tuple | Exception:
    """Return (admissions, lineage, archived count), or the first error."""
    admissions = db.query_admissions(conn, session.id)
    if isinstance(admissions, Exception):
        return admissions
    lineage = db.query_lineage(conn, session.id)
    if isinstance(lineage, Exception):
        return lineage
    archived = db.query_archived_count(conn, session.id)
    if isinstance(archived, Exception):
        return archived
    return (admissions, lineage, archived)


def _query_blobs(conn, session: db.SessionRow) -> tuple | Exception:
    """Return (system prompt, tool pin) resolved from their hashes, or the
    first error. Either is None when the session stored no hash.
    """
    system_prompt = db.query_blob(conn, session.system_prompt_hash)
    if isinstance(system_prompt, Exception):
        return system_prompt
    tool_pin = db.query_blob(conn, session.tool_names)
    if isinstance(tool_pin, Exception):
        return tool_pin
    return (system_prompt, tool_pin)


def _telemetry(session: db.SessionRow, rows: tuple, blobs: tuple) -> metrics.Telemetry:
    """Return rows and blobs assembled into a Telemetry."""
    messages, usage, admissions, lineage, archived = rows
    system_prompt, tool_pin = blobs
    return metrics.Telemetry(
        session=session, messages=messages, usage=usage, admissions=admissions,
        lineage_session_ids=lineage, archived_message_count=archived,
        system_prompt=system_prompt, tool_pin_blob=tool_pin,
    )
