# (C) %COMPANY%
"""Parse Windows event XML (`<Events><Event xmlns=…>`), any provider.

Streams with `iterparse` and clears each event after use, so a 50 MB file
never becomes a tree in memory. Security, Sysmon and every other provider
share this layout; the parser knows the layout, not what events mean.
"""

import logging
import xml.etree.ElementTree as ET

from . import times
from .records import (REASON_BAD_TIME, REASON_NO_RECORD_ID, REASON_NO_SYSTEM,
                      REASON_STREAM_ERROR, UNKNOWN_HOST, Record, Unparsed)
from typing import BinaryIO, Iterator

# CONSTS
LOGGER = logging.getLogger(__name__)
NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"
TAG_EVENT = NS + "Event"
TAG_SYSTEM = NS + "System"
TAG_PROVIDER = NS + "Provider"
TAG_TIME_CREATED = NS + "TimeCreated"
TAG_EVENT_DATA = NS + "EventData"
TAG_USER_DATA = NS + "UserData"
TAG_DATA = NS + "Data"
ATTR_NAME = "Name"
ATTR_SYSTEM_TIME = "SystemTime"
FIELD_PROVIDER = "Provider"
FIELD_TIME = "SystemTime"
FIELD_EVENT_ID = "EventID"
FIELD_RECORD_ID = "EventRecordID"
FIELD_COMPUTER = "Computer"
SYSTEM_TEXT_FIELDS = (FIELD_EVENT_ID, FIELD_RECORD_ID, "Channel", FIELD_COMPUTER)
UNNAMED_DATA = "Data[{index}]"
KIND_FORMAT = "winevt:{provider}:{event_id}"
REF_FORMAT = "#EventRecordID={record_id}"
REF_UNKNOWN = "#EventRecordID=?"
REF_STREAM = "#stream"
EVENT_START = "start"
EVENT_END = "end"
NS_CLOSE = "}"


# PUBLIC FUNCTIONS
def parse(stream: BinaryIO, path: str) -> Iterator[Record | Unparsed]:
    """Yield one Record or Unparsed per <Event>; a broken stream ends with one Unparsed."""
    LOGGER.debug("winevt.parse(%s)", path)
    root = None
    try:
        for event, elem in ET.iterparse(stream, events=(EVENT_START, EVENT_END)):
            root = elem if root is None else root
            if event == EVENT_END and elem.tag == TAG_EVENT:
                yield _event_record(elem)
                root.clear()
    except ET.ParseError as err:
        LOGGER.warning("cannot parse the rest of %s as XML", path, exc_info=err)
        yield Unparsed(REF_STREAM, REASON_STREAM_ERROR)


# PRIVATE FUNCTIONS
def _event_record(event: ET.Element) -> Record | Unparsed:
    """Turn one <Event> element into a Record, or Unparsed with a reason."""
    system = event.find(TAG_SYSTEM)
    if system is None:
        return Unparsed(REF_UNKNOWN, REASON_NO_SYSTEM)
    meta = _system_fields(system)
    if not meta[FIELD_RECORD_ID]:
        return Unparsed(REF_UNKNOWN, REASON_NO_RECORD_ID)
    ref = REF_FORMAT.format(record_id=meta[FIELD_RECORD_ID])
    ts = times.epoch_from_iso(meta[FIELD_TIME])
    ts_iso = ts if isinstance(ts, Exception) else times.iso_from_epoch(ts)
    if isinstance(ts_iso, Exception):
        return Unparsed(ref, REASON_BAD_TIME)
    return _build_record(ts, ts_iso, ref, meta, _data_fields(event))


def _build_record(ts: float, ts_iso: str, ref: str, meta: dict[str, str],
                 data: dict[str, str]) -> Record:
    """Assemble a Record; System fields win over same-named event data."""
    kind = KIND_FORMAT.format(provider=meta[FIELD_PROVIDER], event_id=meta[FIELD_EVENT_ID])
    host = meta[FIELD_COMPUTER] or UNKNOWN_HOST
    return Record(ts, ts_iso, host, kind, ref, tuple(sorted({**data, **meta}.items())))


def _system_fields(system: ET.Element) -> dict[str, str]:
    """Provider, SystemTime, EventID, EventRecordID, Channel, Computer from <System>."""
    values = {
        FIELD_PROVIDER: _attribute(system.find(TAG_PROVIDER), ATTR_NAME),
        FIELD_TIME: _attribute(system.find(TAG_TIME_CREATED), ATTR_SYSTEM_TIME),
    }
    for name in SYSTEM_TEXT_FIELDS:
        values[name] = _text_of(system.find(NS + name))
    return values


def _data_fields(event: ET.Element) -> dict[str, str]:
    """Event payload: <EventData> named <Data>, else <UserData> leaves, else nothing."""
    event_data = event.find(TAG_EVENT_DATA)
    if event_data is not None:
        return _named_data(event_data)
    user_data = event.find(TAG_USER_DATA)
    return _leaf_data(user_data) if user_data is not None else {}


def _named_data(event_data: ET.Element) -> dict[str, str]:
    """<Data Name="x">v</Data> pairs; unnamed <Data> become Data[i]."""
    values = {}
    for index, item in enumerate(event_data.findall(TAG_DATA)):
        values[item.get(ATTR_NAME) or UNNAMED_DATA.format(index=index)] = _text_of(item)
    return values


def _leaf_data(user_data: ET.Element) -> dict[str, str]:
    """Every leaf element under <UserData>, keyed by its local (un-namespaced) tag."""
    values = {}
    for element in user_data.iter():
        if element is not user_data and len(element) == 0:
            values[_local_name(element.tag)] = _text_of(element)
    return values


def _attribute(element: ET.Element | None, name: str) -> str:
    """An attribute's value, or "" when the element or attribute is missing."""
    return "" if element is None else element.get(name, "")


def _text_of(element: ET.Element | None) -> str:
    """An element's stripped text, or "" when missing or empty."""
    return "" if element is None or element.text is None else element.text.strip()


def _local_name(tag: str) -> str:
    """Strip the `{namespace}` prefix from an element tag."""
    return tag.rpartition(NS_CLOSE)[2]
