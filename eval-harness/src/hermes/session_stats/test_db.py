# (C) %COMPANY%
"""Tests for db.py."""

import db
import json
import os
import sqlite3
import tempfile
import unittest

# CONSTS
CREATE_SESSIONS_SQL = """CREATE TABLE sessions (
    id TEXT PRIMARY KEY, started_at REAL NOT NULL, ended_at REAL, end_reason TEXT,
    message_count INTEGER DEFAULT 0, tool_call_count INTEGER DEFAULT 0,
    input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
    cache_read_tokens INTEGER DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0,
    reasoning_tokens INTEGER DEFAULT 0, api_call_count INTEGER DEFAULT 0,
    estimated_cost_usd REAL, actual_cost_usd REAL, model TEXT, model_config TEXT,
    system_prompt_hash TEXT, tool_names TEXT, parent_session_id TEXT,
    rewind_count INTEGER DEFAULT 0, compression_fallback_streak INTEGER DEFAULT 0,
    compression_ineffective_count INTEGER DEFAULT 0, compression_overload_streak INTEGER DEFAULT 0,
    compression_failure_error TEXT, prompt_cache_clock TEXT, profile_name TEXT, source TEXT,
    created_source TEXT, cwd TEXT, git_branch TEXT, git_repo_root TEXT
)"""
CREATE_MESSAGES_SQL = """CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT,
    tool_calls TEXT, tool_name TEXT, tool_call_id TEXT, timestamp REAL NOT NULL, finish_reason TEXT,
    display_kind TEXT, display_metadata TEXT, display_order INTEGER, active INTEGER DEFAULT 1,
    compacted INTEGER DEFAULT 0, token_count INTEGER
)"""
CREATE_USAGE_SQL = """CREATE TABLE session_model_usage (
    session_id TEXT NOT NULL, model TEXT NOT NULL, task TEXT NOT NULL DEFAULT '',
    billing_provider TEXT NOT NULL DEFAULT '', api_call_count INTEGER DEFAULT 0,
    input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
    cache_read_tokens INTEGER DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0,
    reasoning_tokens INTEGER DEFAULT 0, estimated_cost_usd REAL, actual_cost_usd REAL,
    cost_status TEXT, cost_source TEXT
)"""
CREATE_ADMISSIONS_SQL = """CREATE TABLE session_admissions (
    admission_id TEXT PRIMARY KEY, target_session_id TEXT NOT NULL, intent TEXT NOT NULL,
    status TEXT NOT NULL, outcome TEXT
)"""
CREATE_PROMPTS_SQL = "CREATE TABLE system_prompts (hash TEXT PRIMARY KEY, prompt TEXT NOT NULL)"
INSERT_SESSION_SQL = """INSERT INTO sessions (
    id, started_at, ended_at, end_reason, message_count, tool_call_count, input_tokens,
    output_tokens, api_call_count, estimated_cost_usd, model, parent_session_id, cwd
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
INSERT_MESSAGE_SQL = """INSERT INTO messages (
    session_id, role, content, tool_calls, tool_name, tool_call_id, timestamp, finish_reason,
    display_kind, display_metadata, display_order, active, compacted
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
INSERT_USAGE_SQL = """INSERT INTO session_model_usage (
    session_id, model, task, billing_provider, api_call_count, input_tokens, output_tokens,
    estimated_cost_usd, cost_status, cost_source
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
INSERT_ADMISSION_SQL = (
    "INSERT INTO session_admissions (admission_id, target_session_id, intent, status, outcome) "
    "VALUES (?, ?, ?, ?, ?)"
)
INSERT_PROMPT_SQL = "INSERT INTO system_prompts (hash, prompt) VALUES (?, ?)"
SESSION_ID = "session-1"
OTHER_SESSION_ID = "session-2"
CHILD_SESSION_ID = "session-child"
MODEL = "test-model"
CWD = "/case"


# PRIVATE FUNCTIONS
def _session_values(
    session_id: str = SESSION_ID, started_at: float = 100.0, ended_at: float | None = 200.0,
    parent: str | None = None,
) -> tuple:
    """Return one INSERT_SESSION_SQL parameter tuple."""
    return (session_id, started_at, ended_at, "agent_close", 2, 1, 10, 20, 2, 0.01, MODEL, parent, CWD)


def _message_values(
    role: str, timestamp: float, content: str | None = None, display_order: int | None = None,
    display_kind: str | None = None, display_metadata: str | None = None,
    active: int = 1, compacted: int = 0, tool_name: str | None = None,
) -> tuple:
    """Return one INSERT_MESSAGE_SQL parameter tuple."""
    return (
        SESSION_ID, role, content, None, tool_name, None, timestamp, None,
        display_kind, display_metadata, display_order, active, compacted,
    )


# TYPES
class DbTestCase(unittest.TestCase):
    """Base class: builds a real, on-disk SQLite fixture with the real schema."""

    def setUp(self) -> None:
        """Create a temp db file with every table session_stats reads, and one session."""
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        setup_conn = sqlite3.connect(self.path)
        for statement in (CREATE_SESSIONS_SQL, CREATE_MESSAGES_SQL, CREATE_USAGE_SQL,
                          CREATE_ADMISSIONS_SQL, CREATE_PROMPTS_SQL):
            setup_conn.execute(statement)
        setup_conn.execute(INSERT_SESSION_SQL, _session_values())
        setup_conn.commit()
        setup_conn.close()

    def tearDown(self) -> None:
        """Remove the temp db file."""
        os.unlink(self.path)

    def write(self, sql: str, params: tuple) -> None:
        """Insert one fixture row through a separate writable connection."""
        conn = sqlite3.connect(self.path)
        conn.execute(sql, params)
        conn.commit()
        conn.close()

    def read(self, call, *args):
        """Run call(conn, *args) on a read-only connection and return its result."""
        conn = db.open_db(self.path)
        try:
            return call(conn, *args)
        finally:
            db.close_db(conn)


class OpenDbTest(DbTestCase):
    """Tests for open_db / close_db."""

    def test_open_existing_file(self) -> None:
        """A real file opens successfully, read-only."""
        conn = db.open_db(self.path)
        self.assertNotIsInstance(conn, Exception)
        db.close_db(conn)

    def test_open_missing_file(self) -> None:
        """mode=ro on a nonexistent file is an error, not a silently-created one."""
        result = db.open_db("/no/such/directory/missing.db")
        self.assertIsInstance(result, Exception)


class QuerySessionByIdTest(DbTestCase):
    """Tests for query_session_by_id."""

    def test_found(self) -> None:
        """An existing session id returns its row, unfiltered by time."""
        row = self.read(db.query_session_by_id, SESSION_ID)
        self.assertEqual(row.id, SESSION_ID)
        self.assertEqual(row.input_tokens, 10)
        self.assertEqual(row.model, MODEL)

    def test_provenance_columns_are_selected(self) -> None:
        """The columns the provenance metrics need come back on the row."""
        row = self.read(db.query_session_by_id, SESSION_ID)
        self.assertEqual(row.end_reason, "agent_close")
        self.assertEqual(row.rewind_count, 0)
        self.assertEqual(row.cwd, CWD)

    def test_not_found(self) -> None:
        """An unknown session id returns None, not an error."""
        row = self.read(db.query_session_by_id, "no-such-session")
        self.assertIsNone(row)


class QuerySessionsByWindowTest(DbTestCase):
    """Tests for query_sessions_by_window."""

    def test_one_match(self) -> None:
        """A window covering the fixture session returns exactly it."""
        rows = self.read(db.query_sessions_by_window, 50.0, 250.0)
        self.assertEqual([row.id for row in rows], [SESSION_ID])

    def test_no_match(self) -> None:
        """A window that doesn't cover the fixture session returns empty."""
        rows = self.read(db.query_sessions_by_window, 1000.0, 2000.0)
        self.assertEqual(rows, ())

    def test_multiple_matches(self) -> None:
        """Two sessions in the same window both come back."""
        self.write(INSERT_SESSION_SQL, _session_values(OTHER_SESSION_ID, 110.0, 190.0))
        rows = self.read(db.query_sessions_by_window, 50.0, 250.0)
        self.assertEqual({row.id for row in rows}, {SESSION_ID, OTHER_SESSION_ID})

    def test_still_running_session_matches(self) -> None:
        """A session with no ended_at yet (still running, or ended without a
        clean finalize) is found, not silently excluded by a NULL comparison.
        Window chosen well after the base fixture's own ended_at (200) so
        only the still-running session overlaps it.
        """
        self.write(INSERT_SESSION_SQL, _session_values(OTHER_SESSION_ID, 210.0, None))
        rows = self.read(db.query_sessions_by_window, 215.0, 220.0)
        self.assertEqual([row.id for row in rows], [OTHER_SESSION_ID])

    def test_still_running_session_started_after_window_does_not_match(self) -> None:
        """An open-ended session is still bounded by its own started_at --
        'open-ended' means no known end, not 'matches every window'.
        """
        self.write(INSERT_SESSION_SQL, _session_values(OTHER_SESSION_ID, 500.0, None))
        rows = self.read(db.query_sessions_by_window, 50.0, 250.0)
        self.assertEqual([row.id for row in rows], [SESSION_ID])


class QueryMessagesTest(DbTestCase):
    """Tests for query_messages."""

    def test_messages_in_order_with_content_decoded(self) -> None:
        """Messages come back in order, with JSON-sentinel content decoded."""
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 101.0, "hello", display_order=1))
        encoded = db.CONTENT_JSON_PREFIX + json.dumps([{"type": "text", "text": "hi"}])
        self.write(INSERT_MESSAGE_SQL, _message_values("assistant", 102.0, encoded, display_order=2))
        rows = self.read(db.query_messages, SESSION_ID)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].content, "hello")
        self.assertEqual(json.loads(rows[1].content), [{"type": "text", "text": "hi"}])

    def test_display_order_beats_insert_order(self) -> None:
        """Transcript order comes from display_order, not from the row id."""
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 101.0, "second", display_order=2))
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 102.0, "first", display_order=1))
        rows = self.read(db.query_messages, SESSION_ID)
        self.assertEqual([row.content for row in rows], ["first", "second"])

    def test_rows_without_display_order_fall_back_to_id(self) -> None:
        """A NULL display_order orders by id rather than dropping the row."""
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 101.0, "only"))
        rows = self.read(db.query_messages, SESSION_ID)
        self.assertEqual([row.content for row in rows], ["only"])

    def test_archived_rows_are_included(self) -> None:
        """A row compaction took out of context is still returned: filtering
        it would undercount every message-derived metric.
        """
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 101.0, "kept", display_order=1))
        self.write(
            INSERT_MESSAGE_SQL,
            _message_values("user", 102.0, "archived", display_order=2, active=0, compacted=1),
        )
        rows = self.read(db.query_messages, SESSION_ID)
        self.assertEqual(len(rows), 2)


class QueryUsageTest(DbTestCase):
    """Tests for query_usage."""

    def test_rows_per_task(self) -> None:
        """Each (model, task) row comes back with its own totals."""
        self.write(INSERT_USAGE_SQL, (SESSION_ID, MODEL, "", "anthropic", 13, 26, 14645, 0.92, "estimated", "docs"))
        self.write(INSERT_USAGE_SQL, (SESSION_ID, MODEL, "cache_warm", "anthropic", 3, 6, 3, 0.08, "estimated", "docs"))
        rows = self.read(db.query_usage, SESSION_ID)
        self.assertEqual({row.task for row in rows}, {"", "cache_warm"})

    def test_no_usage_is_empty_not_an_error(self) -> None:
        """A session that never recorded usage returns (), not an Exception."""
        rows = self.read(db.query_usage, SESSION_ID)
        self.assertEqual(rows, ())


class QueryAdmissionsTest(DbTestCase):
    """Tests for query_admissions."""

    def test_rows_for_the_target_session(self) -> None:
        """Admissions are matched on target_session_id."""
        self.write(INSERT_ADMISSION_SQL, ("adm-1", SESSION_ID, "queue", "terminal", "completed"))
        self.write(INSERT_ADMISSION_SQL, ("adm-2", OTHER_SESSION_ID, "steer", "terminal", "completed"))
        rows = self.read(db.query_admissions, SESSION_ID)
        self.assertEqual([row.intent for row in rows], ["queue"])


class QueryBlobTest(DbTestCase):
    """Tests for query_blob."""

    def test_resolves_a_stored_hash(self) -> None:
        """A known content hash returns its stored text."""
        self.write(INSERT_PROMPT_SQL, ("hash-1", "## Skills"))
        self.assertEqual(self.read(db.query_blob, "hash-1"), "## Skills")

    def test_unknown_hash_is_none(self) -> None:
        """An unknown hash returns None, not an error."""
        self.assertIsNone(self.read(db.query_blob, "hash-missing"))

    def test_unset_hash_is_none_without_a_query(self) -> None:
        """A session with no hash stored returns None."""
        self.assertIsNone(self.read(db.query_blob, None))


class QueryArchivedCountTest(DbTestCase):
    """Tests for query_archived_count."""

    def test_counts_only_compaction_archived_rows(self) -> None:
        """Only rows with active=0 and compacted=1 count as taken out of context."""
        self.write(INSERT_MESSAGE_SQL, _message_values("user", 101.0, "live", display_order=1))
        self.write(
            INSERT_MESSAGE_SQL,
            _message_values("user", 102.0, "archived", display_order=2, active=0, compacted=1),
        )
        self.write(
            INSERT_MESSAGE_SQL,
            _message_values("user", 103.0, "rewound", display_order=3, active=0, compacted=0),
        )
        self.assertEqual(self.read(db.query_archived_count, SESSION_ID), 1)


class QueryLineageTest(DbTestCase):
    """Tests for query_lineage."""

    def test_session_without_children_is_alone(self) -> None:
        """A session nothing descends from is the whole run."""
        self.assertEqual(self.read(db.query_lineage, SESSION_ID), (SESSION_ID,))

    def test_child_sessions_are_included(self) -> None:
        """A delegated or branched child session is part of the closure."""
        self.write(INSERT_SESSION_SQL, _session_values(CHILD_SESSION_ID, 120.0, 180.0, parent=SESSION_ID))
        self.assertEqual(set(self.read(db.query_lineage, SESSION_ID)), {SESSION_ID, CHILD_SESSION_ID})

    def test_grandchildren_are_included(self) -> None:
        """The closure is recursive, not one level deep."""
        self.write(INSERT_SESSION_SQL, _session_values(CHILD_SESSION_ID, 120.0, 180.0, parent=SESSION_ID))
        self.write(INSERT_SESSION_SQL, _session_values("session-grandchild", 130.0, 170.0, parent=CHILD_SESSION_ID))
        self.assertEqual(len(self.read(db.query_lineage, SESSION_ID)), 3)


class DecodeContentTest(unittest.TestCase):
    """Tests for decode_content."""

    def test_none(self) -> None:
        """None decodes to an empty string."""
        self.assertEqual(db.decode_content(None), "")

    def test_plain_text(self) -> None:
        """Plain text passes through unchanged."""
        self.assertEqual(db.decode_content("hello"), "hello")

    def test_json_encoded(self) -> None:
        """Sentinel-prefixed JSON decodes to its structured form."""
        encoded = db.CONTENT_JSON_PREFIX + json.dumps({"a": 1})
        self.assertEqual(json.loads(db.decode_content(encoded)), {"a": 1})

    def test_double_encoded_literal_round_trips(self) -> None:
        """A literal string that itself starts with the sentinel was
        double-encoded on write, and comes back verbatim -- the same string
        Hermes's own read path returns, not a re-quoted one.
        """
        literal = db.CONTENT_JSON_PREFIX + "not really structured"
        stored = db.CONTENT_JSON_PREFIX + json.dumps(literal)
        self.assertEqual(db.decode_content(stored), literal)

    def test_malformed_json_falls_back_to_raw(self) -> None:
        """A sentinel prefix with invalid JSON after it returns the raw string."""
        broken = db.CONTENT_JSON_PREFIX + "{not valid json"
        self.assertEqual(db.decode_content(broken), broken)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
