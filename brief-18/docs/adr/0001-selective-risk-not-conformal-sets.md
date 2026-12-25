# ADR 0001: A bound on the selective error rate, not conformal sets

- Status: **proposed**
- Accepted by, date: not yet

## Context

The function has two answers: send the model's class, or hand the task to a person. The person who relies on it asks:
"of the answers that were sent without me, how many are wrong?" The statement of the brief should answer that question.

## Decision

Brief 18 certifies the **error rate among automated decisions**: at most X = 0.10 with confidence 0.95 over calibration
sets. Six cut-offs, fixed from scores without labels, are tested from strict to loose with an exact binomial test. The
first failure stops the procedure (`b18_certify/procedure.py`).

## Why not split conformal sets

- **Another question.** A conformal set contains the true class in a chosen share of all tasks. It says nothing about
  the error rate among the tasks where the set has one class, and those are the ones that would be automated.
- **Another output.** A set of two or three classes is not a decision. A rule that turns sets into decisions would need
  its own guarantee.
- **Ambiguous tasks.** Here the right action for an ambiguous task is to escalate. Coverage of a class does not express
  that; the error definition of the brief does.

The brief lists conformal sets as an optional cross-check. The owner left them out on 2026-12-24.

## Why a fixed order

- **Choosing the best cut-off on the calibration data** breaks the target. The simulation shows how often (`README.md`,
  "The method that must fail").
- **A correction for six tests** (Bonferroni) also holds, but tests each cut-off at delta / 6 and so certifies less. The
  fixed order needs no correction, because a bad policy requires the first bad cut-off to be accepted.
- **A learned combination of scores** needs labels of its own and is out of scope.

## Consequences

- A strict cut-off that fails ends the procedure, even when a looser one would pass. The first one must pass at least 29
  tasks, or nothing can be certified.
- Certified is "at most X". The upper bound that is printed for the chosen cut-off is not adjusted for the choice.
- The statement needs independent tasks from the same distribution, one look, and a model, rules and cut-offs that do
  not depend on the calibration labels. It ends with any change of model, prompt, rules or fault mix. The audit chart
  watches for that end; it does not extend the statement.
- There is no statement per task or per fault class.
