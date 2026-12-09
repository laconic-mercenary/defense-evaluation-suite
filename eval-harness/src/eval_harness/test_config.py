# (C) %COMPANY%
"""Tests for config.py's validators, which the command-line overrides share
with the environment getters.
"""

import config
import math
import unittest

# CONSTS
OUT_OF_RANGE_K = (config.K_MIN - 1, config.K_MAX + 1)
OUT_OF_RANGE_TEMPERATURE = (config.TEMPERATURE_MIN - 0.1, config.TEMPERATURE_MAX + 0.1)


# TYPES
class ValidateKTest(unittest.TestCase):
    """Tests for validate_k."""

    def test_accepts_the_bounds(self) -> None:
        """Both ends of the allowed range are allowed."""
        for value in (config.K_MIN, config.K_MAX):
            self.assertEqual(config.validate_k(value), value)

    def test_rejects_out_of_range(self) -> None:
        """A value outside the range exits rather than grading with it."""
        for value in OUT_OF_RANGE_K:
            with self.assertRaises(SystemExit):
                config.validate_k(value)

    def test_the_message_names_where_the_value_came_from(self) -> None:
        """A bad override blames the flag, a bad .env value blames the variable."""
        with self.assertLogs(level="CRITICAL") as caught:
            with self.assertRaises(SystemExit):
                config.validate_k(OUT_OF_RANGE_K[1])
        self.assertIn(config.ARG_JUDGE_K, caught.output[0])
        with self.assertLogs(level="CRITICAL") as caught:
            with self.assertRaises(SystemExit):
                config.validate_k(OUT_OF_RANGE_K[1], config.ENV_K)
        self.assertIn(config.ENV_K, caught.output[0])


class ValidateTemperatureTest(unittest.TestCase):
    """Tests for validate_temperature."""

    def test_accepts_the_bounds(self) -> None:
        """Both ends of the allowed range are allowed."""
        for value in (config.TEMPERATURE_MIN, config.TEMPERATURE_MAX):
            self.assertEqual(config.validate_temperature(value), value)

    def test_rejects_out_of_range(self) -> None:
        """A value outside the range exits rather than grading with it."""
        for value in OUT_OF_RANGE_TEMPERATURE:
            with self.assertRaises(SystemExit):
                config.validate_temperature(value)

    def test_rejects_not_a_number(self) -> None:
        """NaN compares false against every bound, so it is rejected explicitly."""
        with self.assertRaises(SystemExit):
            config.validate_temperature(math.nan)


# INLINE RUN
if __name__ == "__main__":
    unittest.main()
