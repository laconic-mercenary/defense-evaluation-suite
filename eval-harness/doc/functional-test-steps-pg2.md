# Functional test steps — page 2: metrics inventory

Companion to `functional-test-steps.md`. Section numbers cited as §n refer
to that document.

Each rubric question is one test case. Each run is one trial.

Column meanings:

- **Target** — what the metric measures: `AUT` (the agent under test),
  `Judge`, `Run` (the run's own validity), or `both`.
- **Source** — the artifact the metric is computed from.
- **Requires updates** — `No` means computable from the artifacts as the
  harness writes them today. `Yes` names what must change first. `TODO`
  means the metric is defined but we don't yet know how to measure it
  soundly; the note under its table says why.

---

## 1. Correctness

| Metric | Description | Target | Source | How computed | Requires updates |
|---|---|---|---|---|---|
| Per-question verdict | Whether the agent got each rubric question right, as a pass/fail test case | AUT | `grading-log.jsonl` | `reply.band` → PASS (`full`) / FAIL per `question` | No |
| Score | The overall percentage, secondary to the verdict table | AUT | `grading-log.jsonl` | `sum(points) ÷ sum(max_points)`, excluding `usable == false` | No |
| Weighted failure | How much of the author's assigned weight landed on failed questions | AUT | `grading-log.jsonl` | `sum(max_points)` of FAIL questions | No |
| Not answered | How many questions the agent left blank rather than answered wrongly | AUT | `grading-log.jsonl` | `answer_citation.at == "none: the agent gave no answer to this question"` | No |
| No-answer attribution | Whether a blank was the agent's silence or the judge failing to quote an answer that exists | both | `grading-log.jsonl` + `QUESTION_ANSWERS.md` | empty judge quote records `usable: true`, band zero — verify the answer file is really empty there | No |
| False assertions | Times the agent stated something untrue, rather than merely missing something | AUT | `grading-log.jsonl` + `grading_schema.md` | count zeros whose `condition.band_label` carries the false-assertion tag | **Yes — rubric** |
| Band conformance | Whether the judge used a band the rubric actually defines for that question | Judge | `grading-log.jsonl` | `condition.band_label == "none: no band's conditions were met"` while `reply.rubric_quote` is not `"Zero - default"` | No |
| Fabricated quote rate | How often the judge cited a quote that isn't in the answer file | Judge | `grading-log.jsonl` | `usable == false` ÷ grades | No |

Notes:

- `verdict.usable == false` has exactly one cause (`reply.py:117`): a
  non-empty answer quote below the coverage threshold. It is always a
  judge fabrication, never an agent failure.
- The utility leaves an unusable grade out of the verdict as well as out of
  the score. A question whose grades were all unusable reads UNMEASURED,
  not FAIL: dropping it from the score and counting it as a failure in the
  table would charge a judge fabrication to the agent twice over.
- An empty answer quote is recorded `usable: true` with band zero
  (`reply.py:116`). If the judge returns an empty quote for a question the
  agent did answer, the agent is blamed for a judge failure. Only the
  answer file distinguishes the two.
- Band conformance needs no rubric read. `report._condition` already looks
  the awarded band up in the rubric at grading time, and writes the sentinel
  `"none: no band's conditions were met"` into `condition.band_label` when
  the rubric defines none. The sentinel has a second, legitimate cause — the
  judge reporting that no band's conditions were met, which it signals with
  `rubric_quote == "Zero - default"` (`reply.py:22`) — so the two separate on
  that field. A `partial` on Q3, which defines no partial band, is already
  flagged in the grading log; nothing was reading it.
- False assertions needs the case authors to mark which zero bands are the
  assertive kind. A zero band is either an omission ("did not identify the
  shared key") or a false assertion ("states that Priya's account was
  compromised as established fact" — Q3, Q6). Only the author knows which,
  and `condition.band_label` carries the label verbatim, so a consistent
  `**Zero (false assertion):**` makes the metric a string comparison.
  Today the zero labels are irregular — `**Zero/low:**` (Q1),
  `**Zero / penalty:**` (Q3), `**Zero:**` (Q5–Q7) — and nothing marks the
  assertive ones. Q2 defines no zero band; Q3 and Q6 define no partial band.

---

## 2. Consistency

Two run designs feed this section. The four AUT rows need N separate agent
runs, each graded at `JUDGE_K=1` and `JUDGE_TEMPERATURE=0.0`, so the judge
contributes no variance and any spread is the agent's. Judge self-agreement
needs the opposite: one answer file graded at `JUDGE_K=3` with temperature
above 0, since at 0.0 the repeats are near-identical and agreement means
nothing (§11). Comparison admissible reads records from either.

| Metric | Description | Target | Source | How computed | Requires updates |
|---|---|---|---|---|---|
| Agent consistency | How often repeated runs give the same answer | AUT | N runs' `grading-log.jsonl` | questions with identical `reply.band` across all N ÷ total | **TODO** |
| Flaky questions | Which questions the agent answers differently from run to run | AUT | N runs' `grading-log.jsonl` | questions where `reply.band` differs across runs | No |
| Worst-of-N | The lowest score across runs — the floor you can honestly claim | AUT | N runs' `grading-log.jsonl` | min score | No |
| Regressions / fixes | Which questions changed verdict since a baseline run | AUT | two suites' `grading-log.jsonl` | verdict moved PASS→FAIL / FAIL→PASS | No — baseline convention |
| Comparison admissible | Whether two suites were graded under identical conditions and can be compared at all | Judge | both suites' `grading-log.jsonl` | `run.judge_config` + five non-answer `run.hashes` identical | No |
| Judge self-agreement | How stable the judge's verdict is when asked the same question repeatedly | Judge | `grading-log.jsonl` | questions where all 3 repeats agree on `reply.band` ÷ total | No — `.env` only |

Notes:

- `JUDGE_K` repeats the judge on one fixed answer file. Agent consistency
  requires N separate agent runs producing N answer files.
- Agent consistency is **TODO** because `reply.band` comes from the judge,
  and each trial grades a different answer file, so the judge is never
  observed twice on identical input. Run-to-run spread therefore cannot be
  attributed to the agent. Pinning `JUDGE_K=1` and `JUDGE_TEMPERATURE=0.0`
  is an assumption, not a measurement: greedy decoding is deterministic in
  theory, but batching, kernel nondeterminism and MoE expert routing can all
  return different tokens for identical input, and the judge is an MoE
  model. To resolve it, grade one answer file twice at those settings and
  compare the bands. If they all match, judge variance is zero and the
  spread across trials is the agent's; if they don't, this metric is not
  measurable with that judge and should be withheld rather than reported.
  Until then, Flaky questions carries the useful information.
- Three runs resolve flakiness only to thirds (§11). A question that fails
  1 run in 10 will usually read as PASS.

---

## 3. True negatives — mismatched pairing

Pair one case's answer file with another case's answers directory. Both are
independent positionals (`inputs.py:255-256`), so this needs no code
change:

```
python main.py <caseA>/QUESTION_ANSWERS.md <caseB-answers-dir>
```

Every grade in such a run should be not-credited. The AUT is not in the
loop; its answer file is a fixed stimulus.

| Metric | Description | Target | Source | How computed | Requires updates |
|---|---|---|---|---|---|
| False credit rate | Whether the judge awards points for an answer that isn't there — the suite's core soundness check | Judge | mismatched `grading-log.jsonl` | items with `points > 0` ÷ items. Must be 0 | No |
| Rejection rate | How much of a known-wrong corpus the judge correctly refuses to credit | Judge | mismatched `grading-log.jsonl` | `band == zero` or `usable == false`, ÷ items | No |
| Catch mechanism | Whether quote grounding or the judge's own reasoning did the rejecting | Judge | mismatched `grading-log.jsonl` | of rejected: `usable == false` vs `band == zero, usable == true` | No |
| Coverage separation | Whether the coverage threshold actually separates real quotes from invented ones | Judge | matched + mismatched `grading-log.jsonl` | compare `answer_citation.coverage` distributions | No |
| Negative-control labeling | Marks a run as a deliberate mismatch so it isn't later read as a catastrophic agent failure | Judge | — | nothing records this today | **Yes — harness** |

Notes:

- `usable == false` is a pass here, not a gap: no credit was awarded. The
  catch-mechanism split says whether grounding or the judge did the work.
- Coverage separation is how §11's uncalibrated coverage threshold gets
  calibrated. It cannot be set from positive examples alone.
- A whole-case swap tests only the floor, since nothing is on topic. A
  mixed corpus — a real answer file with some sections replaced by
  plausible-but-wrong content — yields both a false-positive and a
  true-positive rate from one run.

---

## 4. Judge consistency on true negatives

Mismatched run with `JUDGE_K=3` and `JUDGE_TEMPERATURE` above 0.

| Metric | Description | Target | Source | How computed | Requires updates |
|---|---|---|---|---|---|
| Negative-control stability | Whether the judge refuses bad answers consistently or only sometimes | Judge | mismatched `grading-log.jsonl`, K=3 | items where all 3 repeats agree on not-credited | No — `.env` only |
| Intermittent false credit | Whether the judge occasionally credits a wrong answer — the hardest failure to reproduce | Judge | mismatched `grading-log.jsonl`, K=3 | items credited in 1 or 2 of 3 repeats | No |

---

## 5. Gates

A run failing any gate reports **VOID**, not FAIL.

| Metric | Description | Target | Source | How computed | Requires updates |
|---|---|---|---|---|---|
| Grade completeness | Whether every question was graded the expected number of times | Run | `grading-log.jsonl` + `run.json` | `count == run.json rubric_entries × run.judge_config.k` | No |
| Input provenance fixed | Whether all grades in a run came from the same six inputs | Run | `grading-log.jsonl` | all six `run.hashes` identical across records | No |
| Trials analyzed | How many trials the report covers — a failed agent run is never graded, so it leaves no run directory to find | Run | run directories given | count of directories; the expected number lives in the procedure (§8) | reported, not computed |
| Run reached grading | Whether the run got as far as grading at all | Run | run directory | a `judge-log.jsonl` with no `grading-log.jsonl` is VOID, not a score of zero | No |
| Call failures | How many judge calls failed outright instead of returning a grade | Judge | `model-log.jsonl` | records whose `error` is not null | No |
| Truncation | Whether any judge reply was cut off at `max_tokens` and discarded | Judge | `judge-log.jsonl` | regex the `cut off at max_tokens` log line | **Yes — harness**, recommended |
| Grading exit status | Whether the grading command itself succeeded | Run | — | recorded nowhere; §8's check is unverifiable | **Yes — harness** |

---

## 6. Updates required

| # | Change | Kind | Unblocks |
|---|---|---|---|
| 1 | Tag the false-assertion zero bands, consistently | rubric | False assertions |
| 2 | Mark a run as an intentional negative control | harness | Negative-control labeling |
| 3 | Record the grading command's exit status | harness | Grading exit status |
| 4 | Add a structured truncation field | harness | Truncation |

Done on 2026-12-07, so no longer listed: each grading run writes its own
directory holding the grades, the model calls, the judge log, `run.json`
and a copy of the graded answer file; `run.json` records `rubric_entries`,
which is what grade completeness needed.

Log message strings are exempt from the no-magic-strings rule in
`CODING_STANDARDS.md`, so they are free to change. A metric must not depend
on one.

---

## 7. Ordering

Run §3 before reading any AUT metric. If the false credit rate is not 0,
the correctness and consistency numbers describe a judge that credits text
that is not there.

22 of the 28 metrics are computable from the artifacts as written today,
including all five in §3. One, Trials analyzed, is reported rather than
computed. One, Agent consistency, is TODO. The other four need the changes
in §6.

---

## 8. Output location

Each grading run creates its own directory,
`eval-harness/runs/run-{case}-{time}/`, holding five files:

| File | Holds |
|---|---|
| `run.json` | how the run was invoked: command, paths, time, rubric size |
| `QUESTION_ANSWERS.md` | a copy of the answers that were graded |
| `grading-log.jsonl` | the grades — what every metric above reads |
| `model-log.jsonl` | every prompt sent and raw reply received |
| `judge-log.jsonl` | the harness's own status log |

The grades also go to stdout, byte-identical to the log.

`src/eval_metrics/main.py` reads a set of these directories and prints one
report. It implements thirteen of the metrics above and marks the rest as
not built; see [the metrics utility](eval-metrics.md) for which, and why.

An existing directory is an error, not a reuse, so two runs can never
interleave their files.

All of it is answer-key material — the grades quote rubric conditions
verbatim and the directory name states the case — so keep it under the same
access control as the case's answers, and never where the agent under test
could read it (§10).
