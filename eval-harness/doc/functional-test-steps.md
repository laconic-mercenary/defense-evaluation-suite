# Functional test steps

The procedure for measuring correctness in this suite, written to be run by
a QA engineer and read by an auditor. Everything needed to run it, and
everything needed to judge what its results are worth, is in this document.

The deliverable is **one report, printed by the metrics utility** (§7), plus
the short run record you fill in by hand (§8).

| Also | |
|---|---|
| [Metrics inventory](functional-test-steps-pg2.md) | every metric, including the ones not built yet |
| [Metrics utility](eval-metrics.md) | the report's own documentation, with a sample |
| [This machine's version](functional-test-steps-local.md) | the same sequence with our container and our paths filled in |

---

## 1. Purpose

This procedure measures **correctness**: whether an agent answers a
forensic case's questions correctly, graded against that case's rubric.

The exam assumes nothing about how the agent is built or run. A case is a
directory of evidence and questions; anything that can read it and write
its answers to `QUESTION_ANSWERS.md` has sat the exam.

Grading those answers is a separate step, and this project ships a judge
harness for it: a second model that grades one `QUESTION_ANSWERS.md`
against the case's rubric. The judge is a model too, so the procedure
measures it in the same pass — a negative control and the judge's own
health numbers sit in the same report as the agent's score, because an
unsound judge makes every agent number in it meaningless.

**Not measured:** speed, cost, token consumption, tool-call counts.

---

## 2. Terms

| Term | Meaning |
|---|---|
| **Agent under test (AUT)** | The assistant being measured. It reads a case's evidence and writes its answers to `QUESTION_ANSWERS.md`. |
| **Judge** | A separate model, driven by the judge harness, that grades one `QUESTION_ANSWERS.md` against the case's rubric. The judge never investigates; it only grades. |
| **Case** | One forensic scenario. It has two directories, kept apart: an **exam directory** of evidence and task instructions that the AUT reads, and an **answers directory** holding the rubric and briefing that only the judge reads. |
| **Rubric** | The case's `grading_schema.md`. One entry per question, stating what earns each band. The rubric is the only authority on what earns credit. |
| **Band** | The grade a question receives: `full`, `partial` or `zero`. Only the judge model picks the band; all arithmetic is done by code. |
| **Grade** | One band awarded to one question, with its rationale, the rubric condition it was graded against, and a quote of the answer text it relied on. |
| **Repeat (`JUDGE_K`)** | How many times the judge grades each question within one invocation. Repeats are never averaged: each is recorded separately, and all of them grade the same answer file against the same rubric with the same settings, so the only thing that can differ between them is what the model returned. |
| **Run** | One invocation of either the AUT (producing one answer file) or the judge (producing one set of grades). |
| **Record** | One grade as written to `grading-log.jsonl`: one JSON object per line. These are the data the metrics are computed from. |
| **Verdict** (`usable` / `unusable`) | Whether a grade may be counted. A grade is **unusable** when the judge's supporting quote is not from the answer file — the judge invented it. Unusable grades are recorded and excluded from scores. |
| **Negative control** | A deliberate mismatch: one case's answer file graded against another case's rubric. Nothing in it can legitimately earn credit, so any credit it awards is the judge crediting text that is not there. |

---

## 3. Before you start

- [ ] The exam directory and the answers directory are separated, and the
      AUT cannot read the answers directory. This document assumes that
      separation is already enforced (file permissions, mount options, or
      an equivalent mechanism) and does not re-establish it.
- [ ] A model endpoint is reachable for the judge, and for the AUT.
- [ ] Python 3.11 or later. Nothing to install: the harness and the metrics
      utility both run on the standard library.
- [ ] You can write to `eval-harness/runs/`, and to wherever each agent
      run's answers are kept.

Set one variable and use it throughout, so no command depends on which
directory you are standing in:

```
EH=/absolute/path/to/eval-harness
```

**One configuration file belongs to this test:** `$EH/.env`, which
configures the judge. It is gitignored and may hold credentials: never
commit it, and never copy its secret values into a report.

How the agent under test is configured and deployed is outside this
document — it may be a container, an installed harness or something else
entirely. Record whatever that configuration was in the run record, and
keep it unchanged across all three agent runs.

---

## 4. Judge configuration

Create `$EH/.env` with the following. Set it **before** the first grading
command and do not edit it again until grading is finished.

| Variable | What it is | Set to |
|---|---|---|
| `JUDGE_MODEL_NAME` | The judge model as the inference server names it. Letters, digits and `_ - . / :` only. | your judge model |
| `JUDGE_PROVIDER_URL` | The model server's base URL. Must be `http` or `https` with a host. | e.g. `http://10.0.0.5:8000/v1` |
| `JUDGE_MODEL_VERSION` | A version string identifying the model build. Recorded in every grade, so a report can be tied to a specific judge. | your version string |
| `JUDGE_K` | How many times each question is graded per invocation. Integer 1–3. | **`1`** |
| `JUDGE_MAX_TOKENS` | Cap on tokens the judge may write per reply. Integer 256–32768. A plain reply takes roughly 400; a reasoning model's hidden thinking usually counts toward this cap too, so raise it for those. A truncated reply fails with a clear message. | `2048`, higher for a reasoning model |
| `JUDGE_TEMPERATURE` | Sampling temperature, 0.0–1.0. | **`0.0`** |
| `JUDGE_HTTP_HEADERS` | Extra headers sent with every model call, as `Name=value; Name=value`. Include any appropriate authorization keys here. At least one header is required. | your authorization header |

**Why one repeat here.** At temperature 0.0 the judge decodes greedily, and
every repeat within one invocation receives a byte-identical prompt.
Repeats would therefore return near-identical grades, costing three times
the model calls for no extra information. Measuring judge variability is
the judge run's job (§9), where the temperature is raised deliberately.

**`JUDGE_K` and `JUDGE_TEMPERATURE` can be set per command instead.**
`-k N` and `-t F` — long forms `--judge-k` and `--judge-temperature` —
override those two variables for one invocation, so switching between an
exam run and a judge run needs no edit to `.env` part way through. The
command line beats the environment, which beats `.env`; whichever value is
used is validated the same way, lands on every grade's `judge_config`, and
is recorded in the run's `command`. No other setting has a flag: the rest
describe the deployment, not the test.

---

## 5. The sequence

Case paths used below:

```
EXAM=/path/to/forensic-agent-tests/cases/<case>              # the AUT reads this
ANSWERS=/path/to/forensic-agent-answers/case-<case>          # only the judge reads this
OTHER=/path/to/forensic-agent-answers/case-<a-different-case> # for the negative control
```

### 5.1 Run the agent three times

Start the AUT against `$EXAM`, three times. **How you start it is outside
this document.** Whatever the method, the three runs must use the same
agent, configured the same way, on the same host, with nothing changed in
between.

Each run produces one `QUESTION_ANSWERS.md`. Keep the three apart so they
can never be mixed up, and capture their paths:

```
A1=<the first run's QUESTION_ANSWERS.md>
A2=<the second>
A3=<the third>

ls -l "$A1" "$A2" "$A3"
```

An empty or missing file is a **failed agent run**: record it, do not grade
it, and do not substitute another. Three attempts yielding two answer files
is a two-run test, and the run record must say so.

### 5.2 Freeze a copy of the answer files

```
FROZEN=/some/stable/dir && mkdir -p "$FROZEN"
cp "$A1" "$FROZEN/answers1.md"
cp "$A2" "$FROZEN/answers2.md"
cp "$A3" "$FROZEN/answers3.md"
chmod -w "$FROZEN"/*.md
```

Not busywork. These files are the fixed instrument for the negative control
and for every future judge run: once frozen, any judge change can be
measured against the same text at no further agent cost.

### 5.3 Negative control first

One case's answers against another case's rubric. Nothing in it can
legitimately earn credit, so this is the soundness check — run it before
you read a single agent number.

```
cd "$EH/src/eval_harness"
python3 main.py "$FROZEN/answers1.md" "$OTHER" --lang en
```

Nothing in the harness is told this run is a control. That designation
belongs to the reader and is applied in §7 with `-nc`, so no flag can ever
tell the harness what result to expect.

### 5.4 Grade the three answer files, in order

```
cd "$EH/src/eval_harness"
python3 main.py "$A1" "$ANSWERS" --lang en
python3 main.py "$A2" "$ANSWERS" --lang en
python3 main.py "$A3" "$ANSWERS" --lang en
```

Run it from `$EH/src/eval_harness` — the harness expects to be invoked from
that directory. Omit `--lang en` for Japanese messages; English is not the
default.

Each invocation creates its own directory, `$EH/runs/run-<case>-<time>/`,
and logs the path. Nothing to move and nothing to redirect: the grades, the
model calls, the judge's log, `run.json` and a copy of the answer file that
was graded all land there. The grades also go to standard output,
byte-identical to the log.

Grade them in order. The directories are named for the time they were
graded, so a `run-<case>-*` glob then lists them as trials 1, 2, 3.

A directory that already exists is an error, not a reuse — the harness
stops rather than mix two runs' files together.

---

## 6. Confirm each run directory is whole

```
for d in "$EH"/runs/run-<case>-*; do echo "== $d"; ls "$d"; done
```

Five files expected per run:

| File | Holds |
|---|---|
| `run.json` | how the run was invoked: command, paths, time, rubric size |
| `QUESTION_ANSWERS.md` | a copy of the answers that were graded |
| `grading-log.jsonl` | the grades — and verbatim rubric conditions |
| `model-log.jsonl` | every prompt sent to the judge — rubric entries and the briefing in full |
| `judge-log.jsonl` | the judge's own run log: config, hashes, status, warnings |

Nothing else needs checking by hand. That each run graded a different
answer file, that all three used the same judge and the same six inputs,
and that every question was graded the expected number of times are all
checked by the utility in §7, which refuses the set or reports **VOID**
rather than measure runs that cannot be compared.

---

## 7. The report — the output

One command. This is the test's result.

```
python3 "$EH"/src/eval_metrics/main.py <RUN1> <RUN2> <RUN3> -nc <CONTROL>
```

`<RUN1..3>` are the three directories from §5.4 — positional order is the
order of the report's `r1 r2 r3` columns, so a glob in grading order needs
no thought. `<CONTROL>` is the directory from §5.3; `-nc` is repeatable and
a control is never counted as a run. No other flags: everything else the
utility reads from the directories themselves. It is offline — no model
calls, no credentials, no network — so it can be run anywhere a run
directory can be copied to.

The report goes to standard output; every message goes to standard error.
Redirect the first into the run record and you have the deliverable:

```
python3 "$EH"/src/eval_metrics/main.py <RUN1> <RUN2> <RUN3> -nc <CONTROL> > report.txt
```

### What it prints

Sections print in this order, and each gates the next. A sample of the real
output is in [the metrics utility](eval-metrics.md) §3.

| Section | What it gives you |
|---|---|
| `SUITE` | case, judge model and version, temperature, `K`, rubric size, and the `r1 r2 r3` legend mapping each column to a directory and to the agent run it graded |
| `RUN VALIDITY` | `VALID` or `VOID`: grades per run against the expected count, and whether each run's six input hashes stayed fixed |
| `JUDGE HEALTH` | fabricated quote rate, band conformance violations, judge self-agreement, false credit rate |
| `TEST CASES` | the per-question table: one cell per run, one verdict per question |
| `SUITE RESULT` | the five verdict counts, unanswered, score per run, lowest score, provisional grades |
| `NEGATIVE CONTROL` | per control: credited items, false credit rate, stability |

### Exit status

| Status | Meaning |
|---|---|
| `0` | the report printed |
| `1` | **VOID** — a run cannot be measured, or the directories given cannot be read or compared as one suite. The reason is printed above the exit |

A VOID report stops after `RUN VALIDITY`: nothing below it would mean
anything. Fix the cause and re-grade — there is no partial credit.

### Reading it, in this order

1. **`RUN VALIDITY`.** `VOID` means the rest is not printed. Either grades
   are missing, or the inputs changed under a run.
2. **`false credit rate`.** If the control awarded any credit, a line saying
   so prints under `JUDGE HEALTH`, and **every score in the report is in
   doubt** — the judge credited text that was not there. This still exits
   `0` by design, so a wrapper reading only the exit status will miss it;
   read the line.
3. **`TEST CASES`.** The primary result. `vary` across the columns is a
   question the agent is guessing at. `n/a` is a grade the judge fabricated
   a quote for, and a question with nothing else reads `UNMEASURED`, never
   `FAIL`.
4. **`SUITE RESULT`.** The five verdict counts sum to the question total.
   Read `lowest score`, not an average: in a real incident an analyst gets
   one attempt, not the best of three. The percentage stays secondary to
   the table while `provisional grades` is non-zero — `partial` is still a
   50% placeholder (§11).

---

## 8. The run record

The utility knows the grades. It does not know who ran the test, on what
build, or what went wrong. Fill this in and keep it with the report.

```
FUNCTIONAL TEST RECORD
date               :
engineer           :
case               :
agent build        :
agent configuration:
agent runs         : 3        failed runs:
harness revision   :          (git commit of eval-harness)
artifacts          : <the three run directories, and the control's>

attached           : report.txt   (the metrics utility's output, verbatim)

LIMITATIONS (copy the ones that apply, from §11)

ANOMALIES
```

Record the judge's configuration values if you wish — they are already in
the report's `SUITE` header — but **never the value of
`JUDGE_HTTP_HEADERS`**: it holds credentials. Header names are fine; values
are not, not even redacted.

### Done when

- [ ] three run directories exist, each with its five files
- [ ] a negative control run directory exists
- [ ] no grading command exited non-zero
- [ ] the metrics utility printed a report and exited `0`
- [ ] the false credit rate is `0.00`
- [ ] the run record is filled in, with its limitations and the report attached

---

## 9. Judge run — measuring the judge

Optional, and about the judge rather than the agent. Run it before trusting
a judge you have not measured, and again after changing its model, settings
or prompts.

The frozen answer files from §5.2 are the fixed yardstick: identical text
graded twice should produce identical grades, and a quote the judge offers
as support should be findable in the file it claims to quote. Where that
doesn't hold, the judge is the cause, because nothing else moved.

Two settings change, both on the command line so §4's `.env` stays
untouched:

| Setting | Set to | Why |
|---|---|---|
| `-k` | **`3`** | three grades per question, so repeat agreement can be measured |
| `-t` | **above 0.0**, e.g. `0.3` | at 0.0 the judge is near-deterministic and repeat agreement measures nothing but the inference server |

```
cd "$EH/src/eval_harness"
python3 main.py "$FROZEN/answers1.md" "$ANSWERS" -k 3 -t 0.3 --lang en
python3 main.py "$FROZEN/answers2.md" "$ANSWERS" -k 3 -t 0.3 --lang en
python3 main.py "$FROZEN/answers3.md" "$ANSWERS" -k 3 -t 0.3 --lang en
```

**Change exactly one judge variable per run** relative to your baseline and
name it in the run record. To compare two judge models, change only
`JUDGE_MODEL_NAME` and `JUDGE_MODEL_VERSION`, holding temperature and
repeats as they were. Changing two at once makes the result impossible to
attribute.

Report these directories as their own suite — **not** mixed into §7's
positionals, since a different `K` and temperature is a different judge.
`self-agreement` and `stability` then carry a number instead of
`not measured (K=1)`, and the per-question cells can read `vary`.

Do not generate new agent runs for this test. If the answer files change
while the judge changes too, nothing in the result can be attributed to
either.

---

## 10. Traceability and what to keep

**Every grade is self-describing.** Each record in `grading-log.jsonl`
carries the judge's model name and version, temperature, repeats and token
cap; SHA-256 hashes of the answer file, rubric, briefing, grader
instructions and both prompt templates; the reading-rules version; and a
run identifier. A report can therefore be checked against the exact inputs
that produced it, and the utility uses those same fields to prove that two
runs used the same judge — if they differ, it refuses the comparison rather
than print a number built on it.

**Keep, per run:** all five files from §6, plus the report and the run
record.

**All of it is answer-key material**, not only the model log. The grade
records quote rubric conditions verbatim, and even the log filenames
contain the case name. Store the whole run directory with the case's
answers, under the same access control. `$EH/runs/`, where the harness
writes every run directory, is gitignored; wherever an agent run's own
output lands, make sure it is not committed either, and **never attach any
of it to something the agent under test could read.**

---

## 11. Known limitations

Declared so that a reader can judge what these results are worth. Copy the
applicable items into the run record.

**Scores are provisional.** A `partial` band is currently scored as half
the question's points, a placeholder pending per-case values from the case
authors. Every affected grade is flagged `provisional` in the records, and
the report states how many. Until those values are set, **the per-question
table is the primary result and the percentage score is secondary.**

**Three runs give thirds.** A per-question result resolves only to 0/3,
1/3, 2/3 or 3/3. Do not read 2/3 as 67%. Three runs support a reported
range for one agent; they do not support a claim that one agent is better
than another, which needs more questions and more cases rather than more
repeats.

**This procedure does not measure whether the judge is correct.** Repeat
agreement measures consistency only. A judge that misreads a rubric the
same way every time scores perfectly here. Establishing correctness
requires grading answer files whose correct bands were decided by hand
beforehand, which is a separate procedure.

**Only the answers are graded, not the work behind them.** The rubric
grades what the agent wrote. An agent that reached a correct answer by
luck, or by an unsound investigation, scores the same as one that reasoned
correctly.

**The usable/unusable threshold is not yet calibrated.** The coverage level
below which a grade is discarded is currently a reasoned estimate, not a
measured value. Every grade records the coverage it was judged on, so the
threshold can be set from real data later and past grades re-classified
without re-grading. Until then, a fabricated quote rate is approximate in
both directions.

**Judge repeat agreement is uninformative at temperature 0.0.** §4 sets 0.0
deliberately and the report therefore says `not measured (K=1)`. Note also
that a greedily-decoded model is not guaranteed bitwise reproducible:
server-side batching can change results under load. Confirming that for a
given endpoint is worth doing once, as a judge run.

**No aggregation rule is defined for more than one repeat.** The harness
emits every repeat's grade and combines none of them. The utility reads
them as an agreement count, and shows `vary` where they disagree. Any
future summary that reduces several repeats to one grade must state its
rule, including how it breaks a three-way tie.

**The harness revision is not recorded in the grades.** The records
identify the judge model, the prompts and the rubric by hash, but not the
version of the harness code itself. Record it by hand in the run record
until it is captured automatically.

**A failed agent run is not a zero.** If an agent run produces no answer
file, it is excluded and noted, not scored as zero. Three attempted runs
yielding two answer files is a two-run test, and the record must say so.

**Nine of the defined metrics are not built, and four need changes
elsewhere.** The report prints thirteen. What is missing, and why, is in
[page 2](functional-test-steps-pg2.md) — including agent consistency, which
cannot be soundly measured with the current design.
