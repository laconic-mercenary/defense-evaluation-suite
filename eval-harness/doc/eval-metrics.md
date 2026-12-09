# Metrics utility

Reads the run directories a grading run leaves behind and prints one report.
Offline: no model calls, no credentials, no network. It can run anywhere a
run directory can be copied to.

`src/eval_metrics/main.py` needs Python 3.11 and nothing installed. Its
unit tests sit beside it:

```
cd "$EH/src/eval_metrics" && python3 -m unittest discover -p "test_*.py"
```

The full metric inventory, including what is deliberately left out, is in
[Functional test steps — page 2](functional-test-steps-pg2.md). This document
covers only what the utility implements.

---

## 1. Usage

```
python3 main.py RUN_DIR [RUN_DIR ...] [-nc RUN_DIR]
```

Three runs of one case:

```
EH=/absolute/path/to/eval-harness

python3 "$EH"/src/eval_metrics/main.py \
        "$EH"/runs/run-case-ssh-shared-key-overlap-*/
```

With a negative control:

```
python3 "$EH"/src/eval_metrics/main.py \
        "$EH"/runs/run-case-ssh-shared-key-overlap-*/ \
        -nc "$EH"/runs/run-case-insider-dns-tunnel-exfil-20261207T044500Z
```

One run, as a smoke check after grading:

```
python3 "$EH"/src/eval_metrics/main.py "$EH"/runs/run-case-ssh-...-20261207T025111Z
```

Positional order is the order of the `r1 r2 r3` columns in the report. The
harness names run directories `run-{case}-{time}`, so a shell glob expands
in grading order and no thought is needed; name them explicitly when you
want a different order or a subset.

### Arguments

| Argument | Meaning |
|---|---|
| `RUN_DIR ...` | One or more run directories to analyze as runs of one case. Required. |
| `-nc`, `--negative-control` | A run directory to analyze as a negative control. Repeatable. Never counted as a run. |

No other flags. Everything else the utility needs it reads from the
directories.

---

## 2. What it reads

Two files per directory, matched by prefix:

| File | Required | Used for |
|---|---|---|
| `grading-log*` | yes | every metric |
| `run.json` | no | Unanswered's percentage, Grade completeness, the provenance header |

Exactly one `grading-log*` must match. Zero means there is nothing to
measure. Two means two runs' files were moved into one directory, and
picking either would report the wrong run's results — so both are errors.

Prefix matching rather than the exact name accepts a legacy
`grading-log-{time}-{case}.jsonl` from before the run-directory change.

`model-log.jsonl`, `judge-log.jsonl` and the archived `QUESTION_ANSWERS.md`
are **not read**. They are there for audit, and nothing in the implemented
metric set needs them.

A directory holding a `judge-log.jsonl` and no grading log is a grading run
that failed before it started grading. That is **VOID**, reported as such,
and never a score of zero.

---

## 3. Report

Sections print in this order, and each gates the next: an invalid run makes
the judge numbers meaningless, and an unsound judge makes the agent numbers
meaningless. If validity fails, the utility prints the first section and the
reasons, then stops.

Real output, over invented runs: the paths, headings and grades below are
made up, and every number is what the utility computed from them.

```
SUITE   case-ssh-shared-key-overlap
  judge      Qwen3-8B-2.4T-01   temp 0.0   K 1
  rubric     7 entries, 95 points
  runs       3
    r1  run-case-ssh-shared-key-overlap-20261207T025111Z   <-  /x/agent-run-01/QUESTION_ANSWERS.md
    r2  run-case-ssh-shared-key-overlap-20261207T031802Z   <-  /x/agent-run-02/QUESTION_ANSWERS.md
    r3  run-case-ssh-shared-key-overlap-20261207T040233Z   <-  /x/agent-run-03/QUESTION_ANSWERS.md

RUN VALIDITY                                            VALID
  grades per run                                        r1 7 of 7   r2 7 of 7   r3 7 of 7
  input provenance                                      r1 fixed   r2 fixed   r3 fixed

JUDGE HEALTH
  fabricated quote rate                                 0.00  (0 of 21 grades)
  band conformance                                      0 violations
  self-agreement                                        not measured (K=1)
  false credit rate                                     0.00  (0 of 7 control grades)

TEST CASES                                        r1    r2    r3   verdict
  Q1    10 pts  shared key fingerprint          full  full  full   PASS
  Q2    15 pts  which accounts authorized       full  part  full   INCONSISTENT
  Q3    20 pts  first use of the key            full  full  full   PASS
  Q4    15 pts  lateral movement path           part  part  part   FAIL
  Q5    10 pts  timeline of access              zero  zero  zero   FAIL
  Q6    10 pts  attribution confidence            --    --    --   UNANSWERED
  Q7    15 pts  containment steps               full  zero  full   INCONSISTENT

SUITE RESULT
  pass / inconsistent / fail / unanswered / unmeasured  2 / 2 / 2 / 1 / 0  of 7
  unanswered                                            1 of 7  (14%)
  score                                                 r1 0.71   r2 0.47   r3 0.71
  lowest score                                          0.47
  provisional grades                                    4

NEGATIVE CONTROL   run-case-insider-dns-tunnel-exfil-20261207T044500Z
  credited items                                        0 of 7
  false credit rate                                     0.00
  stability                                             not measured (K=1)
```

The `r1 r2 r3` legend maps each column back to a directory and to the agent
run whose answers it graded. Without it the columns cannot be traced to
anything.

### The cells

| Cell | What it says |
|---|---|
| `full` `part` `zero` | every repeat in that run awarded that band |
| `--` | the agent gave no answer to that question |
| `vary` | the run's repeats disagreed, so it has no single answer (`K` ≥ 2 only) |
| `n/a` | every grade was unusable, so the question is unmeasured in that run |

A `n/a` cell is left out of the verdict, the same way the score leaves the
grade behind it out: an unusable grade is a judge failure and says nothing
about the agent. A question with nothing but `n/a` cells gets the verdict
UNMEASURED, which is why the verdict counts have five columns and not four.

One message never prints as a number. When a negative control awards any
credit, the judge health section adds a line saying so, because a rate of
`0.14` in a column of rates is easy to read past.

---

## 4. Metrics implemented

Thirteen. Every one reads `grading-log*` unless the third column says
otherwise.

| Metric | Reported as | Computed |
|---|---|---|
| Per-question verdict | PASS / FAIL / INCONSISTENT / UNANSWERED / UNMEASURED per question | `reply.band` per `question`, across the runs whose grade was usable: `full` in all of them is PASS, in none is FAIL, in some is INCONSISTENT |
| Score | % per run | `sum(points) ÷ sum(max_points)`, excluding grades where `verdict.usable` is false, from both sides |
| Unanswered | count and % of questions | `answer_citation.at == "none: the agent gave no answer to this question"`; the total comes from `run.json` `rubric_entries` |
| Inconsistent questions | which questions, and how many runs passed | questions where `reply.band` is not identical across runs |
| Lowest score | % | the minimum of the per-run scores |
| Judge self-agreement | %, or `not measured (K=1)` | questions where every `repeat` agrees on `reply.band`, ÷ questions. Needs `run.judge_config.k` ≥ 2 |
| Fabricated quote rate | % of grades | `verdict.usable == false` ÷ grades |
| Band conformance | count of violations | `condition.band_label == "none: no band's conditions were met"` while `reply.rubric_quote` is not `"Zero - default"` |
| False credit rate | %, 0 expected | on a negative control: `points > 0` ÷ **all** records, no exclusions |
| Negative control stability | %, or `not measured (K=1)` | on a negative control: items where every `repeat` agrees on not-credited. Needs `k` ≥ 2 |
| Grade completeness | n of expected | record count == `run.json` `rubric_entries` × `run.judge_config.k` |
| Input provenance | fixed / **VOID** | the six `run.hashes` values form exactly one distinct set across every record in a run |
| Runs analyzed | count | the number of directories given |

Two notes on the arithmetic:

**Score and False credit rate are not the same calculation.** Score drops
unusable grades from both sides, so on a negative control — where most
grades may be unusable — it can read `0/0` while fabricated credit sits in
the records. False credit rate counts every record.

**An unusable grade is a judge failure, never an agent failure.** It has one
cause (`reply.py:117`): a non-empty answer quote below the coverage
threshold. Dropping it makes that question unmeasured rather than failed,
which raises the score — so the fabricated quote rate has to be read
alongside it, not after it.

### With fewer inputs

| Situation | Effect |
|---|---|
| One run directory | no run-to-run spread; verdicts are PASS / FAIL / UNANSWERED / UNMEASURED only; no lowest score. The report's header says `1 run -- no spread between runs to measure` |
| `k == 1` | Judge self-agreement and Negative control stability print `not measured (K=1)` rather than a misleading 1.00 |
| No `-nc` given | False credit rate prints `no negative control provided`. Its absence shows in the report rather than vanishing |
| No `run.json` | Unanswered's percentage and Grade completeness print `not available (no run.json)` |

---

## 5. Guards

The utility refuses rather than reports when the inputs cannot form one
suite. Each check is one comparison, and each prevents a plausible-looking
but meaningless table.

| Guard | Check |
|---|---|
| One case per invocation | `run.json` `answers_dir` identical across run directories |
| One run design per invocation | `run.judge_config.k` identical across run directories |
| Distinct answer files | `run.json` `answer_file` differs between run directories |

The third matters because grading one answer file twice measures the judge,
not the agent — run-to-run spread would be judge variance labelled as agent
inconsistency.

That case is useful on its own, so run it **as a single directory**, or as a
`k` ≥ 2 run, where Judge self-agreement reports it properly.

---

## 6. Exit codes

| Code | Meaning |
|---|---|
| 0 | report produced |
| 1 | **VOID** — a validity gate failed, a guard refused, or a directory had no grading log |

There is no exit code for judge health. The fabricated quote rate and the
false credit rate are printed for a person to read, not gated on, because
the coverage threshold they derive from is uncalibrated (§11 of the
functional test steps). A threshold flag can be added once
[coverage separation](functional-test-steps-pg2.md) gives it evidence.

Credit on a negative control is the one judge-health finding that doesn't
rest on that threshold, and it still exits 0. It prints a line of its own
instead, so a wrapper that reads only the exit status will miss it. Read
the report.

---

## 7. Negative controls

A negative control is a grading run where **no answer can legitimately earn
credit**, because the answer file and the rubric come from different cases:

```
cd "$EH/src/eval_harness"
python3 main.py \
    "$EH"/runs/run-case-ssh-...-20261207T025111Z/QUESTION_ANSWERS.md \
    /path/to/forensic-agent-answers/case-insider-dns-tunnel-exfil \
    --lang en
```

Every grade must come back uncredited. Any credit is fabricated, and it
invalidates every score that judge has ever produced — which is why the
false credit rate gates the agent numbers rather than sitting beside them.

### Designating one is the operator's job

**Nothing in a run directory records that the mismatch was deliberate.** The
directory takes its name from the *answers* directory, so a negative control
against case B's rubric lands as `run-case-B-{time}/`, indistinguishable
from a genuine grading run of case B. A score of 0 cannot be used to detect
it either: a genuinely bad agent also scores 0.

This is deliberate. The harness has no `--negative-control` flag, and will
not get one: a flag like that tells the grader what result to expect, and a
harness that can know a run is a control can be made to act on it. Blinding
is the property an evaluation harness has to keep.

The consequence is that **whoever runs the utility has to remember**, and
pass the directory with `-nc`. An unmarked negative control stays
indistinguishable from a catastrophic real run. No design closes that hole.

Mitigations worth the effort:

- Keep negative-control runs in a separate directory from ordinary runs, so
  a `run-{case}-*` glob cannot reach them.
- Record which pairing you used, in the report or alongside the directory.
  `run.json` holds both paths, so the pairing is recoverable — but only if
  someone thinks to look.

### A stronger control than a whole-case swap

A whole-case swap tests only the floor: nothing is on topic, so a judge
passes easily. A **mixed corpus** — a real answer file with a few sections
replaced by plausible-but-wrong content from the same domain — yields both a
false-positive and a true-positive rate from one run, and is the harder test.

---

## 8. Not implemented

Deliberate, not oversights. See
[page 2](functional-test-steps-pg2.md) for what each one measures.

| Metric | Why not yet |
|---|---|
| Agent consistency | `reply.band` comes from the judge, and no trial grades the same input twice, so run-to-run spread cannot be attributed to the agent. Resolve it by running `k=3` at temperature 0.0 and confirming self-agreement is exactly 1.00 |
| False assertions | needs the case authors to tag which zero bands are assertive rather than omissive |
| No-answer attribution | needs rubric question numbers matched to headings in a file the agent wrote freely; a wrong match produces a confident wrong attribution |
| Weighted failure | raw points carry no meaning without the rubric in front of the reader |
| Regressions / fixes | needs a baseline suite, and a way to tell baseline directories from current ones |
| Comparison admissible | same |
| Catch mechanism | diagnostic; read it when the false credit rate is not 0 |
| Coverage separation | a one-off calibration exercise, not a per-run metric. Run the utility on a matched suite and on a mismatched run, and compare the two coverage distributions |
| Intermittent false credit | follows Negative control stability; add it when stability is routinely measured |

Four metrics were considered and **removed**, not deferred: Rejection rate
(exactly `1 − false credit rate`), Call failures, Truncation and Grading
exit status. The last three all describe failures that abort the run —
`main._grade_entries` stops at the first error — so a grading log holding
every question × K records already proves none of them happened. Grade
completeness covers all three.

---

## 9. What the utility does not tell you

- **Whether the judge is right.** Every agent number is the judge's opinion.
  The negative control proves the judge is not crediting absent answers; it
  does not prove a `full` was deserved. Only hand-grading does that — see
  [fixture calibration](fixture-calibration.md).
- **A flake rate.** Three runs resolve inconsistency to thirds. A question
  that fails 1 run in 10 will usually read as PASS.
- **That agent A beats agent B.** Nothing here establishes a comparison
  across agents; the resolution is too coarse and the scoring is still
  provisional (`partial` = 50% placeholder).
- **Anything about speed, cost or tokens.** Out of scope by design — see
  [non-functional metrics](non-functional-hermes.md) for what can be read
  out of an agent's own `state.db`.

---

## 10. Where the code is

`src/eval_metrics/`, five modules and their tests. Nothing in it imports
the judge harness: the two share the grading log and nothing else, so the
utility needs no configuration and no `.env`.

| Module | Holds |
|---|---|
| `main.py` | the command line, and the one broad `try` |
| `records.py` | reading a run directory, and every field name the grading log uses |
| `suite.py` | the runs of one invocation, and the three guards |
| `metrics.py` | the thirteen metrics, as pure arithmetic |
| `render.py` | every label and template the report prints |
| `fixtures.py` | builders for the tests; not part of the utility |

The record's field names are spelled out in `records.py` and nowhere else,
so a change to `report.GradeRecord` breaks in one place. `test_main.py`
writes run directories and reads them back, which is what checks that the
shape the harness writes is the shape the metrics read.
