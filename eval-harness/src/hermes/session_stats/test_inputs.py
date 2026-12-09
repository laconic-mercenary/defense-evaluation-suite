# (C) %COMPANY%
"""Tests for inputs.py."""

import inputs
import tempfile
import unittest

from pathlib import Path

# CONSTS
DB_PATH = "db_path"
SESSION_ID = "20261028_120000_abc123"


# PRIVATE FUNCTIONS
def _args(
    db_path: str, session_id: str | None = None, start_time: float | None = None,
    end_time: float | None = None, transcript: bool = False,
) -> inputs.Args:
    """Return an Args with the given selection and nothing else set."""
    return inputs.Args(
        db_path=db_path, session_id=session_id, start_time=start_time, end_time=end_time,
        transcript=transcript,
    )


# TYPES
class ParseArgsTest(unittest.TestCase):
    """Tests for parse_args."""

    def test_session_id_alone(self) -> None:
        """A session id is enough: the time window is optional."""
        args = inputs.parse_args([DB_PATH, f"--sessionid={SESSION_ID}"])
        self.assertEqual(args.db_path, DB_PATH)
        self.assertEqual(args.session_id, SESSION_ID)
        self.assertIsNone(args.start_time)

    def test_window_alone(self) -> None:
        """A window with no session id is accepted and carried through."""
        args = inputs.parse_args([DB_PATH, "--starttime=100", "--endtime=200"])
        self.assertIsNone(args.session_id)
        self.assertEqual((args.start_time, args.end_time), (100.0, 200.0))

    def test_transcript_is_off_unless_asked_for(self) -> None:
        """The transcript holds answer-key material, so it is opt-in."""
        self.assertFalse(inputs.parse_args([DB_PATH, f"--sessionid={SESSION_ID}"]).transcript)
        self.assertTrue(inputs.parse_args([DB_PATH, f"--sessionid={SESSION_ID}", "--transcript"]).transcript)


class HasWindowTest(unittest.TestCase):
    """Tests for has_window."""

    def test_both_bounds(self) -> None:
        """Both bounds given is a window."""
        self.assertTrue(inputs.has_window(_args(DB_PATH, start_time=1.0, end_time=2.0)))

    def test_neither_bound(self) -> None:
        """Neither bound given is no window."""
        self.assertFalse(inputs.has_window(_args(DB_PATH, session_id=SESSION_ID)))


class ValidateArgsTest(unittest.TestCase):
    """Tests for validate_args."""

    def setUp(self) -> None:
        """Create a real, empty file to use as a valid db_path."""
        self._tmp = tempfile.NamedTemporaryFile(delete=False)
        self._tmp.close()

    def tearDown(self) -> None:
        """Remove the file created in setUp."""
        Path(self._tmp.name).unlink(missing_ok=True)

    def test_valid_window(self) -> None:
        """A real file and start_time < end_time passes through unchanged."""
        args = _args(self._tmp.name, start_time=100.0, end_time=200.0)
        self.assertEqual(inputs.validate_args(args), args)

    def test_valid_session_id_without_a_window(self) -> None:
        """A session id on its own is a complete selection."""
        args = _args(self._tmp.name, session_id=SESSION_ID)
        self.assertEqual(inputs.validate_args(args), args)

    def test_missing_file(self) -> None:
        """A db_path that doesn't exist is an error."""
        result = inputs.validate_args(_args("/no/such/file.db", session_id=SESSION_ID))
        self.assertIsInstance(result, Exception)

    def test_directory_not_a_file(self) -> None:
        """A db_path naming a directory is an error."""
        result = inputs.validate_args(_args(str(Path(self._tmp.name).parent), session_id=SESSION_ID))
        self.assertIsInstance(result, Exception)

    def test_no_selection_at_all(self) -> None:
        """Neither a session id nor a window identifies nothing, and is an error."""
        result = inputs.validate_args(_args(self._tmp.name))
        self.assertIsInstance(result, Exception)

    def test_half_a_window(self) -> None:
        """One bound of a window is an error, not a half-open search."""
        result = inputs.validate_args(_args(self._tmp.name, start_time=100.0))
        self.assertIsInstance(result, Exception)

    def test_start_not_before_end(self) -> None:
        """start_time >= end_time is an error."""
        result = inputs.validate_args(_args(self._tmp.name, start_time=200.0, end_time=100.0))
        self.assertIsInstance(result, Exception)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
