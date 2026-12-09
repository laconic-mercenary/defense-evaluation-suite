# (C) %COMPANY%
"""User-facing text, keyed by ISO 639-1 code; English is the fallback.

The string table is the one module-level `dict` CODING_STANDARDS.md allows.
"""

import logging

# CONSTS
LOGGER = logging.getLogger(__name__)
DEFAULT_LANG = "en"
STRINGS = {
    "en": {
        "table_row": "{path:<60} {format:<11} {status:<10} {records:>8} {unparsed:>6}  {reason}",
        "col_path": "source",
        "col_format": "format",
        "col_status": "status",
        "col_records": "records",
        "col_unparsed": "bad",
        "col_reason": "reason",
        "totals": "{sources} sources: {parsed} parsed, {skipped} skipped, {not_parsed} not parsed; {records} records, {unparsed} unparseable",
        "skipped_group": "{count} skipped: {reason}",
        "result_header": "{action} {params}: showing {returned} of {total}, oldest first (limit {limit}, max {max})",
        "result_clamped": "requested limit was over the maximum and is clamped to {max}",
        "result_budget": "stopped early at the {budget}-character output budget; use a smaller limit or narrower filters to see the rest",
        "result_none": "no matching events",
        "result_more": "{remaining} more matching events not shown: narrow with start/end, host, category, kind or text, or raise limit (max {max})",
        "hit_head": "e:{id}  {ts}  {host}  {category}  {kind}",
        "hit_body": "        {summary}  [{citation}]",
        "view_sources": "Indexed sources",
        "view_no_sources": "Nothing indexed yet: the agent indexes the evidence with its first evidence_graph call.",
        "view_sources_summary": "{parsed} files parsed, {records:,} records · {skipped} skipped · {not_parsed} not parsed",
        "view_col_source": "source",
        "view_col_unparsed": "unparseable",
        "view_col_not_parsed": "not parsed",
        "view_col_bytes": "bytes",
        "view_timeline": "What the agent was shown",
        "view_no_events": "No events shown yet: dots appear here as the agent searches the evidence.",
        "view_timeline_summary": "{events:,} distinct events on {hosts} hosts, one row per host and category. Hover a dot for details.",
        "view_latest": "shown by the latest query with results",
        "view_tooltip": "{ts}\n{host}\n{kind}\n{summary}\n{citation}\nfirst shown by query #{first}",
        "view_queries": "Queries",
        "view_no_queries": "No queries yet.",
        "view_query_indexed": "indexed {total:,} sources",
        "view_query_shown": "showing {returned:,} of {total:,}",
        "auto_ingested": "Nothing was indexed yet, so the investigation directory was indexed first:",
        "overview_hosts": "hosts: {items}",
        "overview_categories": "categories: {items}",
        "overview_kinds": "kinds: {items}",
        "overview_span": "time span: {first} to {last}",
        "detail_header": "detail: showing {shown} of {requested} requested events, every stored field",
        "detail_citation": "        [{citation}]",
        "detail_field": "        {name}: {value}",
        "detail_missing": "no such event ids: {ids}",
        "view_title": "Forensics",
        "tab_no_case": "No investigation yet. The tab fills in when the agent first calls evidence_graph.",
        "tab_error": "The case database could not be read; see the dashboard log.",
        "usage": "usage: python -m forensics_engine.ingest <root> <case.db>",
        "failed": "ingest failed: {error}",
    },
}


# PUBLIC FUNCTIONS
def text(key: str, lang: str = DEFAULT_LANG) -> str:
    """The string for `key` in `lang`, falling back to English."""
    LOGGER.debug("text(%s, %s)", key, lang)
    return STRINGS.get(lang, {}).get(key) or STRINGS[DEFAULT_LANG][key]
