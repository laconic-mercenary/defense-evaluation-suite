# (C) %COMPANY%
"""`detail`: every stored field of a few events, by id (doc/DESIGN.md §6).

Search and timeline show a summary; this is how the agent reads the rest
of a record without unpacking the evidence. Output is bounded by a count
and by the same character budget as query results.
"""

import json
import logging
import sqlite3

from . import query, strings
from dataclasses import dataclass
from typing import Any

# CONSTS
LOGGER = logging.getLogger(__name__)
MAX_IDS = 10
MAX_VALUE_CHARS = 1000
SQL_DETAIL = """SELECT e.id, e.ts_iso, e.host, e.category, e.kind, e.summary,
    s.path, s.member, e.ref, e.fields FROM events e JOIN sources s ON s.id = e.source_id
    WHERE e.id IN ({marks}) ORDER BY e.ts, e.id"""
SQL_MARK = "?"
SQL_MARK_SEP = ", "
ID_SEP = ","
ELLIPSIS = "…"
ERROR_IDS = "ids must be a list of 1 to {max} event ids (the numbers after e: in search results)"


# TYPES
@dataclass(frozen=True)
class Detail:
    """One event with all of its fields, in the record's own order."""

    hit: query.Hit
    fields: tuple[tuple[str, str], ...]


# PUBLIC FUNCTIONS
def ids_of(value: Any) -> tuple[int, ...] | Exception:
    """Validate requested ids: a list (or comma-separated text) of positive integers, deduplicated."""
    LOGGER.debug("ids_of(%s)", type(value).__name__)
    items = value.split(ID_SEP) if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)):
        LOGGER.error("rejected ids that are not a list")
        return ValueError(ERROR_IDS.format(max=MAX_IDS))
    ids = tuple(dict.fromkeys(_as_id(item) for item in items))
    if not ids or len(ids) > MAX_IDS or None in ids:
        LOGGER.error("rejected %d ids", len(ids))
        return ValueError(ERROR_IDS.format(max=MAX_IDS))
    return ids


def fetch(conn: sqlite3.Connection, ids: tuple[int, ...]) -> tuple[Detail, ...] | Exception:
    """The events with these ids that exist, oldest first."""
    LOGGER.debug("fetch(%d ids)", len(ids))
    try:
        rows = conn.execute(SQL_DETAIL.format(marks=SQL_MARK_SEP.join(SQL_MARK for _ in ids)),
                            ids).fetchall()
    except sqlite3.Error as err:
        LOGGER.error("cannot read event details", exc_info=err)
        return err
    return tuple(Detail(query.hit_of(row[:-1]), tuple(json.loads(row[-1]).items())) for row in rows)


def fit(details: tuple[Detail, ...], budget: int) -> tuple[Detail, ...]:
    """The leading details whose output fits in `budget` characters; always at least one."""
    LOGGER.debug("fit(%d details, %d chars)", len(details), budget)
    used = 0
    for count, item in enumerate(details):
        used += sum(len(json.dumps(line)) for line in detail_lines(item))
        if used > budget and count > 0:
            return details[:count]
    return details


def detail_lines(item: Detail) -> tuple[str, ...]:
    """Head line, citation, then one line per field."""
    LOGGER.debug("detail_lines(%d)", item.hit.event_id)
    hit = item.hit
    head = strings.text("hit_head").format(
        id=hit.event_id, ts=hit.ts_iso, host=hit.host, category=hit.category, kind=hit.kind)
    fields = tuple(strings.text("detail_field").format(name=name, value=_clip(value))
                   for name, value in item.fields)
    return (head, strings.text("detail_citation").format(citation=hit.citation), *fields)


def result_lines(shown: tuple[Detail, ...], found: tuple[Detail, ...],
                 requested: tuple[int, ...]) -> tuple[str, ...]:
    """Header, each shown event, and notes for ids not found or cut by the budget."""
    LOGGER.debug("result_lines(%d shown, %d requested)", len(shown), len(requested))
    header = strings.text("detail_header").format(shown=len(shown), requested=len(requested))
    body = tuple(line for item in shown for line in detail_lines(item))
    found_ids = {item.hit.event_id for item in found}
    missing = tuple(i for i in requested if i not in found_ids)
    notes = ()
    if len(shown) < len(found):
        notes += (strings.text("result_budget").format(budget=query.OUTPUT_BUDGET_CHARS),)
    if missing:
        notes += (strings.text("detail_missing").format(ids=ID_SEP.join(map(str, missing))),)
    return (header, *body, *notes)


# PRIVATE FUNCTIONS
def _as_id(item: Any) -> int | None:
    """A positive integer id, or None if the item is not one."""
    if isinstance(item, str) and item.strip().isdigit():
        item = int(item)
    if isinstance(item, bool) or not isinstance(item, int) or item < 1:
        return None
    return item


def _clip(value: str) -> str:
    """Shorten a very long field value, marking the cut."""
    if len(value) <= MAX_VALUE_CHARS:
        return value
    return value[:MAX_VALUE_CHARS - len(ELLIPSIS)] + ELLIPSIS
