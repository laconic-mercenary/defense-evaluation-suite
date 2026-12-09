# (C) %COMPANY%
"""Tool schema: what the model reads to decide when and how to call the tool.

The description carries the usage guidance (doc/DESIGN.md §6): when to
ingest, that results are capped, how to cite. Hermes takes the schema as a
JSON-Schema `dict`; CODING_STANDARDS.md forbids module-level `dict`
constants, so it is built fresh by a function.
"""

import logging

from .forensics_engine import actions, detail, query, semantics

# CONSTS
LOGGER = logging.getLogger(__name__)
TOOL_NAME = "evidence_graph"
TOOLSET = "forensics"
ACTIONS = actions.ACTIONS
DESCRIPTION = (
    "Forensic evidence index for this investigation. Indexes Windows event log XML (Security, "
    "Sysmon, ...) and Zeek JSON logs, including files inside .tar.gz archives, and lets you "
    "query them without reading the files. "
    "Start with action='ingest' (root defaults to '.', the investigation directory): it lists "
    "every file it found, parsed or not, and the hosts, categories, event kinds and time span "
    "in the evidence. Then: 'search' finds events by host, category, kind, text (substring over "
    "all fields) and start/end; 'timeline' returns every event between start and end, all "
    "sources merged in time order; 'detail' shows every field of up to "
    f"{detail.MAX_IDS} events by id (the number after 'e:' in results). "
    f"Results are oldest first and capped (limit, default {query.DEFAULT_LIMIT}, max "
    f"{query.MAX_LIMIT}) and always say how many events matched in total: narrow the filters "
    "rather than guessing. Every event carries a citation in brackets, [file#EventRecordID=n] "
    "or [file:line]; cite it when you use the event. The tool returns records only, never "
    "conclusions. Times are UTC, ISO 8601 with a timezone, e.g. 2024-01-31T13:05:00Z."
)
ACTION_DESCRIPTION = "What to do: ingest, search, timeline or detail."
ROOT_DESCRIPTION = "ingest: directory or archive to index, inside the investigation directory. Default '.'."
HOST_DESCRIPTION = "search/timeline: host name, exact, case-insensitive (see the ingest overview)."
CATEGORY_DESCRIPTION = "search/timeline: event category."
KIND_DESCRIPTION = "search: exact event kind, e.g. winevt:Microsoft-Windows-Sysmon:1 or zeek:dns."
TEXT_DESCRIPTION = "search: case-insensitive substring matched against every field."
START_DESCRIPTION = "search/timeline: earliest time, inclusive, ISO 8601 with timezone. Required for timeline."
END_DESCRIPTION = "search/timeline: latest time, inclusive, ISO 8601 with timezone. Required for timeline."
LIMIT_DESCRIPTION = f"search/timeline: most events to return (default {query.DEFAULT_LIMIT}, max {query.MAX_LIMIT})."
IDS_DESCRIPTION = f"detail: up to {detail.MAX_IDS} event ids from earlier results."
KEY_ACTION = "action"
STRING_PARAMS = (
    ("root", ROOT_DESCRIPTION), ("host", HOST_DESCRIPTION), ("kind", KIND_DESCRIPTION),
    ("text", TEXT_DESCRIPTION), ("start", START_DESCRIPTION), ("end", END_DESCRIPTION),
)


# PUBLIC FUNCTIONS
def evidence_graph_schema() -> dict:
    """Return the evidence_graph tool schema as Hermes expects it."""
    LOGGER.debug("evidence_graph_schema()")
    properties = {name: {"type": "string", "description": text} for name, text in STRING_PARAMS}
    properties.update(
        action={"type": "string", "enum": list(ACTIONS), "description": ACTION_DESCRIPTION},
        category={"type": "string", "enum": list(semantics.CATEGORIES), "description": CATEGORY_DESCRIPTION},
        limit={"type": "integer", "minimum": 1, "description": LIMIT_DESCRIPTION},
        ids={"type": "array", "items": {"type": "integer"}, "description": IDS_DESCRIPTION},
    )
    return {"name": TOOL_NAME, "description": DESCRIPTION,
            "parameters": {"type": "object", "properties": properties, "required": [KEY_ACTION]}}
