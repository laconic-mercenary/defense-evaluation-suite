# (C) %COMPANY%
"""Tests for forensics_engine/view.py."""

import re
import tempfile
import unittest
import xml.etree.ElementTree as ET

from forensics_engine import query, store, view
from forensics_engine.records import Record
from pathlib import Path

# CONSTS
SYSMON_1 = "winevt:Microsoft-Windows-Sysmon:1"
HOSTILE = '<script>alert("x")</script>'
SOURCES = (
    store.Source("data/ev.tar.gz", "HOST-A/sysmon.xml", "winevt", store.STATUS_PARSED, "", 1, 0, 0),
    store.Source("data/ev.tar.gz", "._HOST-A", "appledouble", store.STATUS_SKIPPED, "macos_metadata", 163, 0, 0),
    store.Source("data/ev.tar.gz", "._HOST-B", "appledouble", store.STATUS_SKIPPED, "macos_metadata", 163, 0, 0),
    store.Source("notes.txt", "", "", store.STATUS_NOT_PARSED, "unknown_format", 1234, 0, 0),
)
RECORDS = (
    Record(100.0, "1970-01-01T00:01:40.000000Z", "HOST-A", SYSMON_1, "#EventRecordID=1",
           (("Image", "a.exe"), ("CommandLine", HOSTILE))),
    Record(200.0, "1970-01-01T00:03:20.000000Z", "HOST-A", "zeek:conn", ":1", (("proto", "tcp"),)),
    Record(300.0, "1970-01-01T00:05:00.000000Z", "<b>HOST-B</b>", SYSMON_1, "#EventRecordID=2",
           (("Image", "b.exe"),)),
)
SVG_PATTERN = re.compile(r"<svg.*</svg>", re.S)


# TYPES
class ViewTest(unittest.TestCase):
    """Tests for load and render on a small case database."""

    def setUp(self) -> None:
        """Three events from one parsed source, plus skipped and not-parsed sources."""
        self.temp = tempfile.TemporaryDirectory()
        self.conn = store.open_db(Path(self.temp.name) / "case.db")
        source_id = store.add_source(self.conn, SOURCES[0])
        for source in SOURCES[1:]:
            store.add_source(self.conn, source)
        store.add_events(self.conn, (store.event_row(source_id, r) for r in RECORDS))
        self.conn.commit()

    def tearDown(self) -> None:
        """Close and remove the database."""
        self.conn.close()
        self.temp.cleanup()

    def search(self, **args: object) -> query.Result:
        """Run and log a search."""
        return query.run(self.conn, query.ACTION_SEARCH, query.parse_query(args, require_window=False))

    def rendered(self) -> str:
        """The fragment for the current database."""
        return view.render(view.load(self.conn))

    def test_before_any_query(self) -> None:
        """Sources are listed; timeline and queries say they are empty; version is 0."""
        page = self.rendered()
        self.assertIn("data/ev.tar.gz:HOST-A/sysmon.xml", page)
        self.assertIn("No events shown yet", page)
        self.assertIn("No queries yet.", page)
        self.assertEqual(view.version(self.conn), 0)

    def test_sources_group_skipped_and_list_not_parsed(self) -> None:
        """Skipped files are one counted line; not-parsed files show size and reason."""
        page = self.rendered()
        self.assertIn("2 skipped: macos_metadata", page)
        self.assertNotIn("._HOST-A", page)
        self.assertIn("<td>notes.txt</td><td class=\"fx-num\">1,234</td><td>unknown_format</td>", page)

    def test_one_dot_per_event_even_if_shown_twice(self) -> None:
        """Each shown event is drawn once; unshown events are not drawn."""
        self.search(host="HOST-A")
        self.search(kind=SYSMON_1)
        self.assertEqual(self.rendered().count("<circle"), 3)
        self.search(kind="zeek:conn")
        self.assertEqual(view.version(self.conn), 3)

    def test_latest_query_dots_are_ringed(self) -> None:
        """Only events the newest query returned carry the ring class."""
        self.search(host="HOST-A")
        self.search(kind="zeek:conn")
        self.assertEqual(self.rendered().count('class="fx-new"'), 1)

    def test_ring_skips_a_latest_query_with_no_results(self) -> None:
        """An empty newest query leaves the ring on the newest query that showed events."""
        self.search(kind="zeek:conn")
        self.search(text="nothing matches this")
        self.assertEqual(self.rendered().count('class="fx-new"'), 1)

    def test_ingest_lists_sources_indexed(self) -> None:
        """An ingest call reads as sources indexed, not as events shown."""
        store.add_query(self.conn, "ingest", 'root="."', (), 4)
        self.assertIn("indexed 4 sources", self.rendered())

    def test_evidence_and_parameters_are_escaped(self) -> None:
        """Markup in evidence values and in query text renders as text (R10)."""
        self.search(text=HOSTILE)
        self.search()
        page = self.rendered()
        self.assertNotIn("<script", page)
        self.assertNotIn("<b>HOST-B", page)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)", page)
        self.assertIn("&lt;b&gt;HOST-B&lt;/b&gt;", page)

    def test_svg_is_well_formed(self) -> None:
        """The timeline parses as XML, so a browser draws all of it."""
        self.search()
        svg = SVG_PATTERN.search(self.rendered()).group(0)
        self.assertEqual(ET.fromstring(svg).tag, "svg")

    def test_timeline_leads_once_events_were_shown(self) -> None:
        """Sources come first before any events are shown, the timeline after."""
        page = self.rendered()
        self.assertLess(page.index("Indexed sources"), page.index("What the agent was shown"))
        self.search()
        page = self.rendered()
        self.assertLess(page.index("What the agent was shown"), page.index("Indexed sources"))

    def test_queries_newest_first_with_counts(self) -> None:
        """The query list is newest first and says how much each call showed."""
        self.search(limit=1)
        self.search(host="HOST-A")
        page = self.rendered()
        self.assertLess(page.index("#2 search"), page.index("#1 search"))
        self.assertIn("showing 1 of 3", page)


class LayoutTest(unittest.TestCase):
    """Tests for layout and positions."""

    def event(self, host: str, category: str) -> view.ShownEvent:
        """A minimal shown event."""
        return view.ShownEvent(1, 0.0, "t", host, category, "k", "", "c", 1, 1)

    def test_rows_sorted_by_host_then_category_order_with_gaps(self) -> None:
        """Hosts sort by name; categories follow the fixed order; hosts are separated."""
        events = (self.event("B", "network"), self.event("A", "dns"), self.event("A", "process"))
        rows = view.layout(events)
        self.assertEqual([(r.host, r.category, r.first_of_host) for r in rows],
                         [("A", "process", True), ("A", "dns", False), ("B", "network", True)])
        self.assertEqual(rows[1].y - rows[0].y, view.ROW_HEIGHT)
        self.assertEqual(rows[2].y - rows[1].y, view.ROW_HEIGHT + view.GROUP_GAP)

    def test_single_instant_is_drawn_mid_plot(self) -> None:
        """A zero-length time span does not divide by zero."""
        self.assertEqual(view._x_of(5.0, 5.0, 5.0), (view.PLOT_LEFT + view.PLOT_RIGHT) / 2)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
