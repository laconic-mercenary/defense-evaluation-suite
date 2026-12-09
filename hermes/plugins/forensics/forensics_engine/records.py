# (C) %COMPANY%
"""Record types every parser yields, and the reason codes for unparsed ones."""

from dataclasses import dataclass

# CONSTS
UNKNOWN_HOST = "-"
REASON_BAD_JSON = "bad_json"
REASON_BAD_TIME = "bad_time"
REASON_NO_RECORD_ID = "no_record_id"
REASON_NO_SYSTEM = "no_system"
REASON_STREAM_ERROR = "stream_error"


# TYPES
@dataclass(frozen=True)
class Record:
    """One parsed evidence record.

    `ref` is the in-file part of the citation (`#EventRecordID=n` or
    `:line`); the caller prefixes the source path. `fields` holds every
    original field as sorted (name, value) pairs.
    """

    ts: float
    ts_iso: str
    host: str
    kind: str
    ref: str
    fields: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Unparsed:
    """One record that could not be parsed: where it was, and a reason code."""

    ref: str
    reason: str
