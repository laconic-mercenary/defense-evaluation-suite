# Plan — `forensics` plugin (demonstration version)

Design is in [DESIGN.md](DESIGN.md), Hermes facts in [HERMES.md](HERMES.md).
The demo's purpose: show the **concept** — the agent under test sitting a
case's exam, querying an evidence index, while the Hermes dashboard draws
its investigation as it grows. Not its effectiveness: no score is shown or
claimed (2026-12-09).

---

## 1. Phases

| # | Deliverable | Needs Hermes? | Done when |
|---|---|---|---|
| **D0** | Demo home: `HERMES_HOME=~/.hermes-forensics` seeded with the model config only; plugin skeleton (manifest, `register(ctx)`, a tool in toolset `forensics` that returns a fixed JSON including `os.getcwd()`) linked and enabled | yes | `plugins doctor --ci` passes; a one-shot run with `--toolsets terminal,forensics` calls the tool and reports the run directory as its working directory (closes O1, O2) |
| **D1** | `forensics_engine`: sniffing; Windows event XML and Zeek parsers; `tar.gz` streaming | no | unit tests pass on synthetic fixtures; unparseable records counted, never dropped |
| **D2** | `store.py`, `ingest.py`: `case.db`, ingest report | no | ingesting the development case lists every file, parsed or `not_parsed`, with 0 unparsed for the two formats |
| **D3** | `query.py`: `search`, `timeline`, caps, totals, deterministic order, `queries`/`shown` bookkeeping | no | unit tests on a small fixture database |
| **D4** | `view.py`: sources table, timeline SVG with `<title>` hover, query list; escaping | no | unit tests, including a markup-bearing field that comes out escaped; the fragment, saved to a file, opens in a browser |
| **D5** | Hermes layer: `schemas.py`, `handlers.py`, `register(ctx)` wiring the real tool | yes | one full **exam run** (§2) on the development case ingests and queries; `case.db` fills. If the agent greps instead, rerun with `--toolsets file,forensics` (O5) |
| **D6** | Dashboard tab: `manifest.json`, `plugin_api.py`, `dist/index.js` | yes | during an exam run the Forensics tab shows sources after ingest and gains dots as the agent works, **updating on its own** — no reload |
| — | **Demo complete.** Stop and review. | | |
| D7 | Stretch: `flows` (DESIGN.md §7) | no / yes | unit tests on hand-computed examples; the agent uses it on the development case |

### D0 status (2026-12-09)

| Check | Result |
|---|---|
| Demo home `~/.hermes-forensics` | created: `model:` and `custom_providers:` copied from the personal config, `MODAL_API_KEY` and `TERMINAL_ENV` copied into `.env` (mode 600), memory off, tool search off |
| Skeleton plugin, symlinked | `plugins enable forensics` ✓; `plugins doctor --ci`: "runtime discovery, manifest parsing, import, and registration passed", 1 tool ✓ — **O2 closed** |
| `--toolsets terminal,forensics` | offers `evidence_graph` ✓ — **only with tool search off** (HERMES.md §3) — **O1b closed** |
| Handler through Hermes's registry | `{"status": "ok", "cwd": <caller's directory>, …}` ✓ |
| One-shot run with the model | ✓ after a new key and enabling the Modal environment: the model called `evidence_graph` once and echoed its JSON (5 s, 2 tool calls) — **O6 closed** |
| Working directory during a real session (O1) | ✓ the handler's `os.getcwd()` is the directory `hermes chat` was started in; `session_id` is injected — **O1 closed** for the start of a run. Expected but not verified: a `cd` inside the `terminal` tool runs in its shell, not in the Hermes process, so it does not move this. The engine resolves the ingest root once at `ingest` and stores it, so a later change would not matter anyway |

**D0 done.**

### D1 status (2026-12-09)

`forensics_engine/`: `records.py`, `times.py`, `formats.py`, `winevt.py`,
`zeek.py`, `archive.py`. 37 unit tests on synthetic fixtures pass on the
system Python 3.14 and on Hermes's 3.11.

Smoke run on the development case's `evidence.tar.gz`, read in place:
all 14 evidence files parsed, **0 unparsed records**, 2.4 s in total
(15.5 MB file: 0.8 s). Per-file counts match the independent `grep`
counts taken during design exactly (Sysmon 6,557; Zeek conn 5,977, dns
993, ssl 759, smtp 16).

Carried into D2:

- The archive also holds 20 macOS AppleDouble files (`._*`, 163 bytes,
  added by macOS `tar`). They are correctly `not_parsed`, but should be
  recognised by content (AppleDouble magic `00 05 16 07`) and reported as
  one grouped line, not twenty — still reported (R4), not noise.
- Member names start with `./`; strip it from displayed paths.

**D1 done.**

### D2 status (2026-12-09)

`forensics_engine/`: `semantics.py` (category per event kind, one-line
summary), `store.py` (`case.db` schema: `sources`, `events`, `queries`,
`shown`; WAL), `strings.py`, `ingest.py`. AppleDouble and gzip are now
recognised by magic number. 61 unit tests pass.

Ingest of a copy of the development case, with `.` as the root:

| Check | Result |
|---|---|
| Sources | 42: 14 parsed, 21 skipped, 7 not parsed |
| Parsed | all 14 evidence files, 34,651 records, **0 unparseable**; per-file counts match the D1 `grep` counts |
| Skipped | 21 AppleDouble `._*` members, `macos_metadata`; one row each in `sources`, **one grouped line** in the report |
| Not parsed | the 7 case Markdown files (`AGENTS.md`, `EXAM.md`, …), `unknown_format` — listed, as R4 requires |
| Member paths | shown as `data/evidence.tar.gz:<host>/windows_event_sysmon.xml`, `./` stripped |
| Cost | 4 s, 48 MB peak memory, 38 MB `case.db` |
| Idempotent | a second ingest returns the stored report and adds no events (unit test) |

**D2 done.**

### D3 status (2026-12-09)

`forensics_engine/query.py`: `parse_query` (validation with errors the
model can act on), `run` (count, fetch, log), `result_lines` (text
output); `store.add_query` and `store.display_path`. 86 unit tests pass,
on a five-event fixture database: filters, inclusive window, literal
wildcards, Windows paths matched inside JSON fields, tie order, clamping,
citations, bookkeeping, determinism.

Smoke on the development case's `case.db` (34,651 events): every query
1–42 ms (text search is the slow one: a scan). Changes it prompted:

- **Output budget.** A 500-row result was 168 KB — over Hermes's
  spill-to-file threshold (O3). Events now stop at 40,000 characters; a
  `limit` 500 timeline returned 115 events and said why. `shown` matched
  what was returned across five calls (171 rows).
- **Empty summaries.** Sysmon 10 and 8 (1,419 events) had none; added
  their published fields (`SourceImage`, `TargetImage`, `GrantedAccess`,
  `StartModule`, `StartFunction`). Every event now has a summary.

Carried into D5:

- The agent has no way to see an event's **full fields** — only the
  summary and the citation, and the evidence is inside a `tar.gz`. A
  `detail` option (all fields for a few events by id) is likely needed.
- The agent learns host names only from source paths; an ingest
  result that lists hosts and categories with counts would help it start.

**D3 done.**

### D4 status (2026-12-09)

`forensics_engine/view.py`: `load` (sources, shown events with first and
last query, queries), `version` (latest query id), `render` (pure). 96
unit tests pass, including markup in evidence values, host names and
query text rendered escaped, and the SVG parsing as XML.

Rendered from the development case's `case.db` after nine queries: 220
dots on 6 hosts, 98 KB of HTML, 22 ms. Saved as a page and screenshotted
with headless Firefox; three fixes came from looking at it — overlapping
axis labels (now 4 ticks, minute precision; exact times are in the
tooltips), an unfiltered query shown as `-` (now `(no filters)`), and the
long sources table pushing the timeline off screen (it now moves below
once events have been shown).

Not checked by eye: hovering a dot (native `<title>`, covered by the
markup tests) — check in the dashboard at D6.

**D4 done.**

### D5 status (2026-12-09)

Hermes layer: `schemas.py` (four actions, guidance in the description),
`handlers.py` (finds `<plugin-data>/cases/<session>/case.db`, runs the
action against the working directory), and two Hermes-free engine
modules, `actions.py` (dispatch, auto-ingest, ingest overview) and
`detail.py`. 112 unit tests pass, including the handler without Hermes
(`data_dir` replaced). `plugins doctor forensics --ci` passes; a direct
`registry.dispatch` from Hermes's Python behaves as the unit tests do.

The demo model reports a 1,000,000-token context, so Hermes's spill
threshold is its 100,000-character maximum, above the plugin's 40,000
budget (O3 follow-up closed).

Exam runs on the development case (§2 command, unattended):

| | Run 1 | Run 2 (after the fix below) |
|---|---|---|
| Duration, tool calls | 4 m 16 s, 37 | 4 m 3 s, 51 |
| `evidence_graph` queries logged | 16 (1 ingest, 13 search, 2 detail) | 23 (1 ingest, 20 search, 1 detail) |
| Distinct events shown (tab dots) | 351 | 206 |
| Indexed records | **69,302 — every record twice** | 34,651 |
| `QUESTION_ANSWERS.md` | written | written |

Both runs unpacked `evidence.tar.gz` into `data/` with `terminal` before
ingesting. Run 1 therefore indexed the archive and the unpacked copy;
fixed by duplicate detection (DESIGN.md §4.3). The agent used the tool
for most of its investigation (O5 closed) and also used `terminal`, e.g.
to count connections. It used `detail` unprompted.

Also fixed: R9 was checked only on the first `ingest`; a later `ingest`
outside the working directory returned the stored report instead of an
error.

The `--toolsets terminal,forensics` allow-list leaves `session_search`
out, so no other session's history is offered (O4 moot for the demo).

**D5 done.**

### D6 status (2026-12-09)

`forensics/dashboard/`: `manifest.json` (tab "Forensics", after Skills),
`plugin_api.py` (`GET /view`, newest case by `case.db`/`-wal` time,
read-only, HTML only when case or version changed), `dist/index.js`
(polls every 2 s, inserts the server-escaped fragment). 118 unit tests
pass; the four `plugin_api` tests load the file standalone, as the
dashboard does.

Checked in the real dashboard (`hermes dashboard --skip-build --no-open`,
demo home), with headless Firefox driven over Marionette — loaded the tab
once, then sampled the page every 3 s with no reload, while a third exam
run (3 m 18 s, answers written) worked:

| t | Tab |
|---|---|
| 3 s | previous case: 206 dots, 23 queries |
| 21 s | switched to the new case on its own; sources table filling |
| 27 s | ingest logged: full sources table, 1 query |
| 30–141 s | 17 → 22 → 65 → 143 → 193 → 310 → 346 → 351 dots; ring moves to each newest result |
| end | 351 dots, 20 queries — equal to `shown` and `queries` in `case.db` |

Hover text read from the live page (first dot): time, host, kind,
summary, citation `data/evidence.tar.gz:zeek01/smtp.json:1`, "first shown
by query #2". Screenshots in the session scratchpad.

Fixed from looking at it: the ring followed the last query even when it
returned nothing (now: the latest query with results), and ingest rows
read "showing 0 of 50" (now "indexed 50 sources").

**D6 done. Demo complete — stop for review.**

D1–D4 are Hermes-free and run on the system Python:
`PYTHONPATH=hermes/plugins/forensics python3 -m unittest discover -s hermes/plugins/tests`
(from the repo root; `PYTHONPATH` makes `forensics_engine` importable
without importing the Hermes-facing plugin package).

D0 comes first, though it needs Hermes, to prove the plugin loads at all
before anything is built on it.

## 2. Demo script — the agent under test sits the exam

Two terminals, same `HERMES_HOME`.

```bash
export HERMES_HOME="$HOME/.hermes-forensics"
HERMES_BIN=$HOME/src/hermes-agent/.venv/bin/hermes
```

1. **Terminal B:** `"$HERMES_BIN" dashboard` → open the **Forensics** tab.
   Empty until the run starts.
2. **Terminal A:** copy the case to a fresh directory and run the exam
   there, one-shot and unattended — the same shape as the Docker harness
   (`eval-harness/docker/run-case.sh:242`), plus the plugin's toolset and
   one prompt sentence naming the tool:

   ```bash
   RUN="$(mktemp -d)/phishing-c2-beacon"
   cp -R forensic-agent-tests/cases/phishing-c2-beacon "$RUN" && cd "$RUN"
   "$HERMES_BIN" chat --yolo --toolsets terminal,forensics --oneshot \
     -q "Read AGENTS.md in your working directory. Use the evidence_graph tool to index and search the evidence."
   ```

3. **Watch the tab.** It refreshes itself every 2 seconds: first the
   sources table (file names, record counts), then a dot for every record
   the agent's `search`/`timeline` calls return, and the query list — the
   agent's investigation trail. Hover a dot for the record and its
   citation.
4. The run ends with `QUESTION_ANSWERS.md` in `$RUN`. Not graded for the
   demo.

**Why the run copy.** The agent writes its answers into its working
directory; a copy keeps the repo checkout clean and gives the tool a
well-defined ingest root (R9). The case files themselves are never edited
— the prompt sentence is the only steering.

**Steering, strongest last** (2026-12-09): the tool description; the
prompt sentence above (the demo's choice); dropping `terminal` with
`--toolsets file,forensics` so the index is the only way to search
(fallback if D5 shows grepping). A bundled skill is deferred to
evaluation, where the prompt must be identical in both arms and only a
plugin-side pointer may differ.

**Secondary mode:** the same tab works unchanged for a human chatting
interactively (`"$HERMES_BIN"` inside the run copy, toolsets as above).

## 3. Cases

| Role | Cases |
|---|---|
| Development and demo | `phishing-c2-beacon` |
| Excluded from any later evaluation | `phishing-c2-beacon`, `benign-breakglass-account` (format sampled during design) |
| Kept unopened for later evaluation | `dga-beacon-logclear`, `insider-dns-tunnel-exfil`, `credential-spray-domain-compromise`, `pth-lateral-logclear` |

## 4. Decisions (2026-12-09)

| Decision | Choice |
|---|---|
| Purpose | demonstration of the concept, not production, not effectiveness; no score |
| Who investigates | the agent under test sitting the exam, one-shot (`--yolo --oneshot`), in a copy of the case |
| Steering | tool description + one prompt sentence; `--toolsets file,forensics` as fallback; no skill |
| Tool's toolset | `forensics` — named on `--toolsets` alongside `terminal` |
| Tool search | `tools.tool_search.enabled: "off"` in the demo home, so `evidence_graph` is offered directly, not behind `tool_search` |
| Location | repo root `hermes/plugins/`; docs `doc/`, plugin `forensics/`, tests `tests/` |
| Hermes version | local clone, v0.21.5 at `f97608f`, run from its `.venv` |
| Coding standards | `eval-harness/CODING_STANDARDS.md` in full, as doctrine; entry-point mapping in DESIGN.md §9 |
| Actions | `ingest`, `search`, `timeline`; `flows` as stretch |
| Visual | Hermes dashboard tab, polled every 2 s, swapped in only on change |
| Skill / prompt section / `/case` / static page | none in the demo |
| Archives | read in place, never extracted |
| Case shown in the tab | the most recently changed `case.db` |

## 5. Open items

| # | Item | Blocks | Notes |
|---|---|---|---|
| ~~O1~~ | ~~Working directory of the tool handler~~ | — | closed in D0: the directory `hermes chat` starts in |
| ~~O1b~~ | ~~Does `--toolsets` accept a plugin-registered toolset name?~~ | — | closed in D0: yes, with tool search off |
| ~~O2~~ | ~~Symlinked plugin directory loads~~ | — | closed in D0: doctor and discovery pass through the symlink |
| ~~O3~~ | ~~Default tool result-size limit~~ | — | closed in D3: 100,000 chars, scaled down for small contexts (HERMES.md §3); the plugin stops at a 40,000-char output budget. **D5: confirm the demo model's context is ≥ ~67k tokens** |
| ~~O4~~ | ~~Exact config key to disable the `session_search` toolset~~ | — | moot for the demo: the `--toolsets` allow-list leaves it out. Matters again for interactive use |
| ~~O5~~ | ~~Does the agent use the tool rather than grepping with `terminal`?~~ | — | closed in D5: it used the tool for most of its investigation (16 calls in the first run), alongside `terminal` |
| ~~O6~~ | ~~Model endpoint credentials~~ | — | closed in D0: new key in `~/.hermes-forensics/.env`; the Modal environment must be enabled before a run |

## 6. After the demo

Not planned in detail; listed so nothing is lost.

- Automated blinding test (case strings absent from plugin and fixtures).
- Ingest-coverage report across all 14 cases; next parsers by coverage
  (Windows event JSONL, syslog, EDR NDJSON, web/firewall logs).
- Case picker in the tab; static per-run page for benchmark archives.
- Findings ledger with `pre_tool_call`/`pre_verify` gates.
- Context engine — only if real runs show compaction.
- Evaluation against `eval-harness/doc/functional-test-steps.md`: plugin
  vs. no plugin, one-shot mode, fresh `HERMES_HOME` per arm, 3 runs per
  arm on the held-out cases.
