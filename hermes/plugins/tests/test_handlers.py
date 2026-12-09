# (C) %COMPANY%
"""Tests for the Hermes boundary (forensics/handlers.py), without Hermes."""

import json
import shutil
import sys
import tempfile
import unittest

from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # makes the `forensics` package importable

from forensics import handlers, schemas  # noqa: E402

# CONSTS
FIXTURES = Path(__file__).parent / "fixtures"
SESSION = "20261209_000000_abcdef"


# TYPES
class HandlerTest(unittest.TestCase):
    """Tests for evidence_graph: JSON out, never raises, one database per session."""

    def setUp(self) -> None:
        """A run directory as the working directory, and a fake plugin data directory."""
        self.temp = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.temp.name) / "run"
        shutil.copytree(FIXTURES, self.run_dir / "data")
        self.data = Path(self.temp.name) / "plugin-data"
        patches = (mock.patch.object(handlers, "data_dir", return_value=self.data),
                   mock.patch.object(handlers.os, "getcwd", return_value=str(self.run_dir)))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.temp.cleanup)

    def call(self, args: object, **kwargs: object) -> dict:
        """Call the handler and decode its JSON."""
        return json.loads(handlers.evidence_graph(args, **kwargs))

    def test_ingest_writes_the_session_database(self) -> None:
        """Output is text under 'output'; the case lives under cases/<session>/case.db."""
        result = self.call({"action": "ingest"}, session_id=SESSION)
        self.assertIn("data/winevt_sample.xml", result["output"])
        self.assertTrue((self.data / "cases" / SESSION / "case.db").is_file())

    def test_errors_are_json(self) -> None:
        """Unknown actions, bad sessions and non-dict arguments return {'error': ...}."""
        self.assertIn("error", self.call({"action": "nope"}, session_id=SESSION))
        self.assertIn("error", self.call({"action": "ingest"}, session_id="../x"))
        self.assertIn("error", self.call({"action": "ingest"}))
        self.assertIn("error", self.call(["ingest"], session_id=SESSION))

    def test_crash_is_contained(self) -> None:
        """An unexpected exception becomes a generic error, never a raise."""
        with mock.patch.object(handlers.actions, "run_action", side_effect=RuntimeError("boom")):
            result = self.call({"action": "ingest"}, session_id=SESSION)
        self.assertEqual(result, {"error": handlers.ERROR_INTERNAL})


class SchemaTest(unittest.TestCase):
    """Tests for the tool schema."""

    def test_schema_offers_every_action_and_category(self) -> None:
        """The enum lists match the engine's; the schema is JSON-serialisable."""
        schema = schemas.evidence_graph_schema()
        properties = schema["parameters"]["properties"]
        self.assertEqual(properties["action"]["enum"], ["ingest", "search", "timeline", "detail"])
        self.assertIn("process", properties["category"]["enum"])
        json.dumps(schema)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
