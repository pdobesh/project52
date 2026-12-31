# Talk (draft)

The numbers come from `results/` of the drill and the scoreboard of 2026-12-30. The data is synthetic.

## Title

A model release path with a measured rollback

## Abstract

A classifier that names the fault class of a simulated alert is released through training in CI, an
attested manifest, a manual approval, a golden gate, a weighted alias on replayed requests and an automatic
rollback. We released 12 bad and 4 good versions on purpose and recorded where each one stopped. The gate
stopped 4, alarms rolled back 8, and all 4 good ones went through. The alarm took one to three minutes,
the way back about four seconds. The data is synthetic and the canary works on replayed requests only.

## Three figures

1. The release path, with the three places where a release can stop (verification, gate, alarm).
2. Drill table: planted fault, where it stopped, time to alarm, time from alarm to alias.
3. Scoreboard: majority, rules, model, LLM and cascade, with exact intervals; LLM rows rest on 200
   simulated tasks.

```mermaid
flowchart LR
  T[train and attest] --> A[owner approval] --> V{verification} --> G{golden gate}
  G --> C{canary 0.10, alarms} --> L[full weight]
  V -- refused --> X[not released]
  G -- rejected --> X
  C -- alarm --> R[rollback to previous version]
```

## One failure

One of five rebuilds of the released model gave another file. The four equal builds ran on Intel processors,
the fifth on an AMD EPYC. One build does not show the cause, but it shows why the release path checks an
attested digest and does not count on building the same file again.

## Venue and deadline

- **Venue:** PyCon CZ 27, Pilsen, talks on 17 and 18 April 2027, 30 minutes, in English; track "PyData: Data,
  Science, and AI", which names MLOps (https://cz.pycon.org/2027/cfp/).
- **Deadline:** proposals until 17 January 2027, 23:59 AoE. Not submitted yet.
