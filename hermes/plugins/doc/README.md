# Hermes plugins — `forensics`

A Hermes plugin that gives the investigating agent an evidence index it can
query, and shows the human the investigation as it grows, in a tab of the
Hermes dashboard.

Status (2026-12-09): **designed, not built. Target: a demonstration
version**, not production. Code quality is not relaxed for that —
`eval-harness/CODING_STANDARDS.md` is binding — only scope is.

| Document | What it holds |
|---|---|
| [DESIGN.md](DESIGN.md) | what the demo does, its rules, data model, tool, dashboard tab |
| [HERMES.md](HERMES.md) | the Hermes facts it is built on, verified at the pinned commit, and how to run Hermes from the local clone |
| [PLAN.md](PLAN.md) | build phases with done-criteria, the demo script, decisions, open items, what comes after the demo |

## In one paragraph

Today the agent reads raw logs through `read_file` (at most 2,000 lines or
100,000 characters per call) against evidence files of up to ~50 MB, so it
greps, or writes throwaway scripts that differ from run to run. The plugin
adds one tool, `evidence_graph`, that indexes the evidence once into a
per-session SQLite database and answers `ingest`, `search` and `timeline`
requests with compact rows, each carrying an exact citation. A
**Forensics** tab in `hermes dashboard` shows the indexed sources with
their record counts, then a timeline that gains a dot for every record the
investigation touches — details on hover — updating on its own while the
agent under test works through a case's exam (or while a human chats).

## Ground rules

- **Case-agnostic.** The plugin knows log *formats*, never cases. No case
  content in code, fixtures, schema text or the tab.
- **The agent answers; the tool fetches.** Records and numbers only — no
  answer text, no "malicious"/"anomalous" labels.
- **Doctrine.** `eval-harness/CODING_STANDARDS.md` applies in full to all
  Python under `hermes/` (DESIGN.md §9 lists how it maps onto Hermes's
  entry points).
- **Pinned Hermes.** The local clone at `f97608f` — v0.21.5 (2026.9.24),
  the last tagged upstream release. Only documented plugin surfaces are
  used, so the plugin is expected to carry forward (HERMES.md §1).

## Layout

```
hermes/plugins/
  doc/                        # these documents
  forensics/                  # the plugin; symlinked into $HERMES_HOME/plugins/forensics
    plugin.yaml
    __init__.py               # register(ctx): the tool
    schemas.py                # the tool schema the model reads
    handlers.py               # Hermes boundary: JSON string out, never raises
    forensics_engine/         # Hermes-free core, testable without Hermes
      formats.py  winevt.py  zeek.py  store.py  ingest.py
      query.py  view.py  strings.py
    dashboard/
      manifest.json           # adds the Forensics tab
      plugin_api.py           # GET /api/plugins/forensics/view
      dist/index.js           # polls the view, swaps it in when it changes
  tests/                      # unittest, synthetic fixtures only
    fixtures/
```

Tests live outside `forensics/` so they are never linked into a Hermes
profile.
