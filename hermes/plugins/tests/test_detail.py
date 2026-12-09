# (C) %COMPANY%
"""Tests for forensics_engine/detail.py."""

import tempfile
import unittest

from forensics_engine import detail, query, store
from forensics_engine.records import Record
from pathlib import Path

# CONSTS
SOURCE = store.Source("data/a.xml", "", "winevt", store.STATUS_PARSED, "", 1, 0, 0)
RECORDS = (
    Record(2.0, "1970-01-01T00:00:02.000000Z", "HOST-A", "k", "#EventRecordID=1",
           (("Zeta", "z"), ("Alpha", "a" * (detail.MAX_VALUE_CHARS + 50)))),
    Record(1.0, "1970-01-01T00:00:01.000000Z", "HOST-A", "k", "#EventRecordID=2", (("Only", "o"),)),
)


# TYPES
class IdsOfTest(unittest.TestCase):
    """Tests for ids_of."""

    def test_accepted_forms(self) -> None:
        """Lists of ints, digit strings and comma text are accepted; duplicates dropped."""
        self.assertEqual(detail.ids_of([3, 1, 3]), (3, 1))
        self.assertEqual(detail.ids_of(["4", 5]), (4, 5))
        self.assertEqual(detail.ids_of("7, 8"), (7, 8))

    def test_rejected_forms(self) -> None:
        """Empty, too many, non-positive, booleans and non-lists are refused."""
        too_many = list(range(1, detail.MAX_IDS + 2))
        for value in (None, [], too_many, [0], [True], ["x"], 5, {"a": 1}):
            self.assertIsInstance(detail.ids_of(value), ValueError, value)


class FetchTest(unittest.TestCase):
    """Tests for fetch, fit and result_lines."""

    def setUp(self) -> None:
        """Two events in one source."""
        self.temp = tempfile.TemporaryDirectory()
        self.conn = store.open_db(Path(self.temp.name) / "case.db")
        source_id = store.add_source(self.conn, SOURCE)
        store.add_events(self.conn, (store.event_row(source_id, r) for r in RECORDS))
        self.conn.commit()

    def tearDown(self) -> None:
        """Close and remove the database."""
        self.conn.close()
        self.temp.cleanup()

    def test_fetch_oldest_first_with_fields_in_record_order(self) -> None:
        """Events come back by time; fields keep the record's order."""
        found = detail.fetch(self.conn, (1, 2, 99))
        self.assertEqual([d.hit.event_id for d in found], [2, 1])
        self.assertEqual([name for name, _ in found[1].fields], ["Zeta", "Alpha"])

    def test_lines_clip_long_values_and_name_missing_ids(self) -> None:
        """Long values are clipped; unknown ids are reported, not silently dropped."""
        found = detail.fetch(self.conn, (1, 99))
        lines = detail.result_lines(found, found, (1, 99))
        self.assertIn("showing 1 of 2", lines[0])
        self.assertEqual(lines[2], "        [data/a.xml#EventRecordID=1]")
        self.assertTrue(lines[4].endswith("…"))
        self.assertEqual(len(lines[4]), len("        Alpha: ") + detail.MAX_VALUE_CHARS)
        self.assertEqual(lines[-1], "no such event ids: 99")

    def test_fit_keeps_at_least_one_and_notes_the_cut(self) -> None:
        """A tiny budget keeps the first event and the result says why the rest is missing."""
        found = detail.fetch(self.conn, (1, 2))
        shown = detail.fit(found, 1)
        self.assertEqual(len(shown), 1)
        self.assertIn("output budget", detail.result_lines(shown, found, (1, 2))[-1])


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
