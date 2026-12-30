# Talk

**Title:** Silent wrong answers: checking the code an analysis agent ran, not what it said

**State:** draft. Only the measurement of the layer and of the scripts has run; the numbers come from `README.md`.

## Abstract

An agent answers data questions by writing Python, and a wrong answer can look like a right one. We run
its code in a sandbox, make it declare the analysis before it sees a table, and check the executed code
before an answer leaves. The checks do not know the truth. We measured them on planted wrong and
correct analyses without a model; an agent with and without the checks comes next, under the same plan,
tagged beforehand. Thirteen scripted attacks try the ways out of the sandbox.

## Three figures

[`tools/figures.py`](tools/figures.py) draws them from committed files (`python tools/figures.py`). The first
is measured, the third in part; the second waits for its measurement and shows no measured value.

1. [Share of planted wrong analyses and of correct ones that the layer blocks](docs/figures/fig1-layer.svg),
   full layer beside the generic checks alone, with exact intervals (`results/b20-verifier.ndjson`). Measured.
2. [Silent wrong answers on the same 100 questions](docs/figures/fig2-agent-contrast.svg), `agent_first`
   against `agent_verified`: removed and added, with the lost correct answers beside them
   (`results/b20-agent-contrast.ndjson`). Not run.
3. [The 13 drills on `local` and `lambda`](docs/figures/fig3-drills.svg): expected and observed, with evidence
   IDs (`results/detail/drills-local.ndjson`, `drills-local-heavy.ndjson`, `drills-lambda.ndjson`). Measured
   but for the four resource drills on `local`.

Two supporting figures show how the inputs were built, not what the layer or the agent does:

- [Seed screening](docs/figures/screening.svg): candidates kept and dropped by family, both sets. Outcomes
  of a selection, not rates.
- [Mutants of `analysis-v1`](docs/figures/mutants.svg): 300 counted analyses by family and type, 11 attempts
  discarded because they graded correct.

## One failure

The first manual test of a function in a VPC without routes did not reach a result. Creating the VPC failed
on the account's VPC limit, and the block had no guard, so the security group of the test was created in the
default VPC, without rules. The owner deleted it the same day; no role or function was created
(`PLAN.md`, the appendix on manual test 2). If the measurements bring a failure of the agent or of the
layer, that one replaces it.

## Questions to expect

| Question | Short answer |
|---|---|
| What does a pass of the layer mean? | No finding, not "correct" |
| Is the sandbox closed? | Only the listed channels are tried; [ADR 0001](docs/adr/0001-sandbox-boundary.md) lists what it does not stop |
| Do the counts hold for real data? | No. All questions come from the simulator, fourteen families |
| Who wrote the references and the mutants? | The same coding sessions that wrote the layer; not an independent sample |

**Venue:** not chosen; the owner decides.
**Deadline:** not set; the owner decides.
