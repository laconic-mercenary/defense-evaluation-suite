# (C) %COMPANY%
"""Tests for run_dir.py."""

import json
import run_dir
import tempfile
import unittest

from datetime import datetime, timezone
from pathlib import Path

# CONSTS
STARTED_AT = datetime(2026, 11, 25, 4, 12, 33, tzinfo=timezone.utc)
ANSWERS_DIR = "/home/x/forensic-agent-answers/case-insider-dns-tunnel-exfil"
SLUG = "case-insider-dns-tunnel-exfil"
EXPECTED_DIR = "run-case-insider-dns-tunnel-exfil-20261125T041233Z"
ANSWER_TEXT = "# Q1\n\nThe shared key was first used on 2026-11-02.\n"
METADATA = run_dir.RunMetadata(
    run_id="20261125T041233Z-a1b2c3",
    executed_at="2026-11-25T04:12:33Z",
    command=("main.py", "/cases/foo/QUESTION_ANSWERS.md", ANSWERS_DIR, "--lang", "en"),
    answer_file="/cases/foo/QUESTION_ANSWERS.md",
    answers_dir=ANSWERS_DIR,
    rubric_entries=7,
    rubric_total_points=103,
)


# TYPES
class CaseSlugTest(unittest.TestCase):
    """Tests for case_slug."""

    def test_takes_the_directory_name(self) -> None:
        """The slug is the answers directory's own name."""
        self.assertEqual(run_dir.case_slug(ANSWERS_DIR), SLUG)

    def test_ignores_a_trailing_separator(self) -> None:
        """A trailing slash doesn't produce an empty slug."""
        self.assertEqual(run_dir.case_slug(ANSWERS_DIR + "/"), SLUG)

    def test_rejects_a_path_traversal(self) -> None:
        """A name that isn't filename-safe falls back, never builds a path."""
        self.assertEqual(run_dir.case_slug("/cases/.."), run_dir.SLUG_UNKNOWN)

    def test_rejects_an_empty_name(self) -> None:
        """An empty directory name falls back."""
        self.assertEqual(run_dir.case_slug(""), run_dir.SLUG_UNKNOWN)

    def test_rejects_a_name_with_a_space(self) -> None:
        """A space is not allowed in a slug."""
        self.assertEqual(run_dir.case_slug("/cases/my case"), run_dir.SLUG_UNKNOWN)


class DirNameTest(unittest.TestCase):
    """Tests for dir_name."""

    def test_name_format(self) -> None:
        """The name is run-{slug}-{utc time}."""
        self.assertEqual(run_dir.dir_name(ANSWERS_DIR, STARTED_AT), EXPECTED_DIR)

    def test_converts_to_utc(self) -> None:
        """A non-UTC start time is named by its UTC equivalent."""
        local = STARTED_AT.astimezone(timezone.max)
        self.assertEqual(run_dir.dir_name(ANSWERS_DIR, local), EXPECTED_DIR)

    def test_sorts_chronologically_within_a_case(self) -> None:
        """Later runs of one case sort after earlier ones, so a glob of a
        case's run directories is in the order they were graded.
        """
        later = STARTED_AT.replace(hour=STARTED_AT.hour + 1)
        self.assertLess(
            run_dir.dir_name(ANSWERS_DIR, STARTED_AT), run_dir.dir_name(ANSWERS_DIR, later))


class CreateTest(unittest.TestCase):
    """Tests for create."""

    def test_creates_the_directory(self) -> None:
        """The directory is created under runs_dir and returned."""
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.create(ANSWERS_DIR, STARTED_AT, Path(tmp))
            self.assertEqual(path, Path(tmp) / EXPECTED_DIR)
            self.assertTrue(path.is_dir())

    def test_creates_missing_parents(self) -> None:
        """A runs directory that doesn't exist yet is created."""
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.create(ANSWERS_DIR, STARTED_AT, Path(tmp) / "runs")
            self.assertTrue(path.is_dir())

    def test_refuses_an_existing_directory(self) -> None:
        """A second run with the same name is an error, never a reuse: two
        runs' grades and logs must not land in one directory.
        """
        with tempfile.TemporaryDirectory() as tmp:
            first = run_dir.create(ANSWERS_DIR, STARTED_AT, Path(tmp))
            self.assertIsInstance(first, Path)
            second = run_dir.create(ANSWERS_DIR, STARTED_AT, Path(tmp))
            self.assertIsInstance(second, Exception)

    def test_returns_the_error_when_the_parent_cannot_be_made(self) -> None:
        """A runs directory that can't exist returns the OSError."""
        with tempfile.NamedTemporaryFile() as blocker:
            result = run_dir.create(ANSWERS_DIR, STARTED_AT, Path(blocker.name) / "runs")
            self.assertIsInstance(result, Exception)


class WriteMetadataTest(unittest.TestCase):
    """Tests for write_metadata."""

    def test_writes_run_json(self) -> None:
        """run.json parses back to every field it was given."""
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.write_metadata(Path(tmp), METADATA)
            self.assertEqual(path, Path(tmp) / run_dir.METADATA_FILENAME)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written["run_id"], METADATA.run_id)
            self.assertEqual(written["command"], list(METADATA.command))
            self.assertEqual(written["rubric_entries"], 7)

    def test_holds_no_judge_settings(self) -> None:
        """The judge's configuration is not in run.json: every grade records
        it, tied to the grades it produced, and nothing here can carry the
        HTTP headers by accident.
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.write_metadata(Path(tmp), METADATA)
            written = json.loads(path.read_text(encoding="utf-8"))
            for absent in ("judge_config", "provider_url", "http_headers", "temperature"):
                self.assertNotIn(absent, written)

    def test_returns_the_error_when_the_directory_is_missing(self) -> None:
        """A run directory that doesn't exist returns the OSError."""
        with tempfile.TemporaryDirectory() as tmp:
            result = run_dir.write_metadata(Path(tmp) / "missing", METADATA)
            self.assertIsInstance(result, Exception)


class WriteAnswerCopyTest(unittest.TestCase):
    """Tests for write_answer_copy."""

    def test_writes_the_answer_text(self) -> None:
        """The copy is named QUESTION_ANSWERS.md and holds the graded text."""
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.write_answer_copy(Path(tmp), ANSWER_TEXT)
            self.assertEqual(path, Path(tmp) / run_dir.ANSWER_FILENAME)
            self.assertEqual(path.read_text(encoding="utf-8"), ANSWER_TEXT)

    def test_the_copy_matches_the_bytes_that_were_hashed(self) -> None:
        """What is written round-trips to the same UTF-8 bytes the run read,
        so the copy matches the answer_file hash on every grade beside it.
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = run_dir.write_answer_copy(Path(tmp), ANSWER_TEXT)
            self.assertEqual(path.read_bytes(), ANSWER_TEXT.encode("utf-8"))

    def test_returns_the_error_when_the_directory_is_missing(self) -> None:
        """A run directory that doesn't exist returns the OSError."""
        with tempfile.TemporaryDirectory() as tmp:
            result = run_dir.write_answer_copy(Path(tmp) / "missing", ANSWER_TEXT)
            self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
