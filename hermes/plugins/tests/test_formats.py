# (C) %COMPANY%
"""Tests for forensics_engine/formats.py."""

import unittest

from forensics_engine import formats
from pathlib import Path

# CONSTS
FIXTURES = Path(__file__).parent / "fixtures"
WINEVT_FILE = FIXTURES / "winevt_sample.xml"
ZEEK_FILE = FIXTURES / "sensor-a" / "conn.json"


# TYPES
class SniffTest(unittest.TestCase):
    """Tests for sniff."""

    def test_windows_event_xml(self) -> None:
        """The Windows event fixture is recognised as winevt."""
        self.assertEqual(formats.sniff(head_of(WINEVT_FILE)), formats.FORMAT_WINEVT)

    def test_zeek_json_lines(self) -> None:
        """The Zeek fixture is recognised as zeek."""
        self.assertEqual(formats.sniff(head_of(ZEEK_FILE)), formats.FORMAT_ZEEK)

    def test_byte_order_mark_is_ignored(self) -> None:
        """A UTF-8 BOM before the XML declaration doesn't hide the format."""
        self.assertEqual(formats.sniff(formats.UTF8_BOM + head_of(WINEVT_FILE)), formats.FORMAT_WINEVT)

    def test_other_xml_is_not_winevt(self) -> None:
        """XML without the Windows event namespace is not claimed."""
        self.assertIsNone(formats.sniff(b'<?xml version="1.0"?><Events><Event/></Events>'))

    def test_json_without_zeek_keys_is_not_zeek(self) -> None:
        """A JSON object lacking ts and a Zeek id key is not claimed."""
        self.assertIsNone(formats.sniff(b'{"time": 1, "host": "x"}\n'))

    def test_plain_text_is_unknown(self) -> None:
        """Plain text is not claimed by any parser."""
        self.assertIsNone(formats.sniff(b"Jan  2 03:04:05 host sshd[1]: hello\n"))

    def test_appledouble_metadata(self) -> None:
        """macOS AppleDouble files are recognised by their magic number."""
        self.assertEqual(formats.sniff(formats.APPLEDOUBLE_MAGIC + b"\x00\x02rest"), formats.FORMAT_APPLEDOUBLE)

    def test_gzip_data(self) -> None:
        """gzip data (a nested archive) is recognised by its magic number."""
        self.assertEqual(formats.sniff(formats.GZIP_MAGIC + b"\x08\x00"), formats.FORMAT_GZIP)

    def test_empty_is_unknown(self) -> None:
        """An empty file is not claimed."""
        self.assertIsNone(formats.sniff(b""))


class JsonObjectTest(unittest.TestCase):
    """Tests for json_object."""

    def test_object(self) -> None:
        """A JSON object decodes to a dict."""
        self.assertEqual(formats.json_object(b'{"a": 1}'), {"a": 1})

    def test_array_is_an_error(self) -> None:
        """Valid JSON that is not an object is an error."""
        self.assertIsInstance(formats.json_object(b"[1, 2]"), Exception)

    def test_invalid_is_an_error(self) -> None:
        """Invalid JSON returns an error, never raises."""
        self.assertIsInstance(formats.json_object(b"{not json"), Exception)


# PUBLIC FUNCTIONS
def head_of(path: Path) -> bytes:
    """The first HEAD_BYTES of a fixture, as ingest will sniff them."""
    with open(path, "rb") as handle:
        return handle.read(formats.HEAD_BYTES)


if __name__ == "__main__":
    unittest.main()
