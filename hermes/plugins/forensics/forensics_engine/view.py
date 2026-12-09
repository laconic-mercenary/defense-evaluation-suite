# (C) %COMPANY%
"""The dashboard tab's content: one HTML fragment from a case database (doc/DESIGN.md §8).

Three parts: the sources ingest saw, a timeline of every event the agent
was shown, and the list of its queries. `load` reads the database; `render`
is a pure function from that data to a string, so it is tested without a
browser. Every evidence value and every query parameter is escaped (R10).

The timeline is inline SVG with native `<title>` tooltips. It draws on its
own dark chart surface (palette validated for it), because the dashboard's
themes give the plugin no light/dark signal.
"""

import html
import logging
import sqlite3

from . import semantics, store, strings, times
from .store import STATUS_PARSED, STATUS_SKIPPED, Source
from dataclasses import dataclass
from types import MappingProxyType

# CONSTS
LOGGER = logging.getLogger(__name__)
SQL_SHOWN = """SELECT e.id, e.ts, e.ts_iso, e.host, e.category, e.kind, e.summary,
    s.path, s.member, e.ref, MIN(sh.query_id), MAX(sh.query_id)
    FROM shown sh JOIN events e ON e.id = sh.event_id JOIN sources s ON s.id = e.source_id
    GROUP BY e.id ORDER BY e.ts, e.id"""
SQL_QUERIES = "SELECT id, action, params, returned, total FROM queries ORDER BY id"
SQL_VERSION = "SELECT COALESCE(MAX(id), 0) FROM queries"
# Dark-mode steps of the dataviz reference palette, in its fixed slot order;
# validated on #191919 (worst adjacent CVD ΔE 10.1, all ≥ 3:1). `other` is neutral.
CATEGORY_COLORS = MappingProxyType({
    semantics.PROCESS: "#338ced", semantics.NETWORK: "#e76624", semantics.DNS: "#00a888",
    semantics.AUTH: "#d28e05", semantics.MAIL: "#e24d8b", semantics.FILE: "#0aac23",
    semantics.OTHER: "#9c9c9c",
})
STYLE = """<style>
.fx-root{--fx-surface:#191919;--fx-text:#efefef;--fx-muted:#9c9c9c;--fx-grid:#303030;
 font:13px/1.45 var(--theme-font-sans,system-ui,sans-serif);color:var(--fx-text)}
.fx-root section{background:var(--fx-surface);border-radius:8px;padding:12px 16px;margin:0 0 12px}
.fx-root h3{margin:0 0 6px;font-size:14px;font-weight:600}
.fx-root .fx-muted{color:var(--fx-muted)}
.fx-root table{border-collapse:collapse;width:100%;font-family:var(--theme-font-mono,monospace);font-size:12px}
.fx-root td,.fx-root th{padding:2px 12px 2px 0;text-align:left;border-bottom:1px solid var(--fx-grid)}
.fx-root th{color:var(--fx-muted);font-weight:500}
.fx-root td.fx-num,.fx-root th.fx-num{text-align:right}
.fx-root .fx-legend{display:flex;flex-wrap:wrap;gap:4px 16px;margin:4px 0 8px}
.fx-root .fx-swatch{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}
.fx-root .fx-ring{background:transparent;box-shadow:inset 0 0 0 2px var(--fx-text)}
.fx-root svg{width:100%;height:auto;display:block}
.fx-root svg text{fill:var(--fx-muted);font:11px var(--theme-font-mono,monospace)}
.fx-root svg .fx-gridline{stroke:var(--fx-grid);stroke-width:1}
.fx-root svg circle{stroke:var(--fx-surface);stroke-width:2}
.fx-root svg circle.fx-new{stroke:var(--fx-text)}
.fx-root ul{margin:0;padding-left:0;list-style:none;font-family:var(--theme-font-mono,monospace);font-size:12px}
</style>"""
WIDTH = 960
HOST_X = 0
CATEGORY_X = 250
PLOT_LEFT = 330
PLOT_RIGHT = 944
TOP = 8
ROW_HEIGHT = 18
GROUP_GAP = 8
AXIS_HEIGHT = 34
DOT_RADIUS = 4
TICKS = 4  # labels ~130 px wide need ~200 px apart
HOST_LABEL_CHARS = 34
LABEL_BASELINE = 4
TICK_LABEL_GAP = 16
T_ROOT = '<div class="fx-root">{body}</div>'
T_SECTION = "<section><h3>{title}</h3>{body}</section>"
T_MUTED = '<p class="fx-muted">{text}</p>'
T_TABLE = "<table>{head}{rows}</table>"
T_PARSED_HEAD = ('<tr><th>{source}</th><th>{format}</th><th class="fx-num">{records}</th>'
                 '<th class="fx-num">{unparsed}</th></tr>')
T_PARSED_ROW = ('<tr><td>{name}</td><td>{format}</td><td class="fx-num">{records:,}</td>'
                '<td class="fx-num">{unparsed:,}</td></tr>')
T_UNPARSED_HEAD = '<tr><th>{source}</th><th class="fx-num">{size}</th><th>{reason}</th></tr>'
T_UNPARSED_ROW = '<tr><td>{name}</td><td class="fx-num">{size:,}</td><td>{reason}</td></tr>'
T_LEGEND = '<div class="fx-legend">{items}</div>'
T_LEGEND_ITEM = '<span><span class="fx-swatch" style="background:{color}"></span>{name}</span>'
T_LEGEND_RING = '<span><span class="fx-swatch fx-ring"></span>{name}</span>'
T_SVG = '<svg viewBox="0 0 {width} {height}" role="img" aria-label="{label}">{body}</svg>'
T_ROW_LABELS = ('<text x="{host_x}" y="{y}"><title>{host_title}</title>{host}</text>'
                '<text x="{category_x}" y="{y}">{category}</text>')
T_DOT = ('<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" class="{css_class}">'
         "<title>{title}</title></circle>")
T_TICK = ('<line class="fx-gridline" x1="{x}" x2="{x}" y1="{top}" y2="{bottom}"/>'
          '<text x="{x}" y="{label_y}" text-anchor="{anchor}">{label}</text>')
T_QUERY_LIST = "<ul>{items}</ul>"
T_QUERY_ITEM = "<li>#{number} {action} {params} — {shown}</li>"
CLASS_NEW = "fx-new"
ANCHOR_START = "start"
ANCHOR_MIDDLE = "middle"
ANCHOR_END = "end"
ACTION_INGEST = "ingest"  # actions.ACTION_INGEST; not imported, to keep view free of the action layer
ELLIPSIS = "…"
MINUTES_CHARS = 16  # YYYY-MM-DDTHH:MM
ISO_T = "T"
ISO_Z = "Z"
SPACE = " "
EMPTY = ""
NEWLINE = "\n"


# TYPES
@dataclass(frozen=True)
class ShownEvent:
    """An event the agent was shown, with the first and last query that showed it."""

    event_id: int
    ts: float
    ts_iso: str
    host: str
    category: str
    kind: str
    summary: str
    citation: str
    first_query: int
    last_query: int


@dataclass(frozen=True)
class QueryRow:
    """One logged tool call."""

    query_id: int
    action: str
    params: str
    returned: int
    total: int


@dataclass(frozen=True)
class ViewData:
    """Everything the tab draws."""

    sources: tuple[Source, ...]
    events: tuple[ShownEvent, ...]
    queries: tuple[QueryRow, ...]


@dataclass(frozen=True)
class Row:
    """One timeline row: a host and category pair, and its vertical centre."""

    host: str
    category: str
    y: int
    first_of_host: bool


# PUBLIC FUNCTIONS
def load(conn: sqlite3.Connection) -> ViewData | Exception:
    """Read sources, shown events and queries from a case database."""
    LOGGER.debug("load()")
    sources = store.list_sources(conn)
    if isinstance(sources, Exception):
        return sources
    try:
        shown = conn.execute(SQL_SHOWN).fetchall()
        queries = conn.execute(SQL_QUERIES).fetchall()
    except sqlite3.Error as err:
        LOGGER.error("cannot read the view data", exc_info=err)
        return err
    events = tuple(shown_event(row) for row in shown)
    return ViewData(sources, events, tuple(QueryRow(*row) for row in queries))


def version(conn: sqlite3.Connection) -> int | Exception:
    """The latest query id (0 before any); the tab redraws only when it changes."""
    LOGGER.debug("version()")
    try:
        (latest,) = conn.execute(SQL_VERSION).fetchone()
    except sqlite3.Error as err:
        LOGGER.error("cannot read the view version", exc_info=err)
        return err
    return latest


def shown_event(row: tuple) -> ShownEvent:
    """A ShownEvent from a SQL_SHOWN row."""
    LOGGER.debug("shown_event(%d)", row[0])
    event_id, ts, ts_iso, host, category, kind, summary, path, member, ref, first, last = row
    citation = store.display_path(path, member) + ref
    return ShownEvent(event_id, ts, ts_iso, host, category, kind, summary, citation, first, last)


def render(data: ViewData) -> str:
    """The whole fragment. Sources lead until the agent has been shown events; then the timeline does."""
    LOGGER.debug("render(%d sources, %d events)", len(data.sources), len(data.events))
    latest = max((e.last_query for e in data.events), default=0)  # newest query that showed events
    sources, queries = sources_html(data.sources), queries_html(data.queries)
    timeline = timeline_html(data.events, latest)
    parts = (STYLE, timeline, queries, sources) if data.events else (STYLE, sources, timeline, queries)
    return T_ROOT.format(body=NEWLINE.join(parts))


def render_message(text: str) -> str:
    """A fragment holding only a message, styled like the tab (no case to show yet)."""
    LOGGER.debug("render_message()")
    return T_ROOT.format(body=STYLE + _section(strings.text("view_title"), _muted(_esc(text))))


def sources_html(sources: tuple[Source, ...]) -> str:
    """The sources section: a count line, parsed files, then everything else."""
    LOGGER.debug("sources_html(%d)", len(sources))
    if not sources:
        return _section(strings.text("view_sources"), _muted(_esc(strings.text("view_no_sources"))))
    parsed = tuple(s for s in sources if s.status == STATUS_PARSED)
    unparsed = tuple(s for s in sources if s.status not in (STATUS_PARSED, STATUS_SKIPPED))
    body = (_muted(_esc(sources_summary(sources))) + parsed_table(parsed)
            + unparsed_table(unparsed) + skipped_note(sources))
    return _section(strings.text("view_sources"), body)


def sources_summary(sources: tuple[Source, ...]) -> str:
    """One line of counts: parsed files and records, skipped, not parsed."""
    LOGGER.debug("sources_summary(%d)", len(sources))
    parsed = tuple(s for s in sources if s.status == STATUS_PARSED)
    skipped = sum(1 for s in sources if s.status == STATUS_SKIPPED)
    return strings.text("view_sources_summary").format(
        parsed=len(parsed), records=sum(s.records for s in parsed),
        skipped=skipped, not_parsed=len(sources) - len(parsed) - skipped)


def parsed_table(parsed: tuple[Source, ...]) -> str:
    """Table of parsed sources: name, format, record count."""
    LOGGER.debug("parsed_table(%d)", len(parsed))
    if not parsed:
        return EMPTY
    head = T_PARSED_HEAD.format(
        source=_esc(strings.text("view_col_source")), format=_esc(strings.text("col_format")),
        records=_esc(strings.text("col_records")), unparsed=_esc(strings.text("view_col_unparsed")))
    rows = EMPTY.join(T_PARSED_ROW.format(
        name=_esc(store.display_path(s.path, s.member)), format=_esc(s.format),
        records=s.records, unparsed=s.unparsed) for s in parsed)
    return T_TABLE.format(head=head, rows=rows)


def unparsed_table(unparsed: tuple[Source, ...]) -> str:
    """Table of files ingest could not parse: name, size, reason (R4)."""
    LOGGER.debug("unparsed_table(%d)", len(unparsed))
    if not unparsed:
        return EMPTY
    head = T_UNPARSED_HEAD.format(
        source=_esc(strings.text("view_col_not_parsed")), size=_esc(strings.text("view_col_bytes")),
        reason=_esc(strings.text("col_reason")))
    rows = EMPTY.join(T_UNPARSED_ROW.format(
        name=_esc(store.display_path(s.path, s.member)), size=s.size, reason=_esc(s.reason))
        for s in unparsed)
    return T_TABLE.format(head=head, rows=rows)


def skipped_note(sources: tuple[Source, ...]) -> str:
    """Skipped files, one line per reason: counted, not listed."""
    LOGGER.debug("skipped_note(%d)", len(sources))
    reasons = sorted({s.reason for s in sources if s.status == STATUS_SKIPPED})
    lines = (strings.text("skipped_group").format(
        count=sum(1 for s in sources if s.status == STATUS_SKIPPED and s.reason == reason),
        reason=reason) for reason in reasons)
    return EMPTY.join(_muted(_esc(line)) for line in lines)


def timeline_html(events: tuple[ShownEvent, ...], latest: int) -> str:
    """The timeline section: a count line, a legend and the SVG; a hint when empty."""
    LOGGER.debug("timeline_html(%d, latest=%d)", len(events), latest)
    title = strings.text("view_timeline")
    if not events:
        return _section(title, _muted(_esc(strings.text("view_no_events"))))
    hosts = len({e.host for e in events})
    count = _muted(_esc(strings.text("view_timeline_summary").format(events=len(events), hosts=hosts)))
    return _section(title, count + legend_html(events) + timeline_svg(events, latest))


def legend_html(events: tuple[ShownEvent, ...]) -> str:
    """Swatches for the categories present, in fixed order, plus the latest-query ring."""
    LOGGER.debug("legend_html(%d)", len(events))
    present = {e.category for e in events}
    items = tuple(T_LEGEND_ITEM.format(color=CATEGORY_COLORS[c], name=_esc(c))
                  for c in semantics.CATEGORIES if c in present)
    ring = T_LEGEND_RING.format(name=_esc(strings.text("view_latest")))
    return T_LEGEND.format(items=EMPTY.join(items) + ring)


def timeline_svg(events: tuple[ShownEvent, ...], latest: int) -> str:
    """Rows per host and category, a time axis, one dot per event."""
    LOGGER.debug("timeline_svg(%d)", len(events))
    rows = layout(events)
    y_of = {(r.host, r.category): r.y for r in rows}
    first, last = events[0].ts, events[-1].ts
    plot_bottom = rows[-1].y + ROW_HEIGHT // 2
    parts = (axis_svg(first, last, plot_bottom), *(_row_labels(r) for r in rows),
             *(_dot_svg(e, _x_of(e.ts, first, last), y_of[(e.host, e.category)], latest)
               for e in events))
    return T_SVG.format(
        width=WIDTH, height=plot_bottom + AXIS_HEIGHT, body=EMPTY.join(parts),
        label=_esc(strings.text("view_timeline")))


def layout(events: tuple[ShownEvent, ...]) -> tuple[Row, ...]:
    """Rows for every host and category pair present: hosts sorted, categories in fixed order."""
    LOGGER.debug("layout(%d)", len(events))
    order = {category: index for index, category in enumerate(semantics.CATEGORIES)}
    pairs = sorted({(e.host, e.category) for e in events},
                   key=lambda pair: (pair[0], order.get(pair[1], len(order))))
    rows, y, previous = [], TOP, None
    for host, category in pairs:
        y += GROUP_GAP if previous not in (None, host) else 0
        rows.append(Row(host, category, y + ROW_HEIGHT // 2, host != previous))
        y, previous = y + ROW_HEIGHT, host
    return tuple(rows)


def axis_svg(first: float, last: float, plot_bottom: int) -> str:
    """Vertical gridlines with time labels at evenly spaced ticks."""
    LOGGER.debug("axis_svg(%r, %r)", first, last)
    count = TICKS if last > first else 1
    ticks = tuple(first + (last - first) * i / max(count - 1, 1) for i in range(count))
    return EMPTY.join(T_TICK.format(
        x=round(_x_of(t, first, last), 1), top=TOP, bottom=plot_bottom,
        label_y=plot_bottom + TICK_LABEL_GAP, label=_esc(_tick_label(t)),
        anchor=_tick_anchor(i, count)) for i, t in enumerate(ticks))


def queries_html(queries: tuple[QueryRow, ...]) -> str:
    """The queries section, newest first."""
    LOGGER.debug("queries_html(%d)", len(queries))
    title = strings.text("view_queries")
    if not queries:
        return _section(title, _muted(_esc(strings.text("view_no_queries"))))
    items = EMPTY.join(T_QUERY_ITEM.format(
        number=q.query_id, action=_esc(q.action), params=_esc(q.params),
        shown=_esc(query_outcome(q))) for q in reversed(queries))
    return _section(title, T_QUERY_LIST.format(items=items))


def query_outcome(row: QueryRow) -> str:
    """What a logged call produced: sources indexed for ingest, `showing N of TOTAL` otherwise."""
    LOGGER.debug("query_outcome(%d)", row.query_id)
    if row.action == ACTION_INGEST:
        return strings.text("view_query_indexed").format(total=row.total)
    return strings.text("view_query_shown").format(returned=row.returned, total=row.total)


# PRIVATE FUNCTIONS
def _esc(value: object) -> str:
    """HTML-escape any value, quotes included (R10)."""
    return html.escape(str(value), quote=True)


def _x_of(ts: float, first: float, last: float) -> float:
    """Horizontal position of a time; a zero-length span puts everything mid-plot."""
    if last <= first:
        return (PLOT_LEFT + PLOT_RIGHT) / 2
    return PLOT_LEFT + (ts - first) / (last - first) * (PLOT_RIGHT - PLOT_LEFT)


def _row_labels(row: Row) -> str:
    """Host name (on a host's first row only) and category name, left of the plot."""
    host = _clip_host(row.host) if row.first_of_host else EMPTY
    return T_ROW_LABELS.format(
        host_x=HOST_X, category_x=CATEGORY_X, y=row.y + LABEL_BASELINE,
        host=_esc(host), host_title=_esc(row.host), category=_esc(row.category))


def _clip_host(host: str) -> str:
    """Shorten a long host name for its label; the full name is in the label's tooltip."""
    if len(host) <= HOST_LABEL_CHARS:
        return host
    return host[:HOST_LABEL_CHARS - len(ELLIPSIS)] + ELLIPSIS


def _dot_svg(event: ShownEvent, x: float, y: int, latest: int) -> str:
    """One event's dot, with a tooltip; ringed when the latest query showed it."""
    tooltip = strings.text("view_tooltip").format(
        ts=event.ts_iso, host=event.host, kind=event.kind, summary=event.summary,
        citation=event.citation, first=event.first_query)
    css_class = CLASS_NEW if event.last_query == latest else EMPTY
    return T_DOT.format(
        x=round(x, 1), y=y, r=DOT_RADIUS, css_class=css_class, title=_esc(tooltip),
        color=CATEGORY_COLORS.get(event.category, CATEGORY_COLORS[semantics.OTHER]))


def _tick_anchor(index: int, count: int) -> str:
    """Text anchor so the first and last tick labels stay inside the plot."""
    if count == 1:
        return ANCHOR_MIDDLE
    if index == 0:
        return ANCHOR_START
    return ANCHOR_END if index == count - 1 else ANCHOR_MIDDLE


def _tick_label(ts: float) -> str:
    """`YYYY-MM-DD HH:MMZ` for an axis tick; exact times are in the dot tooltips."""
    iso = times.iso_from_epoch(ts)
    if isinstance(iso, Exception):
        return EMPTY
    return iso[:MINUTES_CHARS].replace(ISO_T, SPACE) + ISO_Z


def _section(title: str, body: str) -> str:
    """A titled section; `body` is already-escaped HTML."""
    return T_SECTION.format(title=_esc(title), body=body)


def _muted(text: str) -> str:
    """A secondary-text paragraph; `text` is already escaped or fixed."""
    return T_MUTED.format(text=text)
