# (C) %COMPANY%
"""`search` and `timeline` over a case database (doc/DESIGN.md §6).

Both return events oldest first (ties broken by event id, R7), capped at a
limit and reported against the full match count (R6). Every call is logged
with the events it returned, which is what the dashboard tab draws. Records
only: nothing here ranks, labels or concludes (R5).
"""

import json
import logging
import sqlite3

from . import semantics, store, strings, times
from dataclasses import dataclass
from typing import Any, Mapping

# CONSTS
LOGGER = logging.getLogger(__name__)
ACTION_SEARCH = "search"
ACTION_TIMELINE = "timeline"
DEFAULT_LIMIT = 50  # set without reference to any case (R2)
MAX_LIMIT = 500
# Events stop being added past this many characters of JSON-escaped output,
# well under Hermes's 100,000-character spill-to-file threshold (doc/HERMES.md).
OUTPUT_BUDGET_CHARS = 40_000
KEY_HOST = "host"
KEY_CATEGORY = "category"
KEY_KIND = "kind"
KEY_TEXT = "text"
KEY_START = "start"
KEY_END = "end"
KEY_LIMIT = "limit"
STRING_KEYS = (KEY_HOST, KEY_CATEGORY, KEY_KIND, KEY_TEXT, KEY_START, KEY_END)
SQL_SELECT = """SELECT e.id, e.ts_iso, e.host, e.category, e.kind, e.summary,
    s.path, s.member, e.ref FROM events e JOIN sources s ON s.id = e.source_id"""
SQL_COUNT = "SELECT COUNT(*) FROM events e"
SQL_ORDER_LIMIT = " ORDER BY e.ts, e.id LIMIT ?"
SQL_WHERE = " WHERE "
SQL_AND = " AND "
CLAUSE_HOST = "e.host = ? COLLATE NOCASE"
CLAUSE_CATEGORY = "e.category = ?"
CLAUSE_KIND = "e.kind = ?"
CLAUSE_START = "e.ts >= ?"
CLAUSE_END = "e.ts <= ?"
CLAUSE_TEXT = "(e.summary LIKE ? ESCAPE '\\' OR e.fields LIKE ? ESCAPE '\\')"
LIKE_ESCAPE = "\\"
LIKE_SPECIAL = ("\\", "%", "_")  # the escape character itself first
LIKE_ANY = "%"
PARAM_PAIR = "{key}={value}"
PARAM_SEP = " "
NO_FILTERS = "(no filters)"
ERROR_NOT_TEXT = "{key} must be a string"
ERROR_LIMIT = "limit must be a whole number of at least 1"
ERROR_CATEGORY = "category must be one of: {expected}"
ERROR_TIME = "{key} must be ISO 8601 with a timezone, e.g. 2024-01-31T13:05:00Z"
ERROR_WINDOW = "timeline needs both start and end"
ERROR_ORDER = "start must not be after end"


# TYPES
@dataclass(frozen=True)
class Query:
    """A validated search or timeline request. Times are UTC epoch seconds."""

    host: str | None = None
    category: str | None = None
    kind: str | None = None
    text: str | None = None
    start: float | None = None
    end: float | None = None
    limit: int = DEFAULT_LIMIT
    clamped: bool = False


@dataclass(frozen=True)
class Hit:
    """One returned event, with its citation (`file#EventRecordID=n` or `file:line`, R3)."""

    event_id: int
    ts_iso: str
    host: str
    category: str
    kind: str
    summary: str
    citation: str


@dataclass(frozen=True)
class Result:
    """What a search or timeline returned, and how much more there was."""

    action: str
    query_id: int
    params: str
    hits: tuple[Hit, ...]
    total: int
    limit: int
    clamped: bool
    over_budget: bool = False


# PUBLIC FUNCTIONS
def parse_query(params: Mapping[str, Any], require_window: bool) -> Query | Exception:
    """Validate tool arguments into a Query; errors say what to fix."""
    LOGGER.debug("parse_query(%d params, require_window=%s)", len(params), require_window)
    values = {key: string_param(params, key) for key in STRING_KEYS}
    bad = next((v for v in values.values() if isinstance(v, Exception)), None)
    window = bad or window_of(values[KEY_START], values[KEY_END], require_window)
    if isinstance(window, Exception):
        return window
    limit = limit_of(params.get(KEY_LIMIT))
    category = category_param(values[KEY_CATEGORY])
    failed = next((r for r in (limit, category) if isinstance(r, Exception)), None)
    if failed is not None:
        return failed
    return Query(host=values[KEY_HOST], category=category, kind=values[KEY_KIND],
                 text=values[KEY_TEXT], start=window[0], end=window[1],
                 limit=limit[0], clamped=limit[1])


def category_param(value: str | None) -> str | None | Exception:
    """An optional category, which must be one of semantics.CATEGORIES."""
    LOGGER.debug("category_param(%r)", value)
    if value is None or value in semantics.CATEGORIES:
        return value
    LOGGER.error("rejected an unknown category")
    return ValueError(ERROR_CATEGORY.format(expected=", ".join(semantics.CATEGORIES)))


def string_param(params: Mapping[str, Any], key: str) -> str | None | Exception:
    """An optional string argument; absent or blank means no filter."""
    LOGGER.debug("string_param(%s)", key)
    value = params.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        LOGGER.error("rejected a non-string %s", key)
        return ValueError(ERROR_NOT_TEXT.format(key=key))
    return value.strip() or None


def window_of(start: str | None, end: str | None,
              required: bool) -> tuple[float | None, float | None] | Exception:
    """Parse the optional (or, for timeline, required) time window; both ends inclusive."""
    LOGGER.debug("window_of(required=%s)", required)
    if required and (start is None or end is None):
        LOGGER.error("rejected a timeline without a window")
        return ValueError(ERROR_WINDOW)
    first = time_of(KEY_START, start)
    last = first if isinstance(first, Exception) else time_of(KEY_END, end)
    if isinstance(last, Exception):
        return last
    if first is not None and last is not None and first > last:
        LOGGER.error("rejected a window whose start is after its end")
        return ValueError(ERROR_ORDER)
    return first, last


def time_of(key: str, text: str | None) -> float | None | Exception:
    """Epoch seconds for an ISO bound, or None when the bound is absent."""
    LOGGER.debug("time_of(%s)", key)
    if text is None:
        return None
    epoch = times.epoch_from_iso(text)
    return ValueError(ERROR_TIME.format(key=key)) if isinstance(epoch, Exception) else epoch


def limit_of(value: Any) -> tuple[int, bool] | Exception:
    """The row limit and whether it was clamped; default when absent."""
    LOGGER.debug("limit_of(%r)", value)
    if value is None:
        return DEFAULT_LIMIT, False
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        LOGGER.error("rejected an invalid limit")
        return ValueError(ERROR_LIMIT)
    return min(value, MAX_LIMIT), value > MAX_LIMIT


def run(conn: sqlite3.Connection, action: str, query: Query) -> Result | Exception:
    """Count all matches, fetch the first `limit` oldest first, and log the call."""
    LOGGER.debug("run(%s)", action)
    where, args = where_clause(query)
    try:
        (total,) = conn.execute(SQL_COUNT + where, args).fetchone()
        rows = conn.execute(SQL_SELECT + where + SQL_ORDER_LIMIT, (*args, query.limit)).fetchall()
    except sqlite3.Error as err:
        LOGGER.error("%s query failed", action, exc_info=err)
        return err
    hits = fit(tuple(hit_of(row) for row in rows), OUTPUT_BUDGET_CHARS)
    params = params_text(query)
    query_id = store.add_query(conn, action, params, tuple(h.event_id for h in hits), total)
    if isinstance(query_id, Exception):
        return query_id
    return Result(action, query_id, params, hits, total, query.limit, query.clamped,
                  over_budget=len(hits) < len(rows))


def fit(hits: tuple[Hit, ...], budget: int) -> tuple[Hit, ...]:
    """The leading hits whose output fits in `budget` characters; always at least one.

    Only what fits is returned and logged as shown, so the tab never claims
    the agent saw events Hermes would have moved out of its context.
    """
    LOGGER.debug("fit(%d hits, %d chars)", len(hits), budget)
    used = 0
    for count, hit in enumerate(hits):
        used += sum(len(json.dumps(line)) for line in hit_lines(hit))
        if used > budget and count > 0:
            return hits[:count]
    return hits


def where_clause(query: Query) -> tuple[str, tuple]:
    """The SQL WHERE text and its arguments for the query's filters."""
    LOGGER.debug("where_clause()")
    filters = ((CLAUSE_HOST, (query.host,)), (CLAUSE_CATEGORY, (query.category,)),
               (CLAUSE_KIND, (query.kind,)), (CLAUSE_START, (query.start,)),
               (CLAUSE_END, (query.end,)), (CLAUSE_TEXT, like_args(query.text)))
    used = tuple((clause, args) for clause, args in filters if args[0] is not None)
    if not used:
        return "", ()
    return (SQL_WHERE + SQL_AND.join(clause for clause, _ in used),
            tuple(arg for _, args in used for arg in args))


def like_args(text: str | None) -> tuple:
    """LIKE patterns for a substring: as written (summary), and JSON-escaped (fields).

    The fields column is JSON, where a backslash is stored doubled, so a
    Windows path typed as-is is matched in both places.
    """
    LOGGER.debug("like_args()")
    if text is None:
        return (None,)
    escaped_json = json.dumps(text, ensure_ascii=False)[1:-1]
    return like_pattern(text), like_pattern(escaped_json)


def like_pattern(text: str) -> str:
    """`%text%` with LIKE's wildcards escaped, so the text matches literally."""
    LOGGER.debug("like_pattern(%d chars)", len(text))
    for special in LIKE_SPECIAL:
        text = text.replace(special, LIKE_ESCAPE + special)
    return LIKE_ANY + text + LIKE_ANY


def hit_of(row: tuple) -> Hit:
    """A Hit from a SQL_SELECT row; the citation is source path plus in-file ref."""
    LOGGER.debug("hit_of(%d)", row[0])
    event_id, ts_iso, host, category, kind, summary, path, member, ref = row
    citation = store.display_path(path, member) + ref
    return Hit(event_id, ts_iso, host, category, kind, summary, citation)


def params_text(query: Query) -> str:
    """The query's filters as `key=value` text, for the result header and the tab."""
    LOGGER.debug("params_text()")
    pairs = ((KEY_HOST, query.host), (KEY_CATEGORY, query.category), (KEY_KIND, query.kind),
             (KEY_TEXT, query.text), (KEY_START, iso_or_none(query.start)),
             (KEY_END, iso_or_none(query.end)))
    used = tuple(PARAM_PAIR.format(key=k, value=json.dumps(v, ensure_ascii=False))
                 for k, v in pairs if v is not None)
    return PARAM_SEP.join(used) or NO_FILTERS


def iso_or_none(epoch: float | None) -> str | None:
    """ISO text for an epoch bound; None stays None."""
    LOGGER.debug("iso_or_none(%r)", epoch)
    if epoch is None:
        return None
    iso = times.iso_from_epoch(epoch)
    return str(epoch) if isinstance(iso, Exception) else iso


def result_lines(result: Result) -> tuple[str, ...]:
    """The result as text: header, two lines per event, and what was left out."""
    LOGGER.debug("result_lines(%s, %d hits)", result.action, len(result.hits))
    header = strings.text("result_header").format(
        action=result.action, params=result.params, returned=len(result.hits),
        total=result.total, limit=result.limit, max=MAX_LIMIT)
    clamped = (strings.text("result_clamped").format(max=MAX_LIMIT),) if result.clamped else ()
    clamped += (strings.text("result_budget").format(budget=OUTPUT_BUDGET_CHARS),) if result.over_budget else ()
    body = tuple(line for hit in result.hits for line in hit_lines(hit))
    return (header, *clamped, *(body or (strings.text("result_none"),)), *more_lines(result))


def hit_lines(hit: Hit) -> tuple[str, str]:
    """Two lines for one event: what and when, then summary and citation."""
    LOGGER.debug("hit_lines(%d)", hit.event_id)
    head = strings.text("hit_head").format(
        id=hit.event_id, ts=hit.ts_iso, host=hit.host, category=hit.category, kind=hit.kind)
    return head, strings.text("hit_body").format(summary=hit.summary, citation=hit.citation)


def more_lines(result: Result) -> tuple[str, ...]:
    """A hint line when matches were left out by the limit; nothing otherwise."""
    LOGGER.debug("more_lines(%d of %d)", len(result.hits), result.total)
    remaining = result.total - len(result.hits)
    if remaining <= 0:
        return ()
    return (strings.text("result_more").format(remaining=remaining, max=MAX_LIMIT),)
