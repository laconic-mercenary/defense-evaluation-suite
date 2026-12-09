# (C) %COMPANY%
"""Dashboard back end for the Forensics tab: `GET /api/plugins/forensics/view`.

Hermes loads this file as a standalone module, not as part of the plugin
package (doc/HERMES.md §7), so it reaches the engine by putting the plugin
directory on `sys.path` and importing `forensics_engine` by its unique name.

The route shows the case whose database changed most recently (one
investigation at a time — doc/DESIGN.md §8). The page sends the case and
version it already has; the HTML is sent only when either has changed.
"""

import contextlib
import logging
import sqlite3
import sys

from fastapi import APIRouter
from pathlib import Path

# CONSTS
LOGGER = logging.getLogger(__name__)
PLUGIN_DIR = Path(__file__).resolve().parents[1]
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

from forensics_engine import store, strings, view  # noqa: E402  (needs the path above)

PLUGIN_NAME = "forensics"
DB_FILES = (store.DB_NAME, store.DB_NAME + "-wal")  # WAL writes may not touch case.db itself
READ_ONLY_URI = "file:{path}?mode=ro"
KEY_CASE = "case"
KEY_VERSION = "version"
KEY_HTML = "html"
NO_VERSION = -1
router = APIRouter()


# PUBLIC FUNCTIONS
@router.get("/view")
def get_view(case: str = "", version: int = NO_VERSION) -> dict:
    """The latest case's fragment, or `html: null` when the caller's copy is current.

    A route handler is an entry point (CODING_STANDARDS.md): the one place
    a broad `try` is allowed. Errors are shown in the tab, never raised.
    """
    LOGGER.debug("get_view(%r, %d)", case, version)
    try:
        return current_view(case, version)
    except Exception as err:  # dashboard boundary: log and show, never raise
        LOGGER.critical("forensics view crashed", exc_info=err)
        return message(strings.text("tab_error"))


def current_view(known_case: str, known_version: int) -> dict:
    """Find the newest case, read its version, and render only if it changed."""
    LOGGER.debug("current_view()")
    path = latest_case(data_dir() / store.CASES_DIR)
    if path is None:
        return message(strings.text("tab_no_case"))
    with contextlib.closing(sqlite3.connect(READ_ONLY_URI.format(path=path), uri=True)) as conn:
        latest = view.version(conn)
        if isinstance(latest, Exception):
            return message(strings.text("tab_error"))
        case = path.parent.name
        if case == known_case and latest == known_version:
            return {KEY_CASE: case, KEY_VERSION: latest, KEY_HTML: None}
        data = view.load(conn)
    if isinstance(data, Exception):
        return message(strings.text("tab_error"))
    return {KEY_CASE: case, KEY_VERSION: latest, KEY_HTML: view.render(data)}


def latest_case(cases_dir: Path) -> Path | None:
    """The `case.db` whose files changed most recently, or None when there are no cases."""
    LOGGER.debug("latest_case(%s)", cases_dir)
    databases = tuple(cases_dir.glob("*/" + store.DB_NAME)) if cases_dir.is_dir() else ()
    if not databases:
        return None
    return max(databases, key=changed_at)


def changed_at(db: Path) -> float:
    """Latest modification time across a database and its write-ahead log."""
    LOGGER.debug("changed_at(%s)", db)
    files = (db.parent / name for name in DB_FILES)
    return max((f.stat().st_mtime for f in files if f.exists()), default=0.0)


def message(text: str) -> dict:
    """A response that shows `text` in place of a case."""
    LOGGER.debug("message()")
    return {KEY_CASE: None, KEY_VERSION: NO_VERSION, KEY_HTML: view.render_message(text)}


def data_dir() -> Path:
    """`<HERMES_HOME>/plugin-data/forensics/` — the same directory the tool writes to."""
    LOGGER.debug("data_dir()")
    # Imported here, not at the top: the dashboard provides it at runtime only.
    from plugins.plugin_storage import plugin_data_dir
    return Path(plugin_data_dir(PLUGIN_NAME))
