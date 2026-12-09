# (C) %COMPANY%
"""The tool's actions, Hermes-free: one function per action, text out (doc/DESIGN.md §6).

`run_action` is what the Hermes handler calls with an open case database
and the directory the investigation started in. Every call is logged as a
query, so the dashboard tab can draw it.
"""

import json
import logging
import sqlite3

from . import detail, ingest, query, store, strings
from pathlib import Path
from typing import Any, Mapping

# CONSTS
LOGGER = logging.getLogger(__name__)
ACTION_INGEST = "ingest"
ACTION_DETAIL = "detail"
ACTIONS = (ACTION_INGEST, query.ACTION_SEARCH, query.ACTION_TIMELINE, ACTION_DETAIL)
KEY_ROOT = "root"
KEY_IDS = "ids"
DEFAULT_ROOT = "."
SQL_HOSTS = "SELECT host, COUNT(*) FROM events GROUP BY host ORDER BY host"
SQL_CATEGORIES = "SELECT category, COUNT(*) FROM events GROUP BY category ORDER BY category"
SQL_KINDS = "SELECT kind, COUNT(*) FROM events GROUP BY kind ORDER BY kind"
SQL_SPAN = "SELECT MIN(ts_iso), MAX(ts_iso) FROM events"
COUNT_ITEM = "{name} ({count:,})"
ITEM_SEP = ", "
NEWLINE = "\n"
BLANK_LINE = ""
PARAM_FORMAT = "{key}={value}"
ERROR_ROOT = "root must be a path (a string) inside the investigation directory"
ERROR_ACTION = "unknown action; expected one of: {expected}"


# PUBLIC FUNCTIONS
def run_action(conn: sqlite3.Connection, base: Path, action: str,
               args: Mapping[str, Any]) -> str | Exception:
    """Run one action and return its text; anything but ingest indexes `.` first if needed."""
    LOGGER.debug("run_action(%s)", action)
    if action not in ACTIONS:
        LOGGER.error("rejected an unknown action")
        return ValueError(ERROR_ACTION.format(expected=ITEM_SEP.join(ACTIONS)))
    if action == ACTION_INGEST:
        lines = ingest_action(conn, base, args)
    else:
        prefix = ensure_ingested(conn, base)
        body = prefix if isinstance(prefix, Exception) else query_or_detail(conn, action, args)
        lines = body if isinstance(body, Exception) else (*prefix, *body)
    return lines if isinstance(lines, Exception) else NEWLINE.join(lines)


def query_or_detail(conn: sqlite3.Connection, action: str,
                    args: Mapping[str, Any]) -> tuple[str, ...] | Exception:
    """Dispatch search, timeline and detail."""
    LOGGER.debug("query_or_detail(%s)", action)
    if action == ACTION_DETAIL:
        return detail_action(conn, args)
    return query_action(conn, action, args)


def ingest_action(conn: sqlite3.Connection, base: Path,
                  args: Mapping[str, Any]) -> tuple[str, ...] | Exception:
    """Index the root (once per investigation); report sources and an overview."""
    LOGGER.debug("ingest_action()")
    root = args.get(KEY_ROOT) or DEFAULT_ROOT
    if not isinstance(root, str):
        LOGGER.error("rejected a non-string root")
        return ValueError(ERROR_ROOT)
    sources = ingest.ingest(conn, base, root)
    overview = sources if isinstance(sources, Exception) else overview_lines(conn)
    if isinstance(overview, Exception):
        return overview
    params = PARAM_FORMAT.format(key=KEY_ROOT, value=json.dumps(root))
    logged = store.add_query(conn, ACTION_INGEST, params, (), len(sources))
    return logged if isinstance(logged, Exception) else (*ingest.report_lines(sources), *overview)


def ensure_ingested(conn: sqlite3.Connection, base: Path) -> tuple[str, ...] | Exception:
    """Nothing if evidence is indexed; otherwise index `.` and say so."""
    LOGGER.debug("ensure_ingested()")
    indexed = store.has_sources(conn)
    if isinstance(indexed, Exception) or indexed:
        return indexed if isinstance(indexed, Exception) else ()
    lines = ingest_action(conn, base, {})
    return lines if isinstance(lines, Exception) else (strings.text("auto_ingested"), *lines, BLANK_LINE)


def query_action(conn: sqlite3.Connection, action: str,
                 args: Mapping[str, Any]) -> tuple[str, ...] | Exception:
    """search or timeline: validate, run, format."""
    LOGGER.debug("query_action(%s)", action)
    parsed = query.parse_query(args, require_window=action == query.ACTION_TIMELINE)
    result = parsed if isinstance(parsed, Exception) else query.run(conn, action, parsed)
    return result if isinstance(result, Exception) else query.result_lines(result)


def detail_action(conn: sqlite3.Connection, args: Mapping[str, Any]) -> tuple[str, ...] | Exception:
    """detail: validate ids, fetch, fit the budget, log what was shown, format."""
    LOGGER.debug("detail_action()")
    ids = detail.ids_of(args.get(KEY_IDS))
    found = ids if isinstance(ids, Exception) else detail.fetch(conn, ids)
    if isinstance(found, Exception):
        return found
    shown = detail.fit(found, query.OUTPUT_BUDGET_CHARS)
    params = PARAM_FORMAT.format(key=KEY_IDS, value=json.dumps(list(ids)))
    logged = store.add_query(conn, ACTION_DETAIL, params,
                             tuple(item.hit.event_id for item in shown), len(found))
    return logged if isinstance(logged, Exception) else detail.result_lines(shown, found, ids)


def overview_lines(conn: sqlite3.Connection) -> tuple[str, ...] | Exception:
    """Hosts, categories and kinds with event counts, and the time span: what to filter on."""
    LOGGER.debug("overview_lines()")
    try:
        hosts, categories, kinds = (conn.execute(sql).fetchall()
                                    for sql in (SQL_HOSTS, SQL_CATEGORIES, SQL_KINDS))
        first, last = conn.execute(SQL_SPAN).fetchone()
    except sqlite3.Error as err:
        LOGGER.error("cannot read the overview", exc_info=err)
        return err
    return (strings.text("overview_hosts").format(items=counted(hosts)),
            strings.text("overview_categories").format(items=counted(categories)),
            strings.text("overview_kinds").format(items=counted(kinds)),
            strings.text("overview_span").format(first=first, last=last))


def counted(rows: list[tuple[str, int]]) -> str:
    """`name (count), …` for grouped count rows."""
    LOGGER.debug("counted(%d)", len(rows))
    return ITEM_SEP.join(COUNT_ITEM.format(name=name, count=count) for name, count in rows)
