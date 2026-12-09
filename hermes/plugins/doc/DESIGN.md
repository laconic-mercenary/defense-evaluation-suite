# Design — `forensics` plugin (demonstration version)

Decisions are dated. Hermes facts cited here are verified in
[HERMES.md](HERMES.md); open items are in [PLAN.md](PLAN.md) §5.

---

## 1. Problem

The agent investigates by reading raw evidence. Measured on one Windows
case: a single `windows_event_security.xml` is 47.7 MB holding 35,765
events of about 30 lines each, while `read_file` returns at most 2,000
lines or 100,000 characters. One read sees ~0.2% of that file. The agent
falls back on grep, or on scripts it writes itself, differently each run —
a direct source of run-to-run inconsistency, and of "identify every…"
answers that are incomplete without saying so.

Note for `eval-harness/doc/skill-proposals.md`: its "cases range 0.5–12 MB,
context size is not the binding constraint" measures the compressed
`evidence.tar.gz`. Uncompressed, single files reach ~50 MB.

## 2. Requirements

| # | Requirement |
|---|---|
| R1 | **Case-agnostic.** Parsers follow published container formats. Actions are generic DFIR operations, not question shapes. No case content anywhere in the plugin. (2026-12-09) |
| R2 | **No tuned constants.** Every default is a named constant set without reference to any case, overridable per call where it shapes results, and echoed in the result. |
| R3 | **Exact provenance.** Every returned record carries a citation that resolves to one record in one evidence file. |
| R4 | **Nothing silently skipped.** Every file under the ingest root appears in the ingest report as parsed (with counts) or `not_parsed` (with size and reason). |
| R5 | **The tool never concludes.** Records only; no labels, no answer text. |
| R6 | **Bounded output.** Every result is capped and reports its total ("showing 50 of 3,412"). The tab shows exactly what the agent was shown. |
| R7 | **Deterministic.** Same evidence and request → same output (stable sort keys everywhere). |
| R8 | **Read-only on evidence.** Never written, moved or extracted. All state lives in the plugin's data directory. |
| R9 | **Ingest confined.** For the demo: the ingest root must be inside the working directory Hermes was started in; anything else is refused. |
| R10 | **Evidence is hostile text.** Every evidence value placed in HTML is escaped (`html.escape`, quotes included). A log line containing markup must render as text. |

**Blinding check.** For the demo, R1 is kept by construction and by
review: fixtures are synthetic (made-up hosts, `example.test` domains,
RFC 5737 addresses), and no file under `forensics/` names a case. The
automated test that scans the plugin for case strings is deferred
(PLAN.md §6).

## 3. Scope (2026-12-09)

**Demo:** two parsers (Windows event XML, Zeek JSON lines) reading inside
`tar.gz`; three actions — `ingest`, `search`, `timeline`; the dashboard
tab; a tool description that explains usage.

**Stretch, only if the demo is done early:** `flows` (§7).

**After the demo** — see PLAN.md §6.

## 4. Formats

A file is identified by **sniffing its first bytes**, never by its name.

### 4.1 Windows event XML (`winevt`)

- **Sniff:** `<?xml` followed by an `<Events>` root containing
  `<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">`.
- **Parse:** stream with `xml.etree.ElementTree.iterparse`, clearing each
  `<Event>` after use, so a 50 MB file never becomes a tree in memory.
- **Fields:** from `<System>`: `Provider/@Name`, `EventID`,
  `TimeCreated/@SystemTime`, `EventRecordID`, `Channel`, `Computer`. From
  `<EventData>`: every `<Data Name=…>` into a name→value map. Events
  carrying `<UserData>` instead are flattened from its child elements.
- **Timestamp:** `SystemTime` is UTC with up to 7 fractional digits;
  truncate to 6 before parsing. Unparseable → counted as unparsed.
- **Citation:** `<file>#EventRecordID=<n>`. **Host:** `Computer`.
- Unresolved message codes (`%%14592`) are kept verbatim.

### 4.2 Zeek JSON lines (`zeek`)

- **Sniff:** the first non-empty line is a JSON object with `ts` and
  either `uid` or `id.orig_h`.
- **Log type:** the file stem (`conn`, `dns`, `ssl`, `smtp`, …) — Zeek's
  own naming convention. Unknown stems are ingested as generic records.
- **Timestamp:** `ts`, epoch seconds, UTC.
- **Citation:** `<file>:<line>`, plus `uid` when present.
  **Host:** the name of the directory holding the file (the sensor).

### 4.3 Archives

`.tar.gz` files are read in place with `tarfile`; members are streamed to
the parsers. Citations name the member:
`evidence.tar.gz:<member>#EventRecordID=…`. (2026-12-09)

**Duplicates** (added D5, 2026-12-09). An agent may unpack an archive next
to itself before ingesting; the first exam run did, and every record was
indexed twice. After the walk, each parsed source's stored records are
digested (SHA-256); a source equal to an earlier one is marked `skipped`,
reason `duplicate_of:<first source>`, and its events are dropped. It stays
in the report (R4); totals count parsed sources only. The walk is sorted,
so an archive in a directory is met before its unpacked copies below it,
and the evidence citations are kept.

## 5. Data model

One SQLite database per investigation:
`<HERMES_HOME>/plugin-data/forensics/cases/<session_id>/case.db`.
Standard library `sqlite3` only.

```sql
sources (id INTEGER PRIMARY KEY, path TEXT, member TEXT, format TEXT,
         status TEXT, reason TEXT, size INTEGER,
         records INTEGER, unparsed INTEGER)

events  (id INTEGER PRIMARY KEY, source_id INTEGER, ts REAL, ts_iso TEXT,
         host TEXT, category TEXT, kind TEXT, ref TEXT,
         summary TEXT,           -- the few fields worth showing, "k=v k=v"
         fields TEXT)            -- every original field, JSON

queries (id INTEGER PRIMARY KEY, ts_iso TEXT, action TEXT,
         params TEXT, returned INTEGER, total INTEGER)

shown   (query_id INTEGER, event_id INTEGER)
```

- **`kind`**: `winevt:<Provider>:<EventID>` or `zeek:<logtype>`.
- **`category`**: one of `process`, `network`, `dns`, `auth`, `mail`,
  `file`, `other`, from a fixed table of published event semantics
  (Sysmon 1 and Security 4688 → process; Zeek `dns` → dns; …). Format
  knowledge, not case knowledge. Unmapped → `other`, never dropped.
- **`summary`**: built from a fixed per-kind list of field names (process:
  image, command line, user; DNS: query, answers; connection: endpoints,
  port, bytes). Kinds without a list get no summary; `fields` always
  holds everything.
- Raw record text and hashes are deferred with the findings ledger.

## 6. The tool: `evidence_graph`

One tool, registered in its own toolset, `forensics`, so a run can name it
on `--toolsets` next to `terminal` (the exam is launched with an explicit
toolset allow-list — PLAN.md §2). An `action` argument, few parameters.
The result is a JSON string
(Hermes requirement) holding a header line, compact text rows and a footer:

```
e:4182  2026-…T13:05:12Z  <host>  process  winevt:Microsoft-Windows-Sysmon:1
        image=… cmdline=…   [<file>#EventRecordID=…]
```

| Action | Parameters | Returns |
|---|---|---|
| `ingest` | `root` (default `.`) | per-source table: path, format, records, unparsed; every `not_parsed` file with size and reason. Idempotent. |
| `search` | any of `host`, `category`, `kind`, `text` (substring over summary and fields), `start`, `end`; `limit` | matching rows, oldest first |
| `timeline` | `start`, `end` (required); optional `host`, `category`; `limit` | all sources merged in time order within the window |
| `detail` | `ids` (1–10 event ids from earlier results) | every stored field of those events, with citations; unknown ids named (added D5) |

`ingest` also returns an **overview**: hosts, categories and kinds with
event counts, and the time span — the values the other actions filter on
(added D5). The root is checked against R9 on every call, including the
idempotent ones.

- **Auto-ingest:** `search`, `timeline` and `detail` on an empty index
  ingest `.` first and say so.
- **Caps:** default `limit` 50, ceiling 500, both named constants. Over the
  ceiling is clamped and reported. Independently, events stop being added
  at an **output budget** of 40,000 characters (JSON-escaped), and the
  result says so: Hermes moves a larger result out of the model's context
  into a file (HERMES.md §3), and the tab must not claim the agent saw
  events it did not (R6). Only events that fit are logged as shown.
- **Filters:** `host` (exact, case-insensitive), `category` (one of §5's),
  `kind` (exact), `text` (case-insensitive substring over summary and all
  fields, wildcards literal), `start`/`end` (ISO 8601 with a timezone,
  inclusive). Order: time, then event id.
- **Errors** return `{"error": "…"}` with a reason the model can act on.
- **Bookkeeping:** every call writes a `queries` row; `search` and
  `timeline` write a `shown` row per returned event. This is what the tab
  draws from.
- **Usage guidance lives in the tool description** — when to ingest, that
  results are capped, how to cite — plus one sentence in the demo's launch
  prompt naming the tool (PLAN.md §2). No skill and no system-prompt
  section in the demo (HERMES.md §4 explains why the prompt section is
  avoided).

## 7. Stretch: `flows`

Groups network records (Zeek `conn`) by `(src_ip, dst_ip, dst_port,
proto)`. Per group with at least `min_count` records (default 3): count,
first, last; inter-arrival interval median and MAD; bytes out and in,
median and MAD; `regularity` = interval MAD ÷ interval median; and per
record its **deviation** = the largest |value − median| ÷ MAD (MAD floored
at a named constant), listed highest first. No thresholds, no labels (R5).
Median and MAD resist the very outliers an analyst looks for.

## 8. The dashboard tab

**What it shows.**

1. **Sources.** Table of indexed files: name, format, record count, then
   `not parsed` files with size and reason. All the tab shows until the
   first query.
2. **Timeline.** From `shown` only. One row per host and category pair
   that has appeared, grouped by host, each row labelled in text — so
   category is never carried by colour alone; time left to right over the
   span of shown records; one dot per record, coloured by `category`; a
   record shown twice is drawn once. Dots the latest query **with
   results** returned are ringed (an empty last query would otherwise
   ring nothing). Each dot holds an SVG `<title>` — the browser's native
   tooltip — with time, host, kind, summary, citation and the query that
   first showed it.
3. **Queries.** Newest first: number, action, parameters, `showing N of
   TOTAL`.

Sources lead until the agent has been shown events; then the timeline and
queries lead and sources move to the bottom (2026-12-09).

**Colour.** The categorical palette is the dark-mode steps of the dataviz
skill's reference palette, in its fixed slot order (`other` is neutral
grey), validated with its script on `#191919`: worst adjacent CVD ΔE
10.1, all ≥ 3:1 contrast. Hermes dashboard themes rewrite CSS variables
and give no light/dark signal (one preset is light), so the tab draws on
its own dark surface rather than following the page.

**How it works.**

- `forensics_engine/view.py` renders the three parts as one HTML fragment
  with inline SVG — a pure function from database rows to a string, so it
  is unit-tested without a browser. Every evidence value is escaped (R10).
- `dashboard/plugin_api.py` exposes `GET /api/plugins/forensics/view`. It
  picks the case whose `case.db` changed most recently and returns
  `{"case": id, "version": n, "html": fragment}`, where `version` is the
  highest `queries.id` (0 before any query).
- `dashboard/dist/index.js` (plain script, SDK React) polls that route
  every 2 seconds with `SDK.fetchJSON`, sending the `case` and `version`
  it already shows; the route returns `html: null` unless either changed,
  so nothing is re-rendered and an open tooltip is not reset by a poll.
  The database is opened read-only; "most recently changed" looks at
  `case.db` and its `-wal` file, since WAL writes may not touch `case.db`.
- `plugin_api.py` is imported by the dashboard as a standalone module, not
  as part of the plugin package (HERMES.md §7), so it reaches the engine
  by adding the plugin directory to `sys.path` and importing
  `forensics_engine` — hence the package's unique name.

Most-recent-case selection is a demo simplification: one investigation at
a time. A case picker comes later.

## 9. Doctrine: `CODING_STANDARDS.md`

Binding in full for all Python under `hermes/` (2026-12-09). Where Hermes
dictates the entry point, the standard's own rules for entry points are
applied there:

| Standard | Applied as |
|---|---|
| "Program entry is `main()`" | Hermes calls `register(ctx)` (plugin) and imports `router` (dashboard). These are the entry points; `forensics_engine` modules useful from a shell also get a `main()`. |
| "The only broad `try` is in `main()`" | Hermes requires tool handlers to **never raise** (HERMES.md §3). Each handler in `handlers.py`, and each route in `plugin_api.py`, is an entry point: the one place a broad `try` is allowed. It logs, then returns `{"error": …}`. |
| "A function that can fail returns `T \| Exception`" | Everywhere in `forensics_engine`. Handlers convert a returned `Exception` to `{"error": …}`. |
| "Configuration from environment variables" | The demo has no configuration. Caps are constants; the data directory comes from Hermes's `plugin_data_dir`, injected into the engine as a `Path` argument so the engine never imports Hermes. |
| "User-facing text from the string table" | `forensics_engine/strings.py`, keyed by ISO 639-1 code (`en`; `ja` falls back to English), for tool messages and tab labels. |
| "Never log file contents or untrusted text" | Logs carry paths, sizes, counts. Tool results and the tab carry evidence by design; logs do not. |
| Tests | `unittest`; every parser and query function has tests; fixtures are synthetic. |

`dist/index.js` is outside the Python standard. It follows its spirit:
file header, named constants for the poll interval and route, no globals
beyond the IIFE, and no rendering of evidence itself — it only inserts the
server's already-escaped fragment.
