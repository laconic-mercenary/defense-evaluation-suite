# (C) %COMPANY%
"""Tests for forensics_engine/query.py, on a small synthetic case database."""

import tempfile
import unittest

from forensics_engine import query, store
from forensics_engine.records import Record
from pathlib import Path

# CONSTS
SYSMON = "winevt:Microsoft-Windows-Sysmon:"
LOGON = "winevt:Microsoft-Windows-Security-Auditing:4624"
ARCHIVE_SOURCE = store.Source("data/ev.tar.gz", "HOST-A/sysmon.xml", "winevt", store.STATUS_PARSED, "", 1, 0, 0)
ZEEK_SOURCE = store.Source("data/sensor-a/conn.json", "", "zeek", store.STATUS_PARSED, "", 1, 0, 0)
ARCHIVE_RECORDS = (
    Record(100.0, "1970-01-01T00:01:40.000000Z", "HOST-A.example.test", SYSMON + "1", "#EventRecordID=1",
           (("Image", "C:\\Tools\\a.exe"), ("CommandLine", "a.exe --x"), ("Extra", "C:\\Odd\\path"))),
    Record(200.0, "1970-01-01T00:03:20.000000Z", "HOST-A.example.test", SYSMON + "3", "#EventRecordID=2",
           (("DestinationIp", "192.0.2.10"),)),
    Record(200.0, "1970-01-01T00:03:20.000000Z", "HOST-B.example.test", LOGON, "#EventRecordID=3",
           (("TargetUserName", "alice"),)),
)
ZEEK_RECORDS = (
    Record(300.0, "1970-01-01T00:05:00.000000Z", "sensor-a", "zeek:conn", ":1", (("id.resp_h", "192.0.2.10"),)),
    Record(400.0, "1970-01-01T00:06:40.000000Z", "sensor-a", "zeek:dns", ":2",
           (("query", "x100%_y.example.test"),)),
)
ALL_IDS = (1, 2, 3, 4, 5)


# TYPES
class ParseQueryTest(unittest.TestCase):
    """Tests for parse_query and its parameter helpers."""

    def test_defaults(self) -> None:
        """No arguments: no filters, the default limit, not clamped."""
        self.assertEqual(query.parse_query({}, require_window=False), query.Query())

    def test_limit_over_maximum_is_clamped_and_flagged(self) -> None:
        """A limit above the ceiling becomes the ceiling and says so."""
        parsed = query.parse_query({"limit": query.MAX_LIMIT + 1}, require_window=False)
        self.assertEqual((parsed.limit, parsed.clamped), (query.MAX_LIMIT, True))

    def test_limit_accepts_digit_strings(self) -> None:
        """Models sometimes send numbers as strings."""
        self.assertEqual(query.parse_query({"limit": "20"}, require_window=False).limit, 20)

    def test_invalid_limits_are_errors(self) -> None:
        """Zero, negatives, booleans, fractions and words are refused."""
        for limit in (0, -1, True, 2.5, "many"):
            self.assertIsInstance(query.parse_query({"limit": limit}, require_window=False), Exception, limit)

    def test_unknown_category_lists_the_valid_ones(self) -> None:
        """The error names every category the model can use."""
        error = query.parse_query({"category": "malware"}, require_window=False)
        self.assertIsInstance(error, ValueError)
        self.assertIn("process", str(error))

    def test_non_string_filter_is_an_error(self) -> None:
        """Filters must be strings."""
        self.assertIsInstance(query.parse_query({"host": 7}, require_window=False), ValueError)

    def test_blank_filter_means_no_filter(self) -> None:
        """An empty or blank string is the same as leaving the filter out."""
        self.assertIsNone(query.parse_query({"host": "  "}, require_window=False).host)

    def test_times_need_a_timezone(self) -> None:
        """A naive or malformed time is refused, never assumed UTC."""
        for start in ("1970-01-01T00:00:00", "yesterday"):
            self.assertIsInstance(query.parse_query({"start": start}, require_window=False), ValueError)

    def test_timeline_needs_a_window(self) -> None:
        """timeline refuses a missing start or end; search does not need one."""
        self.assertIsInstance(query.parse_query({"start": "1970-01-01T00:00:00Z"}, True), ValueError)
        self.assertIsInstance(query.parse_query({}, require_window=False), query.Query)

    def test_start_after_end_is_an_error(self) -> None:
        """An inverted window is refused."""
        args = {"start": "1970-01-02T00:00:00Z", "end": "1970-01-01T00:00:00Z"}
        self.assertIsInstance(query.parse_query(args, require_window=False), ValueError)


class RunTest(unittest.TestCase):
    """Tests for run, against a five-event database in two sources."""

    def setUp(self) -> None:
        """Two sources: an archive member with three events, a Zeek log with two."""
        self.temp = tempfile.TemporaryDirectory()
        self.conn = store.open_db(Path(self.temp.name) / "case.db")
        for source, records in ((ARCHIVE_SOURCE, ARCHIVE_RECORDS), (ZEEK_SOURCE, ZEEK_RECORDS)):
            source_id = store.add_source(self.conn, source)
            store.add_events(self.conn, (store.event_row(source_id, r) for r in records))
        self.conn.commit()

    def tearDown(self) -> None:
        """Close and remove the database."""
        self.conn.close()
        self.temp.cleanup()

    def search(self, **args: object) -> query.Result:
        """Run a search with the given arguments."""
        return query.run(self.conn, query.ACTION_SEARCH, query.parse_query(args, require_window=False))

    def ids(self, **args: object) -> tuple[int, ...]:
        """Event ids a search returns, in order."""
        return tuple(hit.event_id for hit in self.search(**args).hits)

    def test_everything_oldest_first_ties_by_id(self) -> None:
        """No filters: all events, by time, equal times by event id."""
        self.assertEqual(self.ids(), ALL_IDS)

    def test_limit_caps_rows_but_not_total(self) -> None:
        """The total counts every match, not just those returned."""
        result = self.search(limit=2)
        self.assertEqual((len(result.hits), result.total), (2, 5))

    def test_host_match_ignores_case(self) -> None:
        """Host names compare case-insensitively."""
        self.assertEqual(self.ids(host="host-a.EXAMPLE.test"), (1, 2))

    def test_category_and_kind(self) -> None:
        """Category and kind filter exactly."""
        self.assertEqual(self.ids(category="network"), (2, 4))
        self.assertEqual(self.ids(kind="zeek:dns"), (5,))

    def test_window_is_inclusive(self) -> None:
        """Both ends of the window are included."""
        self.assertEqual(self.ids(start="1970-01-01T00:03:20Z", end="1970-01-01T00:05:00Z"), (2, 3, 4))

    def test_text_matches_summary_and_fields(self) -> None:
        """Text is a substring, case-insensitive, across summary and all fields."""
        self.assertEqual(self.ids(text="192.0.2.10"), (2, 4))
        self.assertEqual(self.ids(text="ALICE"), (3,))

    def test_text_with_backslashes_matches_json_fields(self) -> None:
        """A Windows path typed as-is matches a field stored in JSON."""
        self.assertEqual(self.ids(text="C:\\Odd\\path"), (1,))

    def test_text_wildcards_are_literal(self) -> None:
        """% and _ match themselves, not anything."""
        self.assertEqual(self.ids(text="100%_y"), (5,))
        self.assertEqual(self.ids(text="%"), (5,))

    def test_citation_resolves_to_one_record(self) -> None:
        """Citations are source path (with archive member) plus the in-file ref."""
        hits = self.search(limit=5).hits
        self.assertEqual(hits[0].citation, "data/ev.tar.gz:HOST-A/sysmon.xml#EventRecordID=1")
        self.assertEqual(hits[3].citation, "data/sensor-a/conn.json:1")

    def test_same_request_same_result(self) -> None:
        """Results are deterministic, apart from the query id."""
        first, second = self.search(text="192.0.2.10"), self.search(text="192.0.2.10")
        self.assertEqual((first.hits, first.total, first.params), (second.hits, second.total, second.params))

    def test_calls_are_logged_with_the_events_shown(self) -> None:
        """Each call writes a queries row and one shown row per returned event."""
        result = self.search(category="network", limit=1)
        row = self.conn.execute("SELECT action, params, returned, total FROM queries WHERE id = ?",
                                (result.query_id,)).fetchone()
        self.assertEqual(row, ("search", 'category="network"', 1, 2))
        shown = self.conn.execute("SELECT event_id FROM shown WHERE query_id = ?", (result.query_id,)).fetchall()
        self.assertEqual(shown, [(2,)])


class FitTest(unittest.TestCase):
    """Tests for fit."""

    def test_fit_stops_at_budget_but_keeps_one(self) -> None:
        """Hits past the budget are dropped; the first hit is always kept."""
        hits = tuple(query.Hit(i, "t", "h", "c", "k", "x" * 100, "f") for i in range(10))
        self.assertEqual(len(query.fit(hits, 450)), 3)
        self.assertEqual(len(query.fit(hits, 1)), 1)
        self.assertEqual(query.fit(hits, 10_000), hits)


class ResultLinesTest(unittest.TestCase):
    """Tests for result_lines."""

    def setUp(self) -> None:
        """One hit out of three, with the limit clamped."""
        hit = query.Hit(7, "1970-01-01T00:01:40.000000Z", "HOST-A", "process", SYSMON + "1",
                        "Image=a.exe", "data/a.xml#EventRecordID=1")
        self.result = query.Result("search", 1, 'host="HOST-A"', (hit,), 3, query.MAX_LIMIT, True)

    def test_layout(self) -> None:
        """Header, clamp note, two lines per hit, then the more-hint."""
        lines = query.result_lines(self.result)
        self.assertIn("showing 1 of 3", lines[0])
        self.assertIn("clamped", lines[1])
        self.assertTrue(lines[2].startswith("e:7  1970-01-01T00:01:40.000000Z  HOST-A  process"))
        self.assertTrue(lines[3].endswith("Image=a.exe  [data/a.xml#EventRecordID=1]"))
        self.assertIn("2 more matching events", lines[4])

    def test_budget_note(self) -> None:
        """A result cut by the output budget says so."""
        cut = query.Result("search", 1, "-", self.result.hits, 3, 50, False, over_budget=True)
        self.assertIn("output budget", query.result_lines(cut)[1])

    def test_no_hits(self) -> None:
        """An empty result says so and has no more-hint."""
        empty = query.Result("search", 1, "-", (), 0, 50, False)
        self.assertEqual(query.result_lines(empty)[1:], ("no matching events",))


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
