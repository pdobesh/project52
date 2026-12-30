# Talk

**Title (proposed):** A drift monitor is an instrument: measure it first

**Abstract**

A drift monitor is trusted because it runs, not because anyone measured it. This lab measures it: a false-alarm budget is fixed first, limits are set on simulated control streams and checked on others, and the plan is tagged before scoring. Six seeded drift types estimate how often each monitor alarms in time, how late, and what it names. Every monitor kept its budget, and every expected cell detected 20 of 20 streams (lower bound 0.86). A concept swap was shown by late labels, not by the inputs. Live, 8 of 8 runs matched offline.

**Result behind the abstract**

Results (source `measured`, simulated streams, run `b19-20261226T114601Z-f29147a9`): every monitor is
within its budget on `control_b` and every expected cell detected 20 of 20 streams. Live drills (2026-12-30): 8 of 8 gave the offline alarm batch and channel.

## Three figures

`python -m b19_score.figures` draws them from the committed result files.

1. Detected within the horizon as k of 20 with the lower bound, drift type by monitor:
   `results/figures/fig1-detection.svg`.
2. False alarms on `control_b` per monitor and baseline, with the budget line:
   `results/figures/fig2-false-alarms.svg`.
3. Timeline of one `concept_swap` stream: input monitors and accuracy monitor, onset and label delay. The
   stream is the first by ID, not the best looking: `results/figures/fig3-concept-swap.svg`.

## One failure

The order fixed before scoring is: a monitor over the budget, else an expected detection below the pass
mark, else a live run that differs. None of the three happened, so the
failure shown is the design error found before any run: the per-test level of the brief beside the CUSUM
would have missed the calibration target.

## Venue and deadline

- Venue: open (the owner decides).
- Deadline: open (the owner decides).
