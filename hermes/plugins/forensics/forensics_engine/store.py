# (C) %COMPANY%
"""The per-investigation SQLite database, `case.db` (doc/DESIGN.md §5).

One database per Hermes session, under the plugin's data directory, which
the caller passes in — this module never imports Hermes.
"""

import hashlib
import json
import logging
import re
import sqlite3
import time

from . import semantics, times
from .records import Record
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

# CONSTS
LOGGER = logging.getLogger(__name__)
CASES_DIR = "cases"
DB_NAME = "case.db"
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
ERROR_SESSION_ID = "session id is not a safe directory name"
STATUS_PARSED = "parsed"
STATUS_NOT_PARSED = "not_parsed"
STATUS_SKIPPED = "skipped"
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS sources (
        id INTEGER PRIMARY KEY, path TEXT NOT NULL, member TEXT NOT NULL,
        format TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
        size INTEGER NOT NULL, records INTEGER NOT NULL, unparsed INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id),
        ts REAL NOT NULL, ts_iso TEXT NOT NULL, host TEXT NOT NULL,
        category TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL,
        summary TEXT NOT NULL, fields TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS queries (
        id INTEGER PRIMARY KEY, ts_iso TEXT NOT NULL, action TEXT NOT NULL,
        params TEXT NOT NULL, returned INTEGER NOT NULL, total INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS shown (
        query_id INTEGER NOT NULL REFERENCES queries(id),
        event_id INTEGER NOT NULL REFERENCES events(id))""",
    "CREATE INDEX IF NOT EXISTS events_ts ON events(ts, id)",
    "CREATE INDEX IF NOT EXISTS events_host ON events(host, ts)",
    "CREATE INDEX IF NOT EXISTS events_category ON events(category, ts)",
    "CREATE INDEX IF NOT EXISTS shown_event ON shown(event_id)",
)
PRAGMA_WAL = "PRAGMA journal_mode=WAL"  # the dashboard reads while the agent writes
SQL_ADD_SOURCE = """INSERT INTO sources (path, member, format, status, reason, size,
    records, unparsed) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"""
SQL_ADD_EVENT = """INSERT INTO events (source_id, ts, ts_iso, host, category, kind, ref,
    summary, fields) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"""
SQL_FINISH_SOURCE = "UPDATE sources SET records = ?, unparsed = ?, reason = ? WHERE id = ?"
SQL_LIST_SOURCES = """SELECT path, member, format, status, reason, size, records, unparsed
    FROM sources ORDER BY id"""
SQL_COUNT_SOURCES = "SELECT COUNT(*) FROM sources"
SQL_ADD_QUERY = """INSERT INTO queries (ts_iso, action, params, returned, total)
    VALUES (?, ?, ?, ?, ?)"""
SQL_ADD_SHOWN = "INSERT INTO shown (query_id, event_id) VALUES (?, ?)"
SQL_PARSED_SOURCES = "SELECT id, path, member FROM sources WHERE status = ? AND records > 0 ORDER BY id"
SQL_SOURCE_EVENTS = "SELECT ts, host, kind, ref, fields FROM events WHERE source_id = ? ORDER BY id"
SQL_DELETE_EVENTS = "DELETE FROM events WHERE source_id = ?"
SQL_MARK_SKIPPED = "UPDATE sources SET status = ?, reason = ? WHERE id = ?"
ENCODING = "utf-8"
DIGEST_SEP = "\x1f"  # unit separator: cannot occur in JSON text unescaped
MEMBER_FORMAT = "{path}:{member}"


# TYPES
@dataclass(frozen=True)
class Source:
    """One input file or archive member, and what ingest made of it."""

    path: str
    member: str
    format: str
    status: str
    reason: str
    size: int
    records: int
    unparsed: int


# PUBLIC FUNCTIONS
def case_db_path(data_dir: Path, session_id: str) -> Path | Exception:
    """`<data_dir>/cases/<session_id>/case.db`; the session id must be a safe name."""
    LOGGER.debug("case_db_path(%s, %r)", data_dir, session_id)
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        LOGGER.error("cannot use session id %r as a directory name", session_id)
        return ValueError(ERROR_SESSION_ID)
    return data_dir / CASES_DIR / session_id / DB_NAME


def open_db(path: Path) -> sqlite3.Connection | Exception:
    """Open (creating if needed) a case database with its schema."""
    LOGGER.debug("open_db(%s)", path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        conn.execute(PRAGMA_WAL)
        for statement in SCHEMA:
            conn.execute(statement)
        conn.commit()
    except (OSError, sqlite3.Error) as err:
        LOGGER.error("cannot open case database %s", path, exc_info=err)
        return err
    return conn


def add_source(conn: sqlite3.Connection, source: Source) -> int | Exception:
    """Insert a source row and commit; return its id."""
    LOGGER.debug("add_source(%s, %s)", source.path, source.member)
    try:
        cursor = conn.execute(SQL_ADD_SOURCE, (
            source.path, source.member, source.format, source.status, source.reason,
            source.size, source.records, source.unparsed))
        conn.commit()
    except sqlite3.Error as err:
        LOGGER.error("cannot record source %s", source.path, exc_info=err)
        return err
    return cursor.lastrowid


def add_events(conn: sqlite3.Connection, rows: Iterable[tuple]) -> int | Exception:
    """Insert event rows (from `event_row`) without committing; return how many."""
    LOGGER.debug("add_events()")
    batch = tuple(rows)
    try:
        conn.executemany(SQL_ADD_EVENT, batch)
    except sqlite3.Error as err:
        LOGGER.error("cannot store %d events", len(batch), exc_info=err)
        return err
    return len(batch)


def finish_source(conn: sqlite3.Connection, source_id: int, records: int,
                  unparsed: int, reason: str) -> int | Exception:
    """Record a parsed source's counts and commit its events; return records."""
    LOGGER.debug("finish_source(%d, %d, %d)", source_id, records, unparsed)
    try:
        conn.execute(SQL_FINISH_SOURCE, (records, unparsed, reason, source_id))
        conn.commit()
    except sqlite3.Error as err:
        LOGGER.error("cannot finish source %d", source_id, exc_info=err)
        return err
    return records


def list_sources(conn: sqlite3.Connection) -> tuple[Source, ...] | Exception:
    """Every source, in ingest order."""
    LOGGER.debug("list_sources()")
    try:
        rows = conn.execute(SQL_LIST_SOURCES).fetchall()
    except sqlite3.Error as err:
        LOGGER.error("cannot list sources", exc_info=err)
        return err
    return tuple(Source(*row) for row in rows)


def has_sources(conn: sqlite3.Connection) -> bool | Exception:
    """True once anything has been ingested."""
    LOGGER.debug("has_sources()")
    try:
        (count,) = conn.execute(SQL_COUNT_SOURCES).fetchone()
    except sqlite3.Error as err:
        LOGGER.error("cannot count sources", exc_info=err)
        return err
    return count > 0


def add_query(conn: sqlite3.Connection, action: str, params: str,
              event_ids: tuple[int, ...], total: int) -> int | Exception:
    """Log one tool call and the events it returned, and commit; return the query id.

    `queries` and `shown` are what the dashboard tab draws from (doc/DESIGN.md §8).
    """
    LOGGER.debug("add_query(%s, %d shown, %d total)", action, len(event_ids), total)
    now = times.iso_from_epoch(time.time())
    if isinstance(now, Exception):
        return now
    try:
        cursor = conn.execute(SQL_ADD_QUERY, (now, action, params, len(event_ids), total))
        conn.executemany(SQL_ADD_SHOWN, ((cursor.lastrowid, i) for i in event_ids))
        conn.commit()
    except sqlite3.Error as err:
        LOGGER.error("cannot log %s query", action, exc_info=err)
        return err
    return cursor.lastrowid


def display_path(path: str, member: str) -> str:
    """How a source is named to people: `path`, or `path:member` inside an archive."""
    LOGGER.debug("display_path(%s, %s)", path, member)
    return MEMBER_FORMAT.format(path=path, member=member) if member else path


def parsed_sources(conn: sqlite3.Connection) -> tuple[tuple[int, str], ...] | Exception:
    """`(id, display path)` of every parsed source with records, in ingest order."""
    LOGGER.debug("parsed_sources()")
    try:
        rows = conn.execute(SQL_PARSED_SOURCES, (STATUS_PARSED,)).fetchall()
    except sqlite3.Error as err:
        LOGGER.error("cannot list parsed sources", exc_info=err)
        return err
    return tuple((source_id, display_path(path, member)) for source_id, path, member in rows)


def source_digest(conn: sqlite3.Connection, source_id: int) -> str | Exception:
    """SHA-256 over a source's stored records: equal for two copies of the same evidence."""
    LOGGER.debug("source_digest(%d)", source_id)
    digest = hashlib.sha256()
    try:
        for row in conn.execute(SQL_SOURCE_EVENTS, (source_id,)):
            digest.update((DIGEST_SEP.join(map(str, row)) + DIGEST_SEP).encode(ENCODING))
    except sqlite3.Error as err:
        LOGGER.error("cannot digest source %d", source_id, exc_info=err)
        return err
    return digest.hexdigest()


def mark_duplicate(conn: sqlite3.Connection, source_id: int, reason: str) -> int | Exception:
    """Drop a duplicate source's events and mark it skipped with `reason`; commit."""
    LOGGER.debug("mark_duplicate(%d)", source_id)
    try:
        conn.execute(SQL_DELETE_EVENTS, (source_id,))
        conn.execute(SQL_MARK_SKIPPED, (STATUS_SKIPPED, reason, source_id))
        conn.commit()
    except sqlite3.Error as err:
        LOGGER.error("cannot mark source %d as a duplicate", source_id, exc_info=err)
        return err
    return source_id


def event_row(source_id: int, record: Record) -> tuple:
    """The `events` row for a record: category and summary derived, all fields as JSON."""
    LOGGER.debug("event_row(%d, %s)", source_id, record.ref)
    fields = dict(record.fields)
    return (source_id, record.ts, record.ts_iso, record.host,
            semantics.category_of(record.kind), record.kind, record.ref,
            semantics.summary_of(fields), json.dumps(fields, ensure_ascii=False))
