# (C) %COMPANY%
"""Tests for the dashboard back end (forensics/dashboard/plugin_api.py).

FastAPI is part of Hermes, not of the system Python: these tests skip
without it. Run them with Hermes's Python to include them.
"""

import importlib.util
import os
import tempfile
import time
import unittest

from forensics_engine import query, store
from forensics_engine.records import Record
from pathlib import Path
from unittest import mock

# CONSTS
API_FILE = Path(__file__).resolve().parents[1] / "forensics" / "dashboard" / "plugin_api.py"
HAS_FASTAPI = importlib.util.find_spec("fastapi") is not None
SOURCE = store.Source("data/a.xml", "", "winevt", store.STATUS_PARSED, "", 1, 0, 0)
RECORD = Record(1.0, "1970-01-01T00:00:01.000000Z", "HOST-A", "winevt:P:1", "#EventRecordID=1", (("Image", "a.exe"),))


# TYPES
@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (run with Hermes's Python)")
class PluginApiTest(unittest.TestCase):
    """Tests for get_view and case selection."""

    def setUp(self) -> None:
        """Load plugin_api standalone, as the dashboard does, against a temporary data dir."""
        spec = importlib.util.spec_from_file_location("hermes_dashboard_plugin_forensics", API_FILE)
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name)
        patch = mock.patch.object(self.api, "data_dir", return_value=self.data)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.temp.cleanup)

    def make_case(self, name: str) -> object:
        """A case with one event and one logged search; returns its open connection."""
        conn = store.open_db(self.data / "cases" / name / "case.db")
        source_id = store.add_source(conn, SOURCE)
        store.add_events(conn, (store.event_row(source_id, RECORD),))
        conn.commit()
        query.run(conn, query.ACTION_SEARCH, query.Query())
        self.addCleanup(conn.close)
        return conn

    def test_no_case_yet(self) -> None:
        """Before any investigation the tab shows a message."""
        result = self.api.get_view()
        self.assertIsNone(result["case"])
        self.assertIn("No investigation yet", result["html"])

    def test_html_only_when_changed(self) -> None:
        """A first call gets HTML; repeating its case and version gets none; a new query does."""
        conn = self.make_case("s1")
        first = self.api.get_view()
        self.assertEqual((first["case"], first["version"]), ("s1", 1))
        self.assertIn("<circle", first["html"])
        self.assertIsNone(self.api.get_view(case="s1", version=1)["html"])
        query.run(conn, query.ACTION_SEARCH, query.Query())
        self.assertEqual(self.api.get_view(case="s1", version=1)["version"], 2)

    def test_most_recently_changed_case_wins(self) -> None:
        """The case whose database or log changed last is shown."""
        self.make_case("old")
        self.make_case("new")
        past = time.time() - 100
        for path in (self.data / "cases" / "old").iterdir():
            os.utime(path, (past, past))
        self.assertEqual(self.api.get_view()["case"], "new")

    def test_errors_are_shown_not_raised(self) -> None:
        """A failure inside the route becomes a message in the tab."""
        with mock.patch.object(self.api, "current_view", side_effect=RuntimeError("boom")):
            result = self.api.get_view()
        self.assertIn("could not be read", result["html"])


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
