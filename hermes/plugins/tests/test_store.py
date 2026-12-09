# (C) %COMPANY%
"""Tests for forensics_engine/store.py."""

import json
import tempfile
import unittest

from forensics_engine import semantics, store
from forensics_engine.records import Record
from pathlib import Path

# CONSTS
SOURCE = store.Source("data/a.xml", "", "winevt", store.STATUS_PARSED, "", 10, 0, 0)
RECORD = Record(1.0, "1970-01-01T00:00:01.000000Z", "HOST-A.example.test",
                "winevt:Microsoft-Windows-Sysmon:1", "#EventRecordID=7",
                (("CommandLine", "x --y"), ("Image", "C:\\x.exe")))


# TYPES
class CaseDbPathTest(unittest.TestCase):
    """Tests for case_db_path."""

    def test_layout(self) -> None:
        """The database lives at <data>/cases/<session>/case.db."""
        self.assertEqual(store.case_db_path(Path("/d"), "20261209_230207_228e79"),
                         Path("/d/cases/20261209_230207_228e79/case.db"))

    def test_unsafe_session_ids_are_refused(self) -> None:
        """Traversal, separators and empty ids never become paths."""
        for session_id in ("..", "../x", "a/b", "", ".hidden"):
            self.assertIsInstance(store.case_db_path(Path("/d"), session_id), Exception, session_id)


class DatabaseTest(unittest.TestCase):
    """Tests for open_db and the source/event functions."""

    def setUp(self) -> None:
        """A fresh database in a temporary directory."""
        self.temp = tempfile.TemporaryDirectory()
        self.conn = store.open_db(Path(self.temp.name) / "cases" / "s1" / "case.db")

    def tearDown(self) -> None:
        """Close and remove the database."""
        self.conn.close()
        self.temp.cleanup()

    def test_schema_is_created(self) -> None:
        """All four tables exist."""
        names = {row[0] for row in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(names, {"sources", "events", "queries", "shown"})

    def test_sources_round_trip(self) -> None:
        """A source goes in and comes back unchanged; has_sources flips to True."""
        self.assertFalse(store.has_sources(self.conn))
        store.add_source(self.conn, SOURCE)
        self.assertEqual(store.list_sources(self.conn), (SOURCE,))
        self.assertTrue(store.has_sources(self.conn))

    def test_finish_source_updates_counts(self) -> None:
        """finish_source records counts and the unparsed-reason summary."""
        source_id = store.add_source(self.conn, SOURCE)
        store.finish_source(self.conn, source_id, 5, 2, "bad_time:2")
        got = store.list_sources(self.conn)[0]
        self.assertEqual((got.records, got.unparsed, got.reason), (5, 2, "bad_time:2"))

    def test_events_are_stored(self) -> None:
        """add_events stores rows built by event_row."""
        source_id = store.add_source(self.conn, SOURCE)
        self.assertEqual(store.add_events(self.conn, (store.event_row(source_id, RECORD),)), 1)
        (count,) = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()
        self.assertEqual(count, 1)


class EventRowTest(unittest.TestCase):
    """Tests for event_row."""

    def test_derived_columns(self) -> None:
        """Category and summary are derived; every field is kept as JSON."""
        row = store.event_row(3, RECORD)
        self.assertEqual(row[0], 3)
        self.assertEqual(row[4], semantics.PROCESS)
        self.assertEqual(row[7], "Image=C:\\x.exe CommandLine=x --y")
        self.assertEqual(json.loads(row[8]), dict(RECORD.fields))


if __name__ == "__main__":
    unittest.main()
