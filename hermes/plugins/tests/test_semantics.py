# (C) %COMPANY%
"""Tests for forensics_engine/semantics.py."""

import unittest

from forensics_engine import semantics


# TYPES
class CategoryTest(unittest.TestCase):
    """Tests for category_of."""

    def test_sysmon_process_creation(self) -> None:
        """Sysmon event 1 is process creation."""
        self.assertEqual(semantics.category_of("winevt:Microsoft-Windows-Sysmon:1"), semantics.PROCESS)

    def test_security_logon(self) -> None:
        """Security 4624 is an authentication event."""
        self.assertEqual(semantics.category_of("winevt:Microsoft-Windows-Security-Auditing:4624"),
                         semantics.AUTH)

    def test_zeek_log_types(self) -> None:
        """Zeek conn is network, dns is dns, smtp is mail."""
        kinds = ("zeek:conn", "zeek:dns", "zeek:smtp")
        self.assertEqual([semantics.category_of(k) for k in kinds],
                         [semantics.NETWORK, semantics.DNS, semantics.MAIL])

    def test_unmapped_is_other(self) -> None:
        """An unknown kind is `other`, never dropped."""
        self.assertEqual(semantics.category_of("winevt:Some-Provider:9999"), semantics.OTHER)


class SummaryTest(unittest.TestCase):
    """Tests for summary_of and clip."""

    def test_display_order_not_field_order(self) -> None:
        """Summary fields follow SUMMARY_FIELDS order, whatever order the record had."""
        fields = {"CommandLine": "x --y", "Image": "C:\\x.exe", "Unlisted": "z"}
        self.assertEqual(semantics.summary_of(fields), "Image=C:\\x.exe CommandLine=x --y")

    def test_empty_and_zeek_unset_values_are_left_out(self) -> None:
        """Empty strings and Zeek's "-" don't clutter the summary."""
        self.assertEqual(semantics.summary_of({"query": "-", "uid": "", "proto": "udp"}), "proto=udp")

    def test_long_values_are_clipped(self) -> None:
        """A value over MAX_VALUE_CHARS is cut and marked."""
        clipped = semantics.clip("a" * (semantics.MAX_VALUE_CHARS + 50))
        self.assertEqual(len(clipped), semantics.MAX_VALUE_CHARS)
        self.assertTrue(clipped.endswith(semantics.ELLIPSIS))


if __name__ == "__main__":
    unittest.main()
