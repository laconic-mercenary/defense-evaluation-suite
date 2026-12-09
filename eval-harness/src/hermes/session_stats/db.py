# (C) %COMPANY%
"""All SQLite access for session_stats: the only file that imports sqlite3."""

import json
import logging
import sqlite3

from dataclasses import dataclass

# CONSTS
LOGGER = logging.getLogger(__name__)
CONTENT_JSON_PREFIX = "\x00json:"  # Hermes's own sentinel (hermes_state.py); a null byte, not a bare string
READ_ONLY_URI_FORMAT = "file:{path}?mode=ro"
ARCHIVED_ACTIVE_VALUE = 0  # messages.active of a row taken out of the model context
ARCHIVED_COMPACTED_VALUE = 1  # messages.compacted of a row compaction archived
SESSION_COLUMNS = (
    "id", "started_at", "ended_at", "end_reason", "message_count", "tool_call_count",
    "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "reasoning_tokens",
    "api_call_count", "estimated_cost_usd", "actual_cost_usd", "model", "model_config",
    "system_prompt_hash", "tool_names", "parent_session_id", "rewind_count",
    "compression_fallback_streak", "compression_ineffective_count", "compression_overload_streak",
    "compression_failure_error", "prompt_cache_clock", "profile_name", "source", "created_source",
    "cwd", "git_branch", "git_repo_root",
)
MESSAGE_COLUMNS = (
    "id", "role", "content", "tool_calls", "tool_name", "tool_call_id", "timestamp", "finish_reason",
    "display_kind", "display_metadata", "display_order", "active", "compacted", "token_count",
)
USAGE_COLUMNS = (
    "model", "task", "billing_provider", "api_call_count", "input_tokens", "output_tokens",
    "cache_read_tokens", "cache_write_tokens", "reasoning_tokens", "estimated_cost_usd",
    "actual_cost_usd", "cost_status", "cost_source",
)
ADMISSION_COLUMNS = ("intent", "status", "outcome")
SELECT_SESSION_BY_ID_SQL = f"SELECT {', '.join(SESSION_COLUMNS)} FROM sessions WHERE id = ?"
# Overlap, not containment: `started_at <= end_time AND ended_at >= start_time`, with a NULL
# ended_at (session still running, or ended without a clean finalize) treated as open-ended
# rather than excluded -- plain "ended_at <= ?" would silently drop exactly those rows, since
# SQL's `NULL <= x` is NULL, not true.
SELECT_SESSIONS_BY_WINDOW_SQL = (
    f"SELECT {', '.join(SESSION_COLUMNS)} FROM sessions WHERE started_at <= ? AND (ended_at IS NULL OR ended_at >= ?)"
)
# COALESCE(display_order, id): display_order is the transcript's own order and the one the gaps
# between rows must be read in; id is the insert order, which only coincides with it.
SELECT_MESSAGES_SQL = (
    f"SELECT {', '.join(MESSAGE_COLUMNS)} FROM messages WHERE session_id = ? ORDER BY COALESCE(display_order, id)"
)
# Per (model, task) usage: the only place agent spend can be told apart from the runtime's own
# auxiliary calls (cache_warm, title_generation), which the sessions row folds into one total.
SELECT_USAGE_SQL = f"SELECT {', '.join(USAGE_COLUMNS)} FROM session_model_usage WHERE session_id = ?"
# system_prompts is content-addressed and holds both system prompts and tool pins; sessions
# .system_prompt_hash and .tool_names are hashes into it.
SELECT_BLOB_SQL = "SELECT prompt FROM system_prompts WHERE hash = ?"
SELECT_ADMISSIONS_SQL = (
    f"SELECT {', '.join(ADMISSION_COLUMNS)} FROM session_admissions WHERE target_session_id = ?"
)
SELECT_ARCHIVED_COUNT_SQL = (
    "SELECT COUNT(*) FROM messages WHERE session_id = ? AND active = ? AND compacted = ?"
)
# A delegating run puts its subagent in a child sessions row, so the closure says whether the
# named session is the whole run or only part of it.
SELECT_LINEAGE_SQL = """
WITH RECURSIVE run(id) AS (
    SELECT id FROM sessions WHERE id = ?
    UNION
    SELECT s.id FROM sessions s JOIN run r ON s.parent_session_id = r.id
)
SELECT id FROM run ORDER BY id
"""


# TYPES
@dataclass(frozen=True)
class SessionRow:
    """One row of the sessions table, the fields session_stats reports."""

    id: str
    started_at: float
    ended_at: float | None
    end_reason: str | None
    message_count: int
    tool_call_count: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    api_call_count: int
    estimated_cost_usd: float | None
    actual_cost_usd: float | None
    model: str | None
    model_config: str | None
    system_prompt_hash: str | None
    tool_names: str | None
    parent_session_id: str | None
    rewind_count: int
    compression_fallback_streak: int
    compression_ineffective_count: int
    compression_overload_streak: int
    compression_failure_error: str | None
    prompt_cache_clock: str | None
    profile_name: str | None
    source: str | None
    created_source: str | None
    cwd: str | None
    git_branch: str | None
    git_repo_root: str | None


@dataclass(frozen=True)
class MessageRow:
    """One row of the messages table, content decoded."""

    id: int
    role: str
    content: str
    tool_calls: str | None
    tool_name: str | None
    tool_call_id: str | None
    timestamp: float
    finish_reason: str | None
    display_kind: str | None
    display_metadata: str | None
    display_order: int | None
    active: int
    compacted: int
    token_count: int | None


@dataclass(frozen=True)
class UsageRow:
    """One row of session_model_usage: one (model, task) pair's spend."""

    model: str
    task: str
    billing_provider: str
    api_call_count: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    estimated_cost_usd: float | None
    actual_cost_usd: float | None
    cost_status: str | None
    cost_source: str | None


@dataclass(frozen=True)
class AdmissionRow:
    """One row of session_admissions: one submission into the session."""

    intent: str
    status: str
    outcome: str | None


# PUBLIC FUNCTIONS
def open_db(path: str) -> sqlite3.Connection | Exception:
    """Return a read-only connection to the state.db at path, or the error.

    Read-only on purpose: this tool only ever reads telemetry after the
    fact and must never write to a database a live Hermes process might
    still hold open. Verified against a running gateway: mode=ro reads
    through the write-ahead log without touching it.
    """
    LOGGER.debug("open_db(%s)", path)
    try:
        return sqlite3.connect(READ_ONLY_URI_FORMAT.format(path=path), uri=True)
    except sqlite3.Error as e:
        LOGGER.error("cannot open database %s", path, exc_info=e)
        return e


def close_db(conn: sqlite3.Connection) -> None:
    """Close conn."""
    LOGGER.debug("close_db()")
    conn.close()


def query_session_by_id(conn: sqlite3.Connection, session_id: str) -> SessionRow | None | Exception:
    """Return the session row with id session_id, or None if it doesn't
    exist, or the error. Does not filter by time window -- see resolve.py.
    """
    LOGGER.debug("query_session_by_id(%s)", session_id)
    rows = _run_query(conn, SELECT_SESSION_BY_ID_SQL, (session_id,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query session %s", session_id)
        return rows
    return _row_to_session(rows[0]) if rows else None


def query_sessions_by_window(
    conn: sqlite3.Connection, start_time: float, end_time: float
) -> tuple[SessionRow, ...] | Exception:
    """Return every session row whose lifetime overlaps [start_time, end_time]
    at all, or the error. A session with no ended_at yet (still running, or
    ended without a clean finalize) counts as open-ended, not excluded.
    """
    LOGGER.debug("query_sessions_by_window(%s, %s)", start_time, end_time)
    rows = _run_query(conn, SELECT_SESSIONS_BY_WINDOW_SQL, (end_time, start_time))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query sessions in window [%s, %s]", start_time, end_time)
        return rows
    return tuple(_row_to_session(row) for row in rows)


def query_messages(conn: sqlite3.Connection, session_id: str) -> tuple[MessageRow, ...] | Exception:
    """Return every message row for session_id, in transcript order, or the
    error. Rows archived by compaction are included: they are the evidence
    for the context-pressure metric, and filtering them would undercount
    every other message-derived number.
    """
    LOGGER.debug("query_messages(%s)", session_id)
    rows = _run_query(conn, SELECT_MESSAGES_SQL, (session_id,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query messages for session %s", session_id)
        return rows
    return tuple(_row_to_message(row) for row in rows)


def query_usage(conn: sqlite3.Connection, session_id: str) -> tuple[UsageRow, ...] | Exception:
    """Return every session_model_usage row for session_id, or the error.
    An empty result is normal: a session whose turns all failed never
    recorded usage.
    """
    LOGGER.debug("query_usage(%s)", session_id)
    rows = _run_query(conn, SELECT_USAGE_SQL, (session_id,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query model usage for session %s", session_id)
        return rows
    return tuple(UsageRow(**dict(zip(USAGE_COLUMNS, row))) for row in rows)


def query_admissions(conn: sqlite3.Connection, session_id: str) -> tuple[AdmissionRow, ...] | Exception:
    """Return every session_admissions row targeting session_id, or the error."""
    LOGGER.debug("query_admissions(%s)", session_id)
    rows = _run_query(conn, SELECT_ADMISSIONS_SQL, (session_id,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query admissions for session %s", session_id)
        return rows
    return tuple(AdmissionRow(**dict(zip(ADMISSION_COLUMNS, row))) for row in rows)


def query_blob(conn: sqlite3.Connection, content_hash: str | None) -> str | None | Exception:
    """Return the system_prompts text stored under content_hash, None if
    content_hash is unset or unknown, or the error.
    """
    LOGGER.debug("query_blob(%s)", content_hash)
    if not content_hash:
        return None
    rows = _run_query(conn, SELECT_BLOB_SQL, (content_hash,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query stored blob %s", content_hash)
        return rows
    return rows[0][0] if rows else None


def query_archived_count(conn: sqlite3.Connection, session_id: str) -> int | Exception:
    """Return how many of session_id's messages compaction took out of the
    model context, or the error.
    """
    LOGGER.debug("query_archived_count(%s)", session_id)
    params = (session_id, ARCHIVED_ACTIVE_VALUE, ARCHIVED_COMPACTED_VALUE)
    rows = _run_query(conn, SELECT_ARCHIVED_COUNT_SQL, params)
    if isinstance(rows, Exception):
        LOGGER.error("cannot count archived messages for session %s", session_id)
        return rows
    return int(rows[0][0])


def query_lineage(conn: sqlite3.Connection, session_id: str) -> tuple[str, ...] | Exception:
    """Return session_id and every session descended from it, or the error.

    More than one id means the run continued in another session row -- a
    delegated subagent, a branch or a reset -- whose tokens and tool calls
    are not in this session's own numbers.
    """
    LOGGER.debug("query_lineage(%s)", session_id)
    rows = _run_query(conn, SELECT_LINEAGE_SQL, (session_id,))
    if isinstance(rows, Exception):
        LOGGER.error("cannot query lineage of session %s", session_id)
        return rows
    return tuple(row[0] for row in rows)


def decode_content(raw: str | None) -> str:
    """Return raw with Hermes's JSON-content sentinel decoded, or "" for None.

    Plain text was stored as-is; structured (multimodal) content was stored
    JSON-encoded behind CONTENT_JSON_PREFIX, and a literal string that
    itself starts with the sentinel was double-encoded by the write path.
    Both decode to one round of json.loads; a string result is returned as
    itself, so the double-encoded literal comes back verbatim as Hermes
    returns it. Malformed JSON falls back to the raw string, which is also
    what Hermes's read path does.
    """
    if raw is None:
        return ""
    if not raw.startswith(CONTENT_JSON_PREFIX):
        return raw
    return _decode_sentinel_content(raw)


# PRIVATE FUNCTIONS
def _decode_sentinel_content(raw: str) -> str:
    """Return the content behind CONTENT_JSON_PREFIX, or raw if it is malformed."""
    try:
        decoded = json.loads(raw[len(CONTENT_JSON_PREFIX):])
    except (ValueError, TypeError) as e:
        LOGGER.warning("cannot decode JSON content, returning raw string", exc_info=e)
        return raw
    return decoded if isinstance(decoded, str) else json.dumps(decoded, ensure_ascii=False)


def _run_query(conn: sqlite3.Connection, sql: str, params: tuple) -> list[tuple] | Exception:
    """Return every row from sql, or the error."""
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.Error as e:
        LOGGER.error("query failed", exc_info=e)
        return e


def _row_to_session(row: tuple) -> SessionRow:
    """Return row (in SESSION_COLUMNS order) as a SessionRow."""
    return SessionRow(**dict(zip(SESSION_COLUMNS, row)))


def _row_to_message(row: tuple) -> MessageRow:
    """Return row (in MESSAGE_COLUMNS order) as a MessageRow, content decoded."""
    fields = dict(zip(MESSAGE_COLUMNS, row))
    fields["content"] = decode_content(fields["content"])
    return MessageRow(**fields)
