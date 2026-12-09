# Functional test steps — this machine

The concrete sequence as run here: this repo's paths, the Hermes/Qwen
container, one case, start to report. The generic procedure — the one an
outside QA engineer or auditor reads, with no assumption about how the
agent is deployed — is [functional-test-steps.md](functional-test-steps.md).
Metric definitions are in
[page 2](functional-test-steps-pg2.md); the report's own documentation is in
[the metrics utility](eval-metrics.md).

Case `ssh-shared-key-overlap` throughout; swap the slug and the two case
paths for any other. Commands are copy-pasteable in order.

---

## 0. Paths, set once

```bash
EH=/home/mlcs/Documents/github/defense-evaluation-suite/eval-harness
REPO=/home/mlcs/Documents/github/defense-evaluation-suite
CASE=ssh-shared-key-overlap

EXAM="$REPO/forensic-agent-tests/cases/$CASE"             # the AUT reads this
ANSWERS="$REPO/forensic-agent-answers/case-$CASE"         # only the judge reads this
```

Pre-flight: Python 3.11+, a reachable model endpoint, write access to
`$EH/runs/`, and the exam/answers separation already enforced — this
procedure assumes it, it does not create it.

```bash
python3 --version && ls -d "$EXAM" "$ANSWERS"
```

---

## 1. Configure the agent container

`docker/run-case.sh` needs a Hermes clone and its own `.env` beside the
script. Hermes's own config (`config.yaml`, provider, model) lives in a
directory you prepared with `hermes setup` / `hermes model` — the script
deliberately knows nothing about that schema.

```bash
cd "$EH/docker"
cp .env.example .env && "${EDITOR:-vi}" .env     # HERMES_SRC_DIR, HERMES_CONFIG_DIR, dashboard auth
export AGENT_ID=hermes-qwen3-8b                  # labels this build's runs
```

---

## 2. Three agent runs, nothing changed in between

```bash
cd "$EH/docker"
./run-case.sh "$CASE"     # run 1
./run-case.sh "$CASE"     # run 2
./run-case.sh "$CASE"     # run 3
```

Attached and interactive by design — you watch each one. Each prints its
output directory at the end:

```
$EH/runs/<case-slug>/testrun_<agent-id>_<case-slug>_<unix-ts>/
```

Capture the three answer files:

```bash
ls -1dt "$EH/runs/$CASE"/testrun_* | head -3     # newest first
A1=<the first run's QUESTION_ANSWERS.md>
A2=<the second>
A3=<the third>
ls -l "$A1" "$A2" "$A3"
```

An empty or missing file is a **failed agent run**: record it, don't grade
it, don't substitute another. Three attempts yielding two files is a
two-run test and the report must say so.

---

## 3. Freeze a copy of the answer files

```bash
FROZEN=$EH/runs/frozen-$CASE && mkdir -p "$FROZEN"
cp "$A1" "$FROZEN/answers1.md"; cp "$A2" "$FROZEN/answers2.md"; cp "$A3" "$FROZEN/answers3.md"
chmod -w "$FROZEN"/*.md
```

Not busywork — these become the judge run's fixed instrument and a
reusable baseline for every future judge change, at no further agent cost.

---

## 4. Configure the judge

```bash
"${EDITOR:-vi}" "$EH/.env"
```

```
JUDGE_MODEL_NAME=<as the inference server names it>
JUDGE_PROVIDER_URL=http://10.0.0.5:8000/v1
JUDGE_MODEL_VERSION=<your version string>
JUDGE_K=1
JUDGE_MAX_TOKENS=2048
JUDGE_TEMPERATURE=0.0
JUDGE_HTTP_HEADERS=Authorization=Bearer <key>
```

`K=1` and `temp 0.0` because at greedy decoding every repeat gets a
byte-identical prompt — three times the calls for no information. Do not
touch this file again until step 7 is done. It is gitignored, holds
credentials, and `JUDGE_HTTP_HEADERS`' **value never goes in a report**,
not even redacted.

---

## 5. Negative control first

Case A's answers against case B's rubric. No item can legitimately earn
credit, so this is the soundness check — run it before you read a single
agent number.

```bash
cd "$EH/src/eval_harness"
python3 main.py "$FROZEN/answers1.md" \
        "$REPO/forensic-agent-answers/case-insider-dns-tunnel-exfil" --lang en
```

Nothing in the harness is told this run is a control — that designation
belongs to the reader, and is applied at step 9 with `-nc`.

---

## 6. Grade the three runs, in order

```bash
cd "$EH/src/eval_harness"
python3 main.py "$A1" "$ANSWERS" --lang en
python3 main.py "$A2" "$ANSWERS" --lang en
python3 main.py "$A3" "$ANSWERS" --lang en
```

Run from that directory — the harness expects it. Omit `--lang en` for
Japanese; English is not the default. Each invocation creates
`$EH/runs/run-case-$CASE-<time>/` and logs the path; an existing directory
is an error, not a reuse. Grades also go to stdout, byte-identical to the
log.

```bash
ls -1d "$EH/runs/run-case-$CASE-"*     # trials 1, 2, 3 in grading order
```

---

## 7. Optional — judge run (`K=3`, temperature raised)

Measures the judge, not the agent. Flags only, so step 4's `.env` stays
untouched:

```bash
cd "$EH/src/eval_harness"
python3 main.py "$FROZEN/answers1.md" "$ANSWERS" -k 3 -t 0.3 --lang en
python3 main.py "$FROZEN/answers2.md" "$ANSWERS" -k 3 -t 0.3 --lang en
python3 main.py "$FROZEN/answers3.md" "$ANSWERS" -k 3 -t 0.3 --lang en
```

Change **exactly one** judge variable per run relative to your baseline and
name it in the report. These runs are *not* mixed into step 9's positionals
— a different `K` and temperature is a different judge.

---

## 8. Confirm each run directory is whole

```bash
for d in "$EH/runs/run-case-$CASE-"*; do echo "== $d"; ls "$d"; done
```

Five files expected per run: `run.json`, `QUESTION_ANSWERS.md`,
`grading-log.jsonl`, `model-log.jsonl`, `judge-log.jsonl`. Everything else
— that each run graded a different answer file, that all three used the
same judge and the same six inputs, that every question was graded the
expected number of times — is checked by the utility in step 9 and
reported as `VALID` or `VOID`. Nothing to verify by hand.

---

## 9. The metrics report

```bash
R1=<run dir for A1>; R2=<run dir for A2>; R3=<run dir for A3>
NC=<the mismatched run dir from step 5>

python3 "$EH/src/eval_metrics/main.py" "$R1" "$R2" "$R3" -nc "$NC"
```

Or let the glob order them, since directory names carry the grading time:

```bash
python3 "$EH/src/eval_metrics/main.py" "$EH/runs/run-case-$CASE-"*/ -nc "$NC"
```

One report to stdout — suite header, run validity, judge health, the
per-question table, the suite result, then each control. Messages go to
stderr; `-nc` is repeatable.

**Reading it, in this order:**

1. `RUN VALIDITY` — `VOID` means nothing below it is printed and the exit
   status is `1`. Grades incomplete, or the six input hashes not fixed
   within a run. Fix and re-grade; there is no partial credit.
2. `false credit rate` under `JUDGE HEALTH` — if credit was awarded where
   none can be earned, the line `** credit was awarded where none can be
   earned...` fires and **every** score in the report is in doubt. This
   exits `0` by design, so a wrapper reading only the exit status will miss
   it.
3. `TEST CASES` — the per-question table. `vary` across the columns is a
   question the agent is guessing at; `n/a` is a grade the judge fabricated
   a quote for, and that question reads `UNMEASURED`, never `FAIL`.
4. `SUITE RESULT` — the five verdict counts sum to the question total, then
   `lowest score`. The lowest is the honest figure: an analyst in a real
   incident gets one attempt, not the average of three. The percentage
   stays secondary to the table while `provisional grades` is non-zero —
   `partial` is still a 50% placeholder.

The metrics the utility does not implement, and why, are listed in
[page 2](functional-test-steps-pg2.md).

---

## 10. Keep

The whole run directory — all five files per run — goes with the case's
answers, under the same access control. The grades quote rubric conditions
verbatim and the directory name states the case, so **all of it is
answer-key material**. `$EH/runs/` is gitignored; make sure the agent's own
output directory is too, and never put any of it anywhere the agent under
test could read it.
