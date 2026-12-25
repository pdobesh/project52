# Talk

**Title (proposed):** A drift monitor is an instrument: measure it first

**Abstract**

A drift monitor is usually trusted because it is running, not because anyone measured it. This lab treats the monitor as an instrument. A false-alarm budget is fixed first, limits are set on one group of simulated control streams and checked on another, and the plan is hashed and tagged before scoring. Six kinds of seeded drift then estimate how often each monitor alarms in time, how late, and whether it names the right input. A concept swap leaves the inputs unchanged, so only late labels can show it. A few live drills check the wiring, not the rates.

The abstract describes the design. None of it has been run to a result yet.

## Three figures (not drawn yet)

1. Detected within the horizon as k of 20 with the lower bound, drift type by monitor.
   Source: not measured yet.
2. False alarms on `control_b` per monitor and baseline, with the budget line.
   Source: not measured yet.
3. Timeline of one `concept_swap` stream: input monitors and accuracy monitor, onset and label delay.
   The stream is the first by ID, not the best looking. Source: not measured yet.

## One failure

Not measured yet. Choice by fixed order: a monitor over the budget, else an expected detection below the
pass mark, else a live run that differs. If there is none, the design error found before any run: the
per-test level of the brief beside the CUSUM would have missed the calibration target.

## Venue and deadline

To be decided by the owner.
