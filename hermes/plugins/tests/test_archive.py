# (C) %COMPANY%
"""Tests for forensics_engine/archive.py."""

import tarfile
import tempfile
import unittest

from forensics_engine import archive
from pathlib import Path

# CONSTS
FIXTURES = Path(__file__).parent / "fixtures"
WINEVT_FILE = FIXTURES / "winevt_sample.xml"
ZEEK_FILE = FIXTURES / "sensor-a" / "conn.json"
ARCHIVE_NAME = "evidence.tar.gz"
WINEVT_MEMBER = "HOST-A/windows_event_sample.xml"
ZEEK_MEMBER = "sensor-a/conn.json"
WRITE_MODE = "w:gz"


# TYPES
class MembersTest(unittest.TestCase):
    """Tests for is_archive and members."""

    def setUp(self) -> None:
        """A fresh temporary directory with a built archive."""
        self.temp = tempfile.TemporaryDirectory()
        self.path = build_archive(Path(self.temp.name))

    def tearDown(self) -> None:
        """Remove the temporary directory."""
        self.temp.cleanup()

    def test_is_archive(self) -> None:
        """A gzip tar is recognised; a plain file is not."""
        self.assertTrue(archive.is_archive(self.path))
        self.assertFalse(archive.is_archive(ZEEK_FILE))

    def test_members_stream_their_content(self) -> None:
        """Each member's stream yields exactly the original bytes, in archive order."""
        seen = [(member.name, stream.read()) for member, stream in archive.members(self.path)]
        self.assertEqual(seen, [(WINEVT_MEMBER, WINEVT_FILE.read_bytes()),
                                (ZEEK_MEMBER, ZEEK_FILE.read_bytes())])

    def test_damaged_archive_ends_with_an_error(self) -> None:
        """A truncated archive yields an Exception instead of raising."""
        data = self.path.read_bytes()
        self.path.write_bytes(data[: len(data) // 2])
        items = [item for item in archive.members(self.path)]
        self.assertIsInstance(items[-1], Exception)


# PUBLIC FUNCTIONS
def build_archive(directory: Path) -> Path:
    """Write a gzip tar holding both fixtures under host-like directories."""
    path = directory / ARCHIVE_NAME
    with tarfile.open(path, WRITE_MODE) as tar:
        tar.add(WINEVT_FILE, arcname=WINEVT_MEMBER)
        tar.add(ZEEK_FILE, arcname=ZEEK_MEMBER)
    return path


if __name__ == "__main__":
    unittest.main()
