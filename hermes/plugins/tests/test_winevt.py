# (C) %COMPANY%
"""Tests for forensics_engine/winevt.py."""

import io
import unittest

from forensics_engine import records, winevt
from forensics_engine.records import Record, Unparsed
from pathlib import Path

# CONSTS
FIXTURE = Path(__file__).parent / "fixtures" / "winevt_sample.xml"
DISPLAY_PATH = "HOST-A/windows_event_sample.xml"
TRUNCATE_AT = 0.6


# TYPES
class ParseTest(unittest.TestCase):
    """Tests for parse on the sample fixture."""

    def setUp(self) -> None:
        """Parse the fixture once per test."""
        self.items = parse_bytes(fixture_bytes())
        self.parsed = [item for item in self.items if isinstance(item, Record)]
        self.unparsed = [item for item in self.items if isinstance(item, Unparsed)]

    def test_every_event_is_accounted_for(self) -> None:
        """Five events in, five results out: three records, two unparsed."""
        self.assertEqual((len(self.items), len(self.parsed), len(self.unparsed)), (5, 3, 2))

    def test_sysmon_process_record(self) -> None:
        """Kind, host, citation, time and event data of the first event."""
        first = self.parsed[0]
        fields = dict(first.fields)
        self.assertEqual(first.kind, "winevt:Microsoft-Windows-Sysmon:1")
        self.assertEqual(first.host, "HOST-A.example.test")
        self.assertEqual(first.ref, "#EventRecordID=101")
        self.assertEqual(first.ts_iso, "2030-01-02T03:04:05.123456Z")
        self.assertEqual(fields["CommandLine"], "sample.exe --flag value")

    def test_unnamed_data_is_kept(self) -> None:
        """A <Data> without a Name is kept under Data[i], not dropped."""
        self.assertEqual(dict(self.parsed[1].fields)["Data[3]"], "unnamed value")

    def test_user_data_is_flattened(self) -> None:
        """<UserData> leaves become fields keyed by their local tag."""
        self.assertEqual(dict(self.parsed[2].fields)["SubjectUserName"], "bob")

    def test_fields_are_sorted(self) -> None:
        """Fields are sorted by name, for deterministic output."""
        names = [name for name, _ in self.parsed[0].fields]
        self.assertEqual(names, sorted(names))

    def test_missing_time_is_unparsed_with_its_citation(self) -> None:
        """An event without TimeCreated is unparsed, and says which record."""
        self.assertEqual(self.unparsed[0], Unparsed("#EventRecordID=404", records.REASON_BAD_TIME))

    def test_missing_record_id_is_unparsed(self) -> None:
        """An event without EventRecordID can't be cited, so it is unparsed."""
        self.assertEqual(self.unparsed[1].reason, records.REASON_NO_RECORD_ID)


class BrokenStreamTest(unittest.TestCase):
    """Tests for parse on a truncated file."""

    def test_truncation_ends_with_a_stream_error(self) -> None:
        """Records before the break are kept; the break itself is reported."""
        data = fixture_bytes()
        items = parse_bytes(data[: int(len(data) * TRUNCATE_AT)])
        self.assertIsInstance(items[0], Record)
        self.assertEqual(items[-1].reason, records.REASON_STREAM_ERROR)

    def test_markup_in_values_is_text(self) -> None:
        """Escaped markup in a field comes back as text, not as structure."""
        data = fixture_bytes().replace(b"sample.exe --flag value", b"&lt;script&gt;x&lt;/script&gt;")
        self.assertEqual(dict(parse_bytes(data)[0].fields)["CommandLine"], "<script>x</script>")


# PUBLIC FUNCTIONS
def parse_bytes(data: bytes) -> list[Record | Unparsed]:
    """Parse fixture bytes the way ingest will: from a binary stream."""
    return list(winevt.parse(io.BytesIO(data), DISPLAY_PATH))


def fixture_bytes() -> bytes:
    """The Windows event fixture's raw bytes."""
    return FIXTURE.read_bytes()


if __name__ == "__main__":
    unittest.main()
