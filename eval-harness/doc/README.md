# Evaluation procedures

## Running a test

Start here to measure an agent, or the judge that grades it.

| Procedure | Answers |
|---|---|
| [Functional test steps](functional-test-steps.md) | How well does an agent do on a case, and is the judge that graded it trustworthy? |
| [— this machine](functional-test-steps-local.md) | The same sequence with our container, our paths and our case filled in |
| [Metrics inventory](functional-test-steps-pg2.md) | Which metrics exist, what each one tells you, and which are not built yet |
| [Metrics utility](eval-metrics.md) | How to turn a set of run directories into one report |

## Evaluating a judge before trusting it

Run these for every new judge, and again whenever an existing judge changes
(prompt, model, version, reading rules, rubrics or fixtures).

| Procedure | Answers |
|---|---|
| [Fixture calibration](fixture-calibration.md) | Does the judge agree with hand-labelled grades, and with itself? |
| [Confidence calibration](confidence-calibration.md) | Does the judge's reported confidence mean anything? |
| [Mutation testing](mutation-testing.md) | Does the judge catch a single, known error in an otherwise correct answer? |

## Reference

| Document | Covers |
|---|---|
| [Non-functional metrics from Hermes](non-functional-hermes.md) | What performance, timing, token and tool-call data can be read out of an agent's `state.db`, and what can't |

All fixtures, including generated ones, are answer keys in disguise. Store
them with `forensic-agent-answers/`, never where the agent under test can
read them.
