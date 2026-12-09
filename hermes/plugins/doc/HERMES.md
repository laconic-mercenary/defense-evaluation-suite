# Hermes facts the plugin is built on

Every fact below was read from the local clone at the pinned commit. Paths
are relative to the clone root. Re-verify after any Hermes upgrade —
Hermes's source wins on disagreement with this file.

---

## 1. The pinned version

| | |
|---|---|
| Clone | `$HOME/src/hermes-agent` |
| Commit | `f97608f178d1ffeca59860195ab7da295f7c8e5f` — "chore: release v0.21.5 (2026.9.24)" |
| Version | Hermes Agent v0.21.5 (`hermes --version`; upstream base `e5050a04`) |
| Python | 3.11.16, in the clone's own `.venv` (Hermes requires `>=3.11,<3.14`) |

Checked 2026-12-09: `v2026.9.24` is upstream's newest **tag**, so this is
the last tagged release. Upstream `main` has moved on since (`b862815`);
newer versions (0.23.x) are untagged `main`. Decision 2026-12-09: build on
0.21.5.

### Will it carry forward to newer Hermes?

Hermes publishes a native plugin compatibility contract
(`website/docs/developer-guide/plugins/index.md`, "Native plugin
compatibility contract"):

- documented `PluginContext` methods are never removed or renamed; new
  parameters are optional;
- deprecation needs a replacement, a once-per-process warning, and at least
  two subsequent minor releases of support;
- enforced by tests that load frozen external plugins.

The contract covers **documented** behaviour only. So the plugin uses only
documented surfaces — `register_tool`, `plugin_storage` — and avoids
`register_system_prompt_section`, which exists in `hermes_cli/plugins.py`
but is not in the plugin guide. Dashboard plugins have their own manifest
and SDK and are not named in the contract; they are the part most likely
to need touching on upgrade. `hermes plugins compat <path>` reports
deprecated import paths.

Record the Hermes commit in every run record. A different Hermes is a
different agent under test.

## 2. Running Hermes from the clone — no install needed

The clone carries a working environment; `hermes` is simply not on the PATH.

```bash
HERMES_BIN=$HOME/src/hermes-agent/.venv/bin/hermes
"$HERMES_BIN" --version
```

Use a **dedicated home**, never the personal `~/.hermes` (memories, past
sessions and installed skills would leak into the investigation).
`HERMES_HOME` selects it (`hermes_constants.py:112`), and **every Hermes
process of the demo — chat and dashboard — must export the same value**:

```bash
export HERMES_HOME="$HOME/.hermes-forensics"
```

Seed it with only what the model connection needs — `config.yaml`'s
`model:` block and the provider key in `.env` — then link and enable the
plugin:

```bash
mkdir -p "$HERMES_HOME/plugins"
ln -s $HOME/src/defense-evaluation-suite/hermes/plugins/forensics \
      "$HERMES_HOME/plugins/forensics"
"$HERMES_BIN" plugins enable forensics
"$HERMES_BIN" plugins doctor "$HERMES_HOME/plugins/forensics" --ci
```

### Isolation settings

| Setting | Why | Where |
|---|---|---|
| `memory.memory_enabled: false`, `memory.user_profile_enabled: false` | built-in memory carries across sessions | `cli-config.yaml.example:974` |
| no `memory.provider` | external memory plugins likewise | `plugins/memory/` |
| disable the `session_search` toolset | lets the agent search **past conversations** | `toolsets.py:134` |

For the demo these matter less than for evaluation, but a clean home keeps
the demo honest. The exact key for disabling a toolset is open (PLAN.md §5).

### Launch modes

`hermes chat -q "…"` on a real terminal **seeds an interactive session**;
it answers and exits only with `--oneshot`, with `-Q`, or on a non-TTY
(`hermes_cli/_parser.py:214`). The two modes get different system prompts
(`agent/prompt_builder.py:1376-1402`, `agent/oneshot_footprint.py:21-47`):
interactive tells the model it "MUST load" any partly relevant skill and
offers `skill_manage`; one-shot loads skills sparingly and removes
`skill_manage`. **The demo is one-shot**: the agent under test sits the
exam unattended, launched like the Docker harness
(`eval-harness/docker/run-case.sh:242`):
`hermes chat --yolo --toolsets <list> --oneshot -q "…"`.

- `--toolsets` is an **allow-list**: the harness passes only `terminal`,
  so a plugin tool is invisible unless its toolset is named too
  (`--toolsets terminal,forensics`). Verified in D0: a plugin toolset name
  is accepted, provided tool search is off (§3).
- `--yolo` auto-approves commands; needed when nobody is at the terminal.

## 3. Plugins and tools

Source: `website/docs/developer-guide/plugins/index.md`,
`hermes_cli/plugins.py`, `plugins/AGENTS.md`.

- **Layout:** `$HERMES_HOME/plugins/<name>/` with `plugin.yaml` and
  `__init__.py` defining `register(ctx)`. The plugin is imported as a
  namespaced package, so relative imports work inside it.
- **Manifest:** `name`, `version`, `description`, `provides_tools`,
  `provides_hooks`. Unknown fields are ignored.
- **Opt-in:** `hermes plugins enable <name>`. New tools take effect **from
  the next session**.
- **Check:** `hermes plugins doctor <path> --ci`.
- **Debug:** `HERMES_PLUGINS_DEBUG=1 hermes plugins list`; failures always
  land in `$HERMES_HOME/logs/agent.log`.
- **Core is off limits:** plugins never modify Hermes core files.

`ctx.register_tool(name, toolset, schema, handler, check_fn=None,
requires_env=None, is_async=False, description="", emoji="",
override=False)` (`hermes_cli/plugins.py:456`):

- `schema` is `{"name", "description", "parameters": <JSON Schema>}`; the
  description is how the model decides when and how to call the tool.
- **Handler contract:** `def handler(args: dict, **kwargs) -> str`.
  **Always return a JSON string, success and error alike. Never raise.**
  Hermes injects `task_id`, `session_id`, … and forwards only the keywords
  the signature names.
- **Plugin tools are hidden by default ("tool search").** Every plugin
  tool is *deferrable* (`tools/tool_search.py:150`), and with
  `tools.tool_search.enabled` at its default `auto`, deferral activates
  whenever any deferrable tool exists (`should_activate`, line 197). The
  model then sees only `tool_search`/`tool_describe`/`tool_call` bridge
  tools and a one-line listing, and must search before it can call
  `evidence_graph`. Verified 2026-12-09 (D0): with the default, `--toolsets
  terminal,forensics` offers `terminal, tool_call, tool_describe,
  tool_search`; with

  ```yaml
  tools:
    tool_search:
      enabled: "off"
  ```

  it offers `evidence_graph, process_manage, terminal`. The demo home sets
  `off`. For evaluation, set it identically in **both** arms — it changes
  the tool surface of the no-plugin arm too.
- **Result size (O3, checked at D3).** A tool result longer than a
  threshold is written to `$HERMES_HOME/cache/spillover/` and the model
  gets a 1,500-character preview plus the path
  (`tools/tool_result_storage.py`). Threshold = `max(8,000,
  min(context_tokens × 4 × 0.15, 100,000))` characters
  (`tools/budget_config.py:92`); a per-tool registry value
  (`tools/registry.py:194`) is capped at the same value, and plugin
  `register_tool` does not expose it anyway. So the plugin's own 40,000
  character output budget stays whole only on models with a context of
  about 67k tokens or more — check the demo model's context at D5.

### State

```python
from plugins.plugin_storage import plugin_data_dir
plugin_data_dir("forensics")   # <HERMES_HOME>/plugin-data/forensics/, created on first use
```

(`plugins/plugin_storage.py:27`). Never write state into the plugin's own
directory — `hermes plugins update`/`remove` replace it. The data
directory is profile-scoped: chat and dashboard see the same cases only if
they share `HERMES_HOME`.

## 4. Skills and prompt text — not used in the demo

- `ctx.register_skill(name, path)` (`hermes_cli/plugins.py:993`,
  documented) makes a read-only skill loadable as `forensics:<name>`. It is
  **not** listed in `<available_skills>`, so the model only finds it if
  pointed to it.
- The pointer would be `ctx.register_system_prompt_section(…)`
  (`hermes_cli/plugins.py:936`), which is **undocumented**, so outside the
  compatibility contract (§1).
- Demo decision (2026-12-09): neither. The tool description carries the
  usage guidance. If a skill is added later, the documented way to point at
  it is `pre_llm_call` context injection (plugin guide, "`pre_llm_call`
  context injection").

## 5. Slash commands — not used in the demo

`ctx.register_command(name, handler, description="", args_hint="")`; the
handler receives **only the raw argument string** — no `session_id`, no
`ctx`. The dashboard tab replaces the earlier `/case` idea.

## 6. Hooks — available, unused in the demo

`VALID_HOOKS` (`hermes_cli/plugins.py:109`) includes `pre_tool_call` (may
`block`), `post_tool_call`, `pre_verify` (fires when files were changed
this turn and the agent is about to stop; may return "continue"; bounded by
`agent.max_verify_nudges`, default 3 — `agent/turn_stop_gates.py:52`),
`on_session_start`, `on_session_end`, `pre_llm_call`. These are where the
later findings-ledger gates would live.

## 7. Dashboard plugins — the demo's visual

Sources: `website/docs/user-guide/features/extending-the-dashboard.md`,
`website/docs/user-guide/features/web-dashboard.md`,
`hermes_cli/web_server_dashboard.py`, `plugins/kanban/dashboard/`.

- **Start:** `hermes dashboard` serves `http://127.0.0.1:9119`.
- **No login locally.** The auth gate engages only on a non-loopback bind;
  a non-loopback bind without an auth provider fails closed at startup
  (`web-dashboard.md`, "You must be authenticated"). The demo stays on
  `127.0.0.1`. The API still needs the page's session token (header
  `X-Hermes-Session-Token`, value from `window.__HERMES_SESSION_TOKEN__`,
  rotated on every restart; `web/src/lib/api.ts:48`) — `SDK.fetchJSON`
  adds it; a bare `curl` gets 401 (checked at D6).
- **Run for the demo:** `hermes dashboard --skip-build --no-open` (the
  clone ships a built UI in `hermes_cli/web_dist`). Plugin back ends are
  imported once at startup: restart after changing the engine.
- **Icons:** the manifest `icon` must be a key of `ICON_MAP`
  (`web/src/App.tsx:228`, lucide names such as `Activity`); anything else
  shows a puzzle piece.
- **Discovery:** `<plugin>/dashboard/manifest.json`, scanned under
  `$HERMES_HOME/plugins/*/` (`web_server_dashboard.py:548`); rescan with
  `GET /api/dashboard/plugins/rescan` or restart.
- **Manifest:** `name`, `label`, `icon`, `version`, `tab.path`,
  `tab.position`, `entry` (JS), optional `css`, `api` (backend file).
- **Front end:** a plain script (no build step) that takes React, hooks
  and shadcn components from `window.__HERMES_PLUGIN_SDK__` and calls
  `window.__HERMES_PLUGINS__.register(name, Component)` within 2 seconds of
  loading. `SDK.fetchJSON(url)` adds the session token and parses JSON.
  **No chart library** — graphics are hand-written SVG.
- **Back end:** `api` names a Python file exporting a FastAPI `router`,
  mounted at `/api/plugins/<name>/` (`web_server_dashboard.py:798-880`).
  - It is mounted **only if the plugin is in `plugins.enabled`**
    (`_plugin_api_mount_skip_reason`, line 782).
  - It is loaded with `importlib.util.spec_from_file_location` as a
    **standalone module** named `hermes_dashboard_plugin_<name>` — not as
    part of the plugin package, so relative imports do not work there.
  - Its path must resolve inside the dashboard directory; both sides are
    `resolve()`d, so a symlinked plugin directory passes.
  - It runs inside the dashboard process and may import Hermes modules
    (e.g. `plugin_storage`).

## 8. How the agent reads evidence without the plugin

`read_file` caps at `DEFAULT_READ_LIMIT = 2000` lines
(`tools/file_operations_common.py:271`) and 100,000 characters
(`tools/file_tools.py:50`, configurable as `file_read_max_chars`), then
pages with offsets. `search_files` and `terminal` are the alternatives.
This is the baseline the plugin is compared against.
