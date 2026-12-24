# Data licences and sources

Which data this repository holds, which it only downloads, and which it does not use. A new source gets
a row here before the first download, with the owner's approval.

## In Git

| Data | Path | Origin | Licence |
|---|---|---|---|
| Simulated task sets (`labsim`) | `brief-NN/fixtures/labsim/v1/` | generated in this repository from a published seed, `synthetic = true` | the repository's own |
| Results of Brief 5 | `brief-16/fixtures/real/` | the lab's public repository `pdobesh/project45`, commit `52795ded204d1c1bb8aeec3abb54106c61156360`, `results/agent/2026-12-15.json` | the owner's own work |

Neither is there yet: the briefs are at the planning stage. Every copied file is listed with repository,
commit, path and SHA-256 next to the data.

## Downloaded, never committed

Only in a job that is not a required check, at a pinned version, with a checksum. Both sources are
optional parts of a brief, and nothing has been downloaded.

| Data | Brief | Use | Licence | State |
|---|---|---|---|---|
| RCAEval RE1-OB (31 MB) | 19 | delay of the detectors against its `inject_time` | CC BY 4.0, as Brief 19 states it; to be read at the source before the first download | optional |
| CDISC pilot trial, pharmaverse copy | 20 | a clinical family of questions | not checked; to be read at the source before the first download | optional, needs the owner's approval |

Local copies go to `.scratch/`, which Git ignores.

## Not used

- Data with personal information, real customer data and data without a clear licence.
- Live data of Briefs 11 to 15: the lake, the gateway and the agents.

## Software that is not used because of its licence

| Package | Reason |
|---|---|
| `alibi-detect` | Business Source licence (`reference-ds-stack.md`, part A4) |
