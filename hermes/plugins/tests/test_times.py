# (C) %COMPANY%
"""Tests for forensics_engine/times.py."""

import unittest

from forensics_engine import times

# CONSTS
WINDOWS_STAMP = "2030-01-02T03:04:05.1234567Z"
EPOCH_AT_STAMP = 1893553445.123456
ISO_AT_STAMP = "2030-01-02T03:04:05.123456Z"


# TYPES
class EpochFromIsoTest(unittest.TestCase):
    """Tests for epoch_from_iso."""

    def test_seven_fraction_digits_are_truncated(self) -> None:
        """Windows' 7-digit fraction parses, truncated to microseconds."""
        self.assertAlmostEqual(times.epoch_from_iso(WINDOWS_STAMP), EPOCH_AT_STAMP, places=6)

    def test_offset_form_equals_z_form(self) -> None:
        """+00:00 and Z mean the same instant."""
        self.assertEqual(times.epoch_from_iso("2030-01-02T03:04:05+00:00"),
                         times.epoch_from_iso("2030-01-02T03:04:05Z"))

    def test_naive_timestamp_is_an_error(self) -> None:
        """A timestamp without a timezone is never assumed to be UTC."""
        self.assertIsInstance(times.epoch_from_iso("2030-01-02T03:04:05"), Exception)

    def test_garbage_is_an_error(self) -> None:
        """Text that is not a timestamp returns an error, never raises."""
        self.assertIsInstance(times.epoch_from_iso("yesterday"), Exception)

    def test_empty_is_an_error(self) -> None:
        """An empty string returns an error."""
        self.assertIsInstance(times.epoch_from_iso(""), Exception)


class IsoFromEpochTest(unittest.TestCase):
    """Tests for iso_from_epoch."""

    def test_round_trip(self) -> None:
        """Formatting reproduces the instant with a Z suffix."""
        self.assertEqual(times.iso_from_epoch(times.epoch_from_iso(WINDOWS_STAMP)), ISO_AT_STAMP)

    def test_out_of_range_is_an_error(self) -> None:
        """An absurd epoch returns an error, never raises."""
        self.assertIsInstance(times.iso_from_epoch(1e20), Exception)


class TruncateFractionTest(unittest.TestCase):
    """Tests for truncate_fraction."""

    def test_no_fraction_is_unchanged(self) -> None:
        """A timestamp without a fraction passes through."""
        self.assertEqual(times.truncate_fraction("2030-01-02T03:04:05Z"), "2030-01-02T03:04:05Z")

    def test_suffix_is_kept(self) -> None:
        """Only the digits are cut; the offset after them is kept."""
        self.assertEqual(times.truncate_fraction("03:04:05.1234567+00:00"), "03:04:05.123456+00:00")


if __name__ == "__main__":
    unittest.main()
