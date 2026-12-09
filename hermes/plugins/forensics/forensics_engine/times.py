# (C) %COMPANY%
"""Timestamp conversion between evidence formats and UTC epoch seconds."""

import datetime
import logging
import string

# CONSTS
LOGGER = logging.getLogger(__name__)
UTC = datetime.timezone.utc
ISO_SUFFIX_Z = "Z"
UTC_OFFSET = "+00:00"
FRACTION_SEP = "."
MAX_FRACTION_DIGITS = 6
ISO_TIMESPEC = "microseconds"
ERROR_NAIVE = "timestamp has no timezone"


# PUBLIC FUNCTIONS
def epoch_from_iso(text: str) -> float | Exception:
    """Parse an ISO 8601 timestamp with a timezone into UTC epoch seconds.

    Fractions longer than 6 digits (Windows writes 7) are truncated. A
    timestamp without a timezone is an error, never assumed to be UTC.
    """
    LOGGER.debug("epoch_from_iso(%d chars)", len(text))
    normalized = truncate_fraction(text.strip().replace(ISO_SUFFIX_Z, UTC_OFFSET))
    try:
        parsed = datetime.datetime.fromisoformat(normalized)
    except ValueError as err:
        LOGGER.error("cannot parse a timestamp of %d chars", len(text), exc_info=err)
        return err
    if parsed.tzinfo is None:
        LOGGER.error("cannot use a timestamp without a timezone (%d chars)", len(text))
        return ValueError(ERROR_NAIVE)
    return parsed.timestamp()


def iso_from_epoch(ts: float) -> str | Exception:
    """Format UTC epoch seconds as ISO 8601 with microseconds and a Z suffix."""
    LOGGER.debug("iso_from_epoch(%r)", ts)
    try:
        moment = datetime.datetime.fromtimestamp(ts, tz=UTC)
    except (OverflowError, OSError, ValueError) as err:
        LOGGER.error("cannot format epoch seconds %r", ts, exc_info=err)
        return err
    return moment.isoformat(timespec=ISO_TIMESPEC).replace(UTC_OFFSET, ISO_SUFFIX_Z)


def truncate_fraction(text: str) -> str:
    """Cut the fractional-seconds part of a timestamp to 6 digits."""
    LOGGER.debug("truncate_fraction(%d chars)", len(text))
    head, sep, rest = text.partition(FRACTION_SEP)
    if not sep:
        return text
    digits = len(rest) - len(rest.lstrip(string.digits))
    return head + sep + rest[:min(digits, MAX_FRACTION_DIGITS)] + rest[digits:]
