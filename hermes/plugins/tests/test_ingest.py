# (C) %COMPANY%
"""Tests for forensics_engine/ingest.py."""

import io
import os
import tarfile
import tempfile
import unittest

from forensics_engine import formats, ingest, store
from pathlib import Path

# CONSTS
FIXTURES = Path(__file__).parent / "fixtures"
WINEVT_FILE = FIXTURES / "winevt_sample.xml"
ZEEK_FILE = FIXTURES / "sensor-a" / "conn.json"
ARCHIVE = "data/evidence.tar.gz"
MEMBERS = (
    ("./HOST-A/windows_event_sample.xml", WINEVT_FILE.read_bytes()),
    ("./sensor-a/conn.json", ZEEK_FILE.read_bytes()),
    ("./._HOST-A", formats.APPLEDOUBLE_MAGIC + b"\x00\x02metadata"),
    ("./nested.tar.gz", formats.GZIP_MAGIC + b"\x08\x00rest"),
    ("./notes.txt", b"free text that no parser claims\n"),
    ("./empty.log", b""),
)
DIRECTORIES = ("./", "./HOST-A", "./sensor-a")


# TYPES
class IngestTest(unittest.TestCase):
    """Tests for ingest on a built evidence tree."""

    def setUp(self) -> None:
        """Build base/data/{evidence.tar.gz, loose/conn.json, link} and ingest it."""
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name) / "run"
        build_tree(self.base)
        self.conn = store.open_db(Path(self.temp.name) / "case.db")
        self.report = ingest.ingest(self.conn, self.base, ".")

    def tearDown(self) -> None:
        """Close and remove everything."""
        self.conn.close()
        self.temp.cleanup()

    def test_every_file_is_reported_with_a_reason(self) -> None:
        """Each archive member and loose file has a row; directories have none."""
        rows = {(s.path, s.member): (s.status, s.reason) for s in self.report}
        self.assertEqual(rows, {
            (ARCHIVE, "HOST-A/windows_event_sample.xml"): ("parsed", "bad_time:1,no_record_id:1"),
            (ARCHIVE, "sensor-a/conn.json"): ("parsed", "bad_json:2,bad_time:1"),
            (ARCHIVE, "._HOST-A"): ("skipped", "macos_metadata"),
            (ARCHIVE, "nested.tar.gz"): ("not_parsed", "nested_archive"),
            (ARCHIVE, "notes.txt"): ("not_parsed", "unknown_format"),
            (ARCHIVE, "empty.log"): ("not_parsed", "empty"),
            ("data/link", ""): ("not_parsed", "symlink"),
            ("data/loose/conn.json", ""): ("parsed", "bad_json:2,bad_time:1"),
        })

    def test_record_counts(self) -> None:
        """3 + 2 + 2 records stored; the events table agrees with the report."""
        self.assertEqual(sum(s.records for s in self.report), 7)
        (count,) = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()
        self.assertEqual(count, 7)

    def test_loose_file_host_is_its_directory(self) -> None:
        """A Zeek log on disk takes its host from its own directory."""
        hosts = {row[0] for row in self.conn.execute("SELECT host FROM events WHERE kind = 'zeek:conn'")}
        self.assertEqual(hosts, {"sensor-a", "loose"})

    def test_second_ingest_returns_the_existing_report(self) -> None:
        """Ingest is idempotent: same report, no duplicate events."""
        self.assertEqual(ingest.ingest(self.conn, self.base, "."), self.report)
        (count,) = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()
        self.assertEqual(count, 7)

    def test_report_lines_end_with_totals(self) -> None:
        """Header, one line per non-skipped source, one line per skip reason, totals."""
        lines = ingest.report_lines(self.report)
        self.assertEqual(len(lines), len(self.report) + 2)
        self.assertIn("1 skipped: macos_metadata", lines[-2])
        self.assertIn("8 sources: 3 parsed, 1 skipped, 4 not parsed; 7 records", lines[-1])


class DuplicateTest(unittest.TestCase):
    """Tests for drop_duplicates: an archive and its unpacked copy."""

    def setUp(self) -> None:
        """The usual tree plus the archive's Zeek member unpacked next to it."""
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name) / "run"
        build_tree(self.base)
        unpacked = self.base / "data" / "unpacked" / "sensor-a"
        unpacked.mkdir(parents=True)
        (unpacked / "conn.json").write_bytes(ZEEK_FILE.read_bytes())
        self.conn = store.open_db(Path(self.temp.name) / "case.db")
        self.report = ingest.ingest(self.conn, self.base, ".")

    def tearDown(self) -> None:
        """Close and remove everything."""
        self.conn.close()
        self.temp.cleanup()

    def test_unpacked_copy_is_skipped_as_a_duplicate(self) -> None:
        """The later copy is skipped, names the original, and loses its events."""
        rows = {(s.path, s.member): (s.status, s.reason) for s in self.report}
        self.assertEqual(rows[("data/unpacked/sensor-a/conn.json", "")],
                         ("skipped", "duplicate_of:data/evidence.tar.gz:sensor-a/conn.json"))
        (count,) = self.conn.execute("SELECT COUNT(*) FROM events").fetchone()
        self.assertEqual(count, 7)
        self.assertIn("; 7 records", ingest.totals_line(self.report))

    def test_duplicates_of_keeps_the_first_copy(self) -> None:
        """Only later sources with an already-seen digest are duplicates."""
        digests = ((1, "a", "x"), (2, "b", "y"), (3, "c", "x"), (4, "d", "x"))
        self.assertEqual(ingest.duplicates_of(digests), ((3, "a"), (4, "a")))


class RootTest(unittest.TestCase):
    """Tests for resolve_root."""

    def setUp(self) -> None:
        """A base directory with a sibling outside it."""
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name) / "run"
        self.base.mkdir()
        (Path(self.temp.name) / "outside").mkdir()

    def tearDown(self) -> None:
        """Remove the directories."""
        self.temp.cleanup()

    def test_outside_base_is_refused(self) -> None:
        """A root that climbs out of the base is an error (R9)."""
        self.assertIsInstance(ingest.resolve_root(self.base, "../outside"), Exception)

    def test_missing_root_is_an_error(self) -> None:
        """A root that doesn't exist is an error."""
        self.assertIsInstance(ingest.resolve_root(self.base, "nope"), Exception)

    def test_base_itself_is_allowed(self) -> None:
        """The default root, ".", is the base."""
        self.assertEqual(ingest.resolve_root(self.base, "."), self.base.resolve())


# PUBLIC FUNCTIONS
def build_tree(base: Path) -> None:
    """Write the evidence tree the ingest tests run on."""
    data = base / "data"
    (data / "loose").mkdir(parents=True)
    (data / "loose" / "conn.json").write_bytes(ZEEK_FILE.read_bytes())
    write_archive(base / ARCHIVE)
    os.symlink(base.parent, data / "link")


def write_archive(path: Path) -> None:
    """A gzip tar with directory entries and every member in MEMBERS."""
    with tarfile.open(path, "w:gz") as tar:
        for name in DIRECTORIES:
            info = tarfile.TarInfo(name)
            info.type = tarfile.DIRTYPE
            tar.addfile(info)
        for name, data in MEMBERS:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


if __name__ == "__main__":
    unittest.main()
