# (C) %COMPANY%
"""Tests for forensics_engine/actions.py, on a small evidence directory."""

import shutil
import tempfile
import unittest

from forensics_engine import actions, store
from pathlib import Path

# CONSTS
FIXTURES = Path(__file__).parent / "fixtures"


# TYPES
class ActionsTest(unittest.TestCase):
    """Tests for run_action."""

    def setUp(self) -> None:
        """A run directory with one Windows event file and one Zeek log."""
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name) / "run"
        shutil.copytree(FIXTURES, self.base / "data")
        self.conn = store.open_db(Path(self.temp.name) / "case.db")

    def tearDown(self) -> None:
        """Close and remove everything."""
        self.conn.close()
        self.temp.cleanup()

    def run_action(self, action: str, **args: object) -> str:
        """Run an action and return its text."""
        return actions.run_action(self.conn, self.base, action, {"action": action, **args})

    def logged(self) -> list[tuple[str, int]]:
        """Logged queries as (action, returned)."""
        return self.conn.execute("SELECT action, returned FROM queries ORDER BY id").fetchall()

    def test_ingest_reports_sources_and_overview(self) -> None:
        """Ingest lists sources, then hosts, categories, kinds and the time span; it is logged."""
        text = self.run_action("ingest")
        self.assertIn("data/winevt_sample.xml", text)
        self.assertIn("hosts: ", text)
        self.assertIn("kinds: ", text)
        self.assertIn("sensor-a (", text)
        self.assertIn("time span: ", text)
        self.assertEqual(self.logged(), [("ingest", 0)])

    def test_search_before_ingest_indexes_first_and_says_so(self) -> None:
        """A search on an empty index ingests '.' first, logs both, and returns results."""
        text = self.run_action("search", limit=2)
        self.assertTrue(text.startswith("Nothing was indexed yet"))
        self.assertIn("search (no filters): showing 2 of", text)
        self.assertEqual(self.logged(), [("ingest", 0), ("search", 2)])

    def test_second_search_does_not_reingest(self) -> None:
        """Once indexed, a search goes straight to results."""
        self.run_action("ingest")
        self.assertTrue(self.run_action("search", limit=1).startswith("search"))

    def test_detail_shows_all_fields_and_logs_them(self) -> None:
        """detail returns every field of the requested events and logs them as shown."""
        self.run_action("ingest")
        text = self.run_action("detail", ids=[1])
        self.assertIn("detail: showing 1 of 1", text)
        self.assertIn("        EventRecordID: ", text)
        self.assertEqual(self.logged()[-1], ("detail", 1))

    def test_errors_are_returned_not_raised(self) -> None:
        """Bad input comes back as an Exception value with an actionable message."""
        self.assertIsInstance(self.run_action("explode"), ValueError)
        self.assertIsInstance(self.run_action("timeline", start="1970-01-01T00:00:00Z"), ValueError)
        self.assertIsInstance(self.run_action("ingest", root="../elsewhere"), Exception)
        self.assertIsInstance(self.run_action("ingest", root=["."]), ValueError)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
