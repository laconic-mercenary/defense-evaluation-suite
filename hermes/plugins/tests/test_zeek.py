# (C) %COMPANY%
"""Tests for forensics_engine/zeek.py."""

import unittest

from forensics_engine import records, zeek
from forensics_engine.records import Record, Unparsed
from pathlib import Path

# CONSTS
FIXTURE = Path(__file__).parent / "fixtures" / "sensor-a" / "conn.json"
DISPLAY_PATH = "sensor-a/conn.json"


# TYPES
class ParseTest(unittest.TestCase):
    """Tests for parse on the sample fixture."""

    def setUp(self) -> None:
        """Parse the fixture once per test."""
        self.items = parse_fixture()

    def test_blank_lines_are_skipped_and_the_rest_accounted_for(self) -> None:
        """Six lines, one blank: five results, two records and three unparsed."""
        kinds = [type(item).__name__ for item in self.items]
        self.assertEqual(kinds, ["Record", "Unparsed", "Record", "Unparsed", "Unparsed"])

    def test_record_identity(self) -> None:
        """Kind from Zeek's log type, host from the sensor directory, citation by line."""
        first = self.items[0]
        self.assertEqual((first.kind, first.host, first.ref), ("zeek:conn", "sensor-a", ":1"))
        self.assertEqual(first.ts_iso, "2030-01-02T03:04:05.500000Z")

    def test_non_string_values_become_json(self) -> None:
        """Numbers and booleans are kept as compact JSON text."""
        fields = dict(self.items[0].fields)
        self.assertEqual((fields["orig_bytes"], fields["local_orig"]), ("120", "true"))

    def test_iso_timestamps_are_accepted(self) -> None:
        """A `ts` written as ISO 8601 parses like an epoch one."""
        self.assertEqual(self.items[2].ts_iso, "2030-01-02T03:05:00.250000Z")

    def test_bad_lines_keep_their_line_numbers(self) -> None:
        """Bad JSON, a boolean ts and a non-object each cite their own line."""
        bad = [item for item in self.items if isinstance(item, Unparsed)]
        self.assertEqual(bad, [Unparsed(":3", records.REASON_BAD_JSON),
                               Unparsed(":5", records.REASON_BAD_TIME),
                               Unparsed(":6", records.REASON_BAD_JSON)])

    def test_file_at_archive_root_has_unknown_host(self) -> None:
        """A log with no parent directory gets the unknown-host marker."""
        with open(FIXTURE, "rb") as handle:
            first = next(zeek.parse(handle, "conn.json"))
        self.assertEqual(first.host, records.UNKNOWN_HOST)


# PUBLIC FUNCTIONS
def parse_fixture() -> list[Record | Unparsed]:
    """Parse the Zeek fixture the way ingest will: from a binary stream."""
    with open(FIXTURE, "rb") as handle:
        return list(zeek.parse(handle, DISPLAY_PATH))


if __name__ == "__main__":
    unittest.main()
