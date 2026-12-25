<!-- Written by tools/planning_table.py. Do not edit. -->

Source: `sim`. 10,000 simulated calibrations per row, `delta = 0.05`, function `sim.calibrations.simulate`.

|Accuracy, AUROC|Calibration tasks|X|Automated share|Best of the six cut-offs|Best of any threshold|Nothing certified|Brief: share, nothing|
|---|---|---|---|---|---|---|---|
|0.85, 0.85|800|0.10|0.767|0.80|0.90|1 of 10,000 (0.000)|0.77, 0.00|
|0.85, 0.85|800|0.05|0.389|0.65|0.68|1,247 of 10,000 (0.125)|0.39, 0.13|
|0.78, 0.80|800|0.10|0.398|0.50|0.64|518 of 10,000 (0.052)|0.40, 0.05|
|0.78, 0.80|800|0.05|0.038|0.20|0.33|8,194 of 10,000 (0.819)|0.04, 0.83|
|0.85, 0.85|200|0.10|0.427|0.80|0.90|3,193 of 10,000 (0.319)|0.45, 0.29|

In every run the cut-offs come from 200 fresh scores without labels, as in the real procedure. The automated share is the mean over all runs; a run that certifies nothing counts as 0. The simulation estimates what to expect if scores are normal; the scores of the real model need not be.
