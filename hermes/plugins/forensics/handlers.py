# (C) %COMPANY%
"""Hermes boundary for the evidence_graph tool.

Hermes requires a tool handler to return a JSON string and never raise
(doc/HERMES.md §3). `evidence_graph` is therefore an entry point in the
sense of CODING_STANDARDS.md: the one place a broad `try` is allowed.
Everything else is in `forensics_engine.actions`, which does not import
Hermes.
"""

import contextlib
import json
import logging
import os

from .forensics_engine import actions, store
from pathlib import Path
from typing import Any

# CONSTS
LOGGER = logging.getLogger(__name__)
PLUGIN_NAME = "forensics"
KEY_ACTION = "action"
KEY_ERROR = "error"
KEY_OUTPUT = "output"
KEY_SESSION = "session_id"
UNKNOWN_SESSION = ""
ERROR_ARGS = "arguments must be a JSON object"
ERROR_INTERNAL = "internal error in evidence_graph; see the Hermes agent log"


# PUBLIC FUNCTIONS
def evidence_graph(args: dict, **kwargs: Any) -> str:
    """Run one evidence_graph call; always return a JSON string."""
    LOGGER.debug("evidence_graph(action=%r)", args.get(KEY_ACTION) if isinstance(args, dict) else None)
    try:
        result = dispatch(args, kwargs.get(KEY_SESSION) or UNKNOWN_SESSION)
        if isinstance(result, Exception):
            LOGGER.error("evidence_graph call failed: %s", result)
            return json.dumps({KEY_ERROR: str(result)})
        return json.dumps({KEY_OUTPUT: result})
    except Exception as err:  # Hermes boundary: never raise (CODING_STANDARDS: entry point)
        LOGGER.critical("evidence_graph crashed", exc_info=err)
        return json.dumps({KEY_ERROR: ERROR_INTERNAL})


def dispatch(args: Any, session_id: str) -> str | Exception:
    """Open this session's case database and run the action against the working directory."""
    LOGGER.debug("dispatch(session_id=%r)", session_id)
    if not isinstance(args, dict):
        return ValueError(ERROR_ARGS)
    path = store.case_db_path(data_dir(), session_id)
    conn = path if isinstance(path, Exception) else store.open_db(path)
    if isinstance(conn, Exception):
        return conn
    with contextlib.closing(conn):
        return actions.run_action(conn, Path(os.getcwd()), args.get(KEY_ACTION), args)


def data_dir() -> Path:
    """`<HERMES_HOME>/plugin-data/forensics/` (doc/HERMES.md §5)."""
    LOGGER.debug("data_dir()")
    # Imported here, not at the top: Hermes provides it at runtime only, and the
    # unit tests replace this function instead.
    from plugins.plugin_storage import plugin_data_dir
    return Path(plugin_data_dir(PLUGIN_NAME))
