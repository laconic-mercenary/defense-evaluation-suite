# (C) %COMPANY%
"""Parse Zeek JSON-lines logs (conn, dns, ssl, smtp, … — any log type)."""

import json
import logging

from . import formats, times
from .records import (REASON_BAD_JSON, REASON_BAD_TIME, UNKNOWN_HOST, Record,
                      Unparsed)
from pathlib import PurePosixPath
from typing import BinaryIO, Iterator

# CONSTS
LOGGER = logging.getLogger(__name__)
KIND_PREFIX = "zeek:"
REF_LINE = ":{number}"
FIRST_LINE = 1
STEM_SEP = "."
TIME_KEY = "ts"


# PUBLIC FUNCTIONS
def parse(stream: BinaryIO, path: str) -> Iterator[Record | Unparsed]:
    """Yield one Record or Unparsed per non-blank line of a Zeek JSON log."""
    LOGGER.debug("zeek.parse(%s)", path)
    log_type, host = _log_type_of(path), _host_of(path)
    for number, raw in enumerate(stream, start=FIRST_LINE):
        if raw.strip():
            yield _parse_line(raw, number, log_type, host)


# PRIVATE FUNCTIONS
def _parse_line(raw: bytes, number: int, log_type: str, host: str) -> Record | Unparsed:
    """Parse one Zeek JSON line; anything unusable becomes Unparsed with its line."""
    ref = REF_LINE.format(number=number)
    obj = formats.json_object(raw)
    if isinstance(obj, Exception):
        return Unparsed(ref, REASON_BAD_JSON)
    ts = _epoch_of(obj.get(TIME_KEY))
    if isinstance(ts, Exception):
        return Unparsed(ref, REASON_BAD_TIME)
    ts_iso = times.iso_from_epoch(ts)
    if isinstance(ts_iso, Exception):
        return Unparsed(ref, REASON_BAD_TIME)
    return Record(ts, ts_iso, host, KIND_PREFIX + log_type, ref, _flatten(obj))


def _epoch_of(value: object) -> float | Exception:
    """Zeek writes `ts` as epoch seconds, or as ISO 8601 when so configured."""
    if isinstance(value, bool):
        return TypeError(type(value).__name__)
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return times.epoch_from_iso(value)
    return TypeError(type(value).__name__)


def _flatten(obj: dict) -> tuple[tuple[str, str], ...]:
    """Every field as sorted (name, text) pairs; non-strings as compact JSON."""
    return tuple(sorted((str(key), _as_text(value)) for key, value in obj.items()))


def _as_text(value: object) -> str:
    """A field value as text: strings unchanged, everything else as JSON."""
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True)


def _log_type_of(path: str) -> str:
    """Zeek's log type is the file's stem by Zeek's own naming: conn.json → conn."""
    return PurePosixPath(path).name.split(STEM_SEP, 1)[0]


def _host_of(path: str) -> str:
    """The sensor: the name of the directory holding the log."""
    return PurePosixPath(path).parent.name or UNKNOWN_HOST
