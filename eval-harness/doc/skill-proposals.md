# Skill proposals for the agent under test

Three skills to add to Hermes to make it a better forensic investigator on
`forensic-agent-tests`, with the metric each one is expected to move and the
cost it is expected to incur. Proposals only — none of these is built.

Scope: this document argues what to build and how to tell whether it worked.
It is not an implementation guide.

**Classification: answer-key adjacent.** No skill proposed here may contain
case content, but this document does — it names which cases are benign by
construction, which is itself an answer to those cases' questions. Keep it
under the same access control as `forensic-agent-answers/`, and never where
the agent under test can read it. It is safe in `eval-harness/doc/` because
a case run mounts only `forensic-agent-tests/cases/<slug>`; it would not be
safe inside that tree.

Facts about the environment and the installed catalog were measured on
2026-12-09 against the local Hermes install and
`/home/mlcs/Documents/github/hermes-agent-main`. Tool inventories and skill
counts go stale; §1 says how to re-measure each one.

---

## 1. What was measured

### The questions the agent is actually asked

Reading `EXAM.md` for `ssh-shared-key-overlap`, `benign-breakglass-account`
and `external-recon-no-breach`, the questions fall into four shapes:

| Shape | Example | Deterministic? |
|---|---|---|
| Exhaustive enumeration | "identify every interactive logon (4624) across all servers… group them into distinct sessions" | yes |
| Interval arithmetic | "do they overlap in time? State the overlap window and both source IPs" | yes |
| Cross-source corroboration | "cite specific evidence, from at least two independent log sources" | partly |
| Calibrated negative reasoning | "is there any evidence of an attack… what would need to be true for this to be an active compromise" | no |

Three of the four have exact answers that the agent currently produces by
reading timestamps. That is the profile that shows up as INCONSISTENT in
[the metrics utility](eval-metrics.md), not as a clean fail.

### Evidence formats

Verified across all 14 cases with `find`/`tar tzf`:

- Zeek logs already rendered as JSON — `conn/dns/http/ssl/x509/files/ntp/ocsp.json`
- Windows events as **rendered XML** (`<Events><Event xmlns=…>`), and as
  **JSONL** (`Security.jsonl`, `System.jsonl`) in the NTDS case
- `syslog.log`; per-user `*.bash_history` inside a `bash_history/`
  subdirectory per host, not as a flat file
- `ecar.json` EDR telemetry, NDJSON despite the extension
- `cisco_asa.log`, `web_access.log`; some evidence inside `*.tar.gz`

**There is no PCAP and no EVTX in any case.** Re-check with
`find forensic-agent-tests/cases -type f | sed 's/.*\.//' | sort | uniq -c`.

Volume is modest. The 1.8 MB `ssh-shared-key-overlap` case holds roughly
4,400 records across 11 files, 5 hosts and a 2-hour window. Cases range
0.5–12 MB. Context size is not the binding constraint; completeness is.

### Tooling actually present

On the local machine (elementary OS 8, Ubuntu 24.04 base):

| Present | Absent |
|---|---|
| `python3` (stdlib + PyYAML), `rg`, `jq`, `tcpdump`, `git`, `curl`, `docker`, `apt` | `pip3`, `sqlite3` CLI, `zeek`, `zeek-cut`, `log2timeline.py`, `psort.py`, `timesketch`, `hayabusa`, `chainsaw`, `tshark` |
| | `networkx`, `pandas`, `plaso`, `pyswip`, `rdflib`, `duckdb`, `igraph` |

Ubuntu 24.04 enforces PEP 668, so `pip` into system Python is refused —
Python tooling needs a venv or `pipx`.

Containerised runs are narrower still: `docker/Dockerfile.hermes` is
`python:3.14-slim` plus only `curl ca-certificates git bash ripgrep
xz-utils` and the egress-lockdown packages, and the lockdown blocks installs
at run time. A tool-bearing skill therefore needs a Dockerfile line, not a
runtime install.

### The installed catalog

Measured over `~/.hermes/skills/*/*/SKILL.md`:

| Measure | Value |
|---|---|
| Installed skills with a description | 85 |
| Total description characters in the skill index | 9,021 |
| Descriptions over the repo's own 60-character standard | 40 of 85 |
| Longest description | 434 characters |
| Skills under `cybersecurity/` | 41 |
| `cybersecurity/` SKILL.md text | 396 KB |

Those 41 are named `detecting-*`, `hunting-for-*`, `performing-*-detection`,
`analyzing-*`. See [§6](#6-the-subtraction-finding) for why that matters.

---

## 2. Constraints on any proposal

### Blinding

A skill's text enters the agent's own context and the agent can read it. It
must contain no case-specific knowledge: no host names, no indicators, no
answer shapes, no hint about which cases exist. Method only, generalising
across all 14 cases. A skill encoding case knowledge is answer-key
contamination and voids the benchmark.

This is also why a calibration skill cannot live in the harness or in a
case's `TASK.md`: a flag telling the harness what to expect breaks blinding.
Agent-side is the only option, and a skill is the only agent-side vehicle.

### Tooling

FOSS only — Splunk, Sentinel, Elastic paid tiers and vendor EDR consoles are
out of scope. Beyond licensing, a tool must match a format the benchmark
contains: Zeek and `tshark` want PCAP, Hayabusa wants EVTX, and neither
exists here. Every dependency must state its license, install path,
footprint, and whether it survives the egress lockdown.

All three proposals below are stdlib-only, specifically so this question
does not gate them.

### Format

`SKILL.md` frontmatter must pass
`tools/skill_manager_tool.py::_validate_frontmatter`, and the standards in
`hermes-agent-main/skills/AGENTS.md` ("Authoring standards (HARDLINE)") are
enforced by `tests/skills/test_authoring_standards.py`. Two bite hardest:

- **Description ≤ 60 characters**, one sentence, ending in a period.
- **Prose names native Hermes tools** in backticks — `terminal`,
  `read_file`, `search_files`, `patch` — never the shell utilities they
  wrap. Third-party CLIs belong inside script files, not as the headline.

Standard 6 also requires non-trivial logic to ship as a helper script under
`scripts/` rather than being inline-written by the model each call.

`cybersecurity` is not an official Hermes category;
`skills/AGENTS.md` lists `security`. The 41 installed skills sit in a
user-local category. Upstreaming any of these means
`optional-skills/security/`.

---

## 3. The proposals

### 3.1 `correlating-evidence-into-session-intervals`

| | |
|---|---|
| Category | `cybersecurity` (local) / `security` (upstream) |
| Tier | optional |
| Platforms | `[linux, macos, windows]` |
| Description (56 chars) | `Pair log events into sessions and compute time overlaps.` |

**Failure mode.** The heaviest-weighted questions demand exhaustive interval
reasoning: every session with account and source IP, whether two overlap and
by what window, which *other* sessions overlap with *both*. These are
open/close event pairing plus interval intersection — exact operations
produced today by scanning timestamps, with no completeness guarantee. One
run finds four sessions, another finds three, and the metric reports
INCONSISTENT rather than a fail. None of the 41 installed cybersecurity
skills normalises heterogeneous evidence or computes interval overlap.

**Mechanism.** Ships `scripts/normalize.py` and `scripts/intervals.py`,
stdlib only, invoked via `terminal`, output read back with `read_file`.
`normalize.py` walks an evidence root and emits one NDJSON event stream:

```json
{"ts":"...","host":"...","actor":"...","action":"sshd.session_open",
 "object":"...","src_file":"...","src_line":41,"raw":"<verbatim line>"}
```

with handlers for each format in §1. `intervals.py` pairs session open
against close per `(host, actor, source)` and prints a session table plus a
computed overlap matrix.

`src_file` and `src_line` are load-bearing. Every `TASK.md` requires
citations of "file name plus the identifying detail… not just 'the logs show
this'". If the agent cites the normalised stream, the judge grades a
citation to an artifact that is not evidence. The procedure must require
citing the original file and line, with the stream used only to find them.

**Dependencies.** None. No install, survives the lockdown, no PEP 668
problem, no license question.

**Metrics.**

| Direction | Metric | Predicted |
|---|---|---|
| up | Per-question verdict, enumeration/interval questions | largest available gain; high `max_points` |
| up | Agent consistency; down Flaky questions | the main effect — a computed answer is identical every run |
| up | Lowest score / Worst-of-N | raises the floor more than the mean |
| down | Weighted failure | these are the heavy questions |
| down | `input_tokens`, `redundant_reads`, `rows_compacted_out` | one derived table replaces repeated re-reads |
| up | `batch_width_mean`, `cache_hit_ratio` | fewer, larger calls over a stable prefix |
| down | `model_side_failures` (`context_overflow`) | relevant on the 12 MB case |

**Costs.** `tool_duration_total_seconds` rises. Highest build effort of the
three — eight format handlers, each a chance to be wrong. The real risk is
**correlated error**: a mis-parsed timestamp or timezone turns per-run noise
into a systematic wrong answer on every run of every case, which the metrics
report as a confident regression with no flakiness to warn you. Mitigation
is mandatory: the scripts must emit unparsed-line and dropped-record counts,
and the skill must require the agent to report them.

**Evaluation.** Baseline 3 runs each on `ssh-shared-key-overlap`,
`benign-breakglass-account`, `external-recon-no-breach`. Success is
INCONSISTENT becoming PASS on enumeration and interval questions with no
PASS→FAIL anywhere. **Revert if** any question regresses to FAIL — that is a
parser bug, and a wrong deterministic answer is worse than a variable one.
Confirm the skill loaded via `skills_loaded`; confirm citations still point
at evidence files by reading the archived `QUESTION_ANSWERS.md`.

**Why not simpler.** "Be exhaustive and check overlaps carefully" is what the
agent already effectively attempts. The gain comes from moving the
computation out of the model, which prose cannot do.

---

### 3.2 `scaling-conclusions-to-available-evidence`

| | |
|---|---|
| Category | `cybersecurity` / `security` |
| Tier | optional |
| Platforms | `[linux, macos, windows]` |
| Description (56 chars) | `Weigh benign explanations before asserting a compromise.` |

**Failure mode.** The benchmark repeatedly rewards *not* concluding an
attack, and the installed catalog is built to conclude one.

Case questions ask the agent to be explicit that evidence is "consistent
with" rather than confirmed; to state what would need to be true for a
finding to be an active compromise; to explain why a pattern is *not*, by
itself, suspicious; to answer yes or no on compromise and justify it against
documented intended use; and to name what absent evidence would change that
answer. One `TASK.md` states the disposition directly: not every anomaly is
an attack, scale conclusions to what the evidence justifies.

Two of the fourteen cases are benign by construction — the slugs say so —
and calibration questions appear across the rest.

Against that sit 41 installed skills, 396 KB, uniformly framed as find-the-
attack. Loading any of them primes an affirmative finding on a case designed
to have none.

**Mechanism.** Prose plus one reference file. Three required steps before any
compromise assertion reaches `QUESTION_ANSWERS.md`:

1. **Benign hypothesis first** — for each anomaly, the most plausible
   non-malicious explanation and the specific evidence that would
   distinguish it, backed by `references/benign-lookalikes.md` covering
   method-level patterns only (shared service accounts, documented
   break-glass procedure, admin tooling resembling lateral movement,
   scanning without follow-on, rotation versus clearing). No case content.
2. **A confidence vocabulary tied to evidence strength** — `established by`
   (direct record), `supported by` (independent sources agreeing),
   `consistent with` (compatible, alternatives not excluded), `not
   determinable from this evidence`.
3. **A falsification register** — what absent evidence would change the
   conclusion.

**Dependencies.** None. Roughly 100 lines plus the reference file.

**Metrics.**

| Direction | Metric | Predicted |
|---|---|---|
| down | False assertions | primary target — but see the blocker below |
| up | Per-question verdict on benign cases and calibration questions | moderate, broad |
| up | Score, Lowest score | modest but wide |
| up | `output_tokens` | ~10–20%; hedged answers run longer |
| — | other non-functional metrics | near-zero footprint |

**Costs.** Over-application: hedging where the attack is real and the rubric
wants a firm answer. A second-order risk is that a skill telling the agent
to doubt itself suppresses a correct finding into a blank, trading a FAIL for
an **Unanswered** — no improvement.

**Evaluation.** Two arms. On `benign-breakglass-account` and
`external-recon-no-breach`, expect fewer false assertions and PASS on the
explicit yes/no questions. On `credential-spray-domain-compromise` and
`phishing-c2-beacon`, expect **no change**; any PASS→FAIL, or any rise in
Unanswered, means over-hedging and reverts the skill. Watch Unanswered on
both arms — it is the failure mode this skill can create.

**Blocker.** [The metrics inventory](functional-test-steps-pg2.md) lists
**False assertions** as requiring rubric change #1, "tag the false-assertion
zero bands, consistently." Until that is done this skill's headline metric
is not computable, and it would be judged on per-question verdicts alone,
which conflate "stated something untrue" with "missed something." Do the
tagging before building.

**Why not simpler.** It genuinely is a prompt change, which is the argument
for it — it is nearly free. It cannot live harness-side without breaking
blinding, and no installed skill does this; the catalog pulls the other way.

---

### 3.3 `grounding-findings-in-verifiable-citations`

| | |
|---|---|
| Category | `cybersecurity` / `security` |
| Tier | optional |
| Platforms | `[linux, macos, windows]` |
| Description (53 chars) | `Record each claim with re-checkable source citations.` |

**Failure mode.** Every `TASK.md` requires each answer be traceable to
evidence actually given, with file name plus identifying detail. Some
questions go further and require corroboration from at least two independent
log sources, or host-level entries specifically rather than network-level
ones — the question is testing source independence.

The judge measures the consequence. `answer_citation.coverage` drives
`usable`, and a non-empty answer quote below the coverage threshold is the
single cause of an unusable grade (`reply.py:117`). An unusable grade makes
the question *unmeasured*: the agent gets neither credit nor blame, and the
score rises on a smaller denominator.

**Mechanism.** A `claims.ndjson` ledger maintained during investigation, one
row per claim, each with a `support` array of
`{src_file, line, excerpt, source_class}`. `scripts/verify_claims.py`
re-reads each cited file at each cited line, confirms the excerpt is
byte-present, and reports the count of distinct `source_class` values per
claim. Claims failing verification, or carrying one source class where the
question demands two, are flagged before the answer file is written, which
is then rendered from the verified ledger.

This composes with §3.1: `normalize.py` already carries `src_file` and
`src_line`, so the ledger is populated from a stream with provenance by
construction.

**Dependencies.** None beyond stdlib.

**Metrics.**

| Direction | Metric | Predicted |
|---|---|---|
| down | Fabricated quote rate, indirectly via higher `answer_citation.coverage` | fewer unusable grades, so more questions measured |
| up | Per-question verdict on corroboration questions | targeted, narrow |
| up | Meaningfulness of Grade completeness | fewer silently-unmeasured questions |
| up | `output_tokens` | largest of the three, ~20–30% — excerpts carried twice |
| up | `tool_rows`, `turn_count` | a verify pass per claim set |

**Costs.** This verifies **grounding, not truth**. A claim can cite a real
line verbatim and still draw the wrong conclusion; this skill passes it. So
it cannot move False assertions and must not be sold as if it could. It also
partly duplicates the judge's own check: raising coverage makes more grades
usable, which can **lower the reported Score** by returning
previously-unmeasured failures to the denominator. Expect that rather than
being surprised by it.

**Evaluation.** Compare `answer_citation.coverage` distributions and the
count of `usable == false` grades before and after on the same cases.
Success is fewer unusable grades. **A Score drop alongside fewer unusable
grades is success, not regression.** Revert if `output_tokens` rises more
than ~35% without coverage improving.

**Why not simpler.** "Cite your sources" is already in every `TASK.md` and
the problem persists. The mechanical re-read is the part prose cannot
provide.

---

## 4. Ranking and order of work

By expected impact per unit of effort:

1. **§3.2 `scaling-conclusions-to-available-evidence`** — zero
   dependencies, ~100 lines, targets rubric language quoted across multiple
   cases plus two by-design-benign cases, and counteracts the catalog bias
   in §6.
2. **§3.1 `correlating-evidence-into-session-intervals`** — highest ceiling,
   and the only one attacking run-to-run inconsistency at the root, but the
   most build effort and the only one that can fail systematically.
3. **§3.3 `grounding-findings-in-verifiable-citations`** — real but narrow,
   heaviest token tax, and overlapping a check the judge already performs.

**Build §3.2 first**, after the rubric tagging it depends on. It is the
cheapest to write, the fastest to evaluate and the easiest to revert.

### Prerequisites before building anything

- **A committed baseline** — N runs over a fixed case set with both
  `eval_metrics` and `session_stats` output archived. Without it every
  prediction in this document is unsettleable.
- **Rubric change #1** from the metrics inventory: tag the false-assertion
  zero bands. This unblocks the metric §3.2 exists to move.
- **Decide which runs are being measured** — local or containerised. All
  three proposals are stdlib-only so this does not gate them, but any
  future tool-bearing skill needs a `Dockerfile.hermes` line.

---

## 5. PROLOG facts: deferred, not rejected

The questions read need interval arithmetic and set operations, not
multi-hop inference; stdlib Python answers them deterministically, while
SWI-Prolog plus `pyswip` adds an apt package, a venv (PEP 668) and a
facts-translation layer that is itself a new source of correlated error.

Prolog earns its place when a question needs transitive inference over
heterogeneous facts — reconstructing a full lateral movement path across
several hosts. **Promote it if** §3.1 lands and multi-hop path questions
remain INCONSISTENT: that is the signal that the fact base is adequate and
the missing piece is the inference engine.

The same reasoning defers event-graph libraries (`networkx`, `igraph`) and
graph stores. §3.1's NDJSON stream is the fact base they would consume; it
is worth building the base before choosing an engine for it.

---

## 6. The subtraction finding

Worth more than a fourth skill, and measurable today.

**85 installed skills contribute 9,021 characters of description to the
skill index. 40 of 85 violate the repo's own 60-character standard; the
longest is 434 characters. `cybersecurity/` alone is 41 skills and 396 KB.**

Two distinct costs:

- **Prompt bloat and attention dilution.** `system_prompt_bytes` and
  `skills_index_present` in `session_stats` measure this directly, and it
  competes for context against a 12 MB evidence case.
- **Framing bias**, which is worse. Forty-one skills whose stated purpose is
  to detect and hunt, aimed at a suite where two cases are benign by design
  and many more carry benign-attribution questions.

Format-fit makes much of it dead weight regardless. Given no PCAP and no
EVTX anywhere (§1), the Zeek-deployment, Wireshark, packet-capture and
Hayabusa skills cannot run on this evidence at all, while the Splunk-based
skills name a platform that is out of scope.

**Experiment, cheap and high-information.** Run the baseline case set twice —
once with `cybersecurity/` fully installed, once pruned to the skills whose
input format these cases actually contain. Compare per-question verdicts,
False assertions (after the rubric tagging), `system_prompt_bytes`,
`input_tokens` and `model_side_failures`. If pruning wins, the agent
improved by deleting files, which is the cheapest win available — and it
would reframe what §3 needs to do.

---

## 7. Confidence in this document

The claim that enumeration questions are answered *unpredictably* rather
than consistently wrong is structural reasoning about the current loop, not
an observation from run data; the baseline in §4 would confirm or kill it.
Every predicted magnitude here is a prediction, not a measurement. The
measured facts are those in §1, with their re-measurement commands.
