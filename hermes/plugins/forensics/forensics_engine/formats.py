# (C) %COMPANY%
"""Identify an evidence file's container format by sniffing its first bytes.

Never by its name (doc/DESIGN.md §4): formats are recognised by content, so
a renamed or extension-less file is still read, and a mislabelled one is
not misread.
"""

import json
import logging

# CONSTS
LOGGER = logging.getLogger(__name__)
FORMAT_WINEVT = "winevt"
FORMAT_ZEEK = "zeek"
FORMAT_APPLEDOUBLE = "appledouble"
FORMAT_GZIP = "gzip"
PARSEABLE_FORMATS = frozenset({FORMAT_WINEVT, FORMAT_ZEEK})
HEAD_BYTES = 4096
APPLEDOUBLE_MAGIC = b"\x00\x05\x16\x07"
GZIP_MAGIC = b"\x1f\x8b"
UTF8_BOM = b"\xef\xbb\xbf"
NEWLINE = b"\n"
XML_DECLARATION = b"<?xml"
WINEVT_ROOT = b"<Events"
WINEVT_NAMESPACE = b"http://schemas.microsoft.com/win/2004/08/events/event"
ZEEK_TIME_KEY = "ts"
ZEEK_ID_KEYS = ("uid", "id.orig_h")
ERROR_NOT_OBJECT = "JSON value is not an object"


# PUBLIC FUNCTIONS
def sniff(head: bytes) -> str | None:
    """Return the container format of a file from its first bytes, or None.

    Besides the parseable formats, recognises two that are reported but not
    parsed: macOS AppleDouble metadata (`._*` files added by macOS `tar`)
    and gzip data (an archive nested inside an archive).
    """
    LOGGER.debug("sniff(%d bytes)", len(head))
    if head.startswith(APPLEDOUBLE_MAGIC):
        return FORMAT_APPLEDOUBLE
    if head.startswith(GZIP_MAGIC):
        return FORMAT_GZIP
    text = head.removeprefix(UTF8_BOM).lstrip()
    if is_winevt(text):
        return FORMAT_WINEVT
    if is_zeek(text):
        return FORMAT_ZEEK
    return None


def is_winevt(text: bytes) -> bool:
    """True for Windows event XML: an XML declaration, <Events>, the event namespace."""
    LOGGER.debug("is_winevt(%d bytes)", len(text))
    return text.startswith(XML_DECLARATION) and WINEVT_ROOT in text and WINEVT_NAMESPACE in text


def is_zeek(text: bytes) -> bool:
    """True for Zeek JSON lines: the first line is an object with `ts` and a Zeek id key."""
    LOGGER.debug("is_zeek(%d bytes)", len(text))
    try:
        obj = json.loads(text.partition(NEWLINE)[0])
    except ValueError:  # a probe: "not JSON" is the answer, not a failure
        return False
    return isinstance(obj, dict) and ZEEK_TIME_KEY in obj and any(key in obj for key in ZEEK_ID_KEYS)


def json_object(line: bytes) -> dict | Exception:
    """Decode one line of UTF-8 JSON that must hold an object."""
    LOGGER.debug("json_object(%d bytes)", len(line))
    try:
        value = json.loads(line)
    except ValueError as err:
        LOGGER.error("cannot decode %d bytes as JSON", len(line), exc_info=err)
        return err
    if not isinstance(value, dict):
        LOGGER.error("cannot use JSON that is not an object (%d bytes)", len(line))
        return ValueError(ERROR_NOT_OBJECT)
    return value
