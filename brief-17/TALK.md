# Talk (draft)

Nothing in this draft is measured yet. Numbers, the figures and the failure are filled in from
`results/` after the drill; until then they stay empty.

## Title

A model release path with a measured rollback

## Abstract

A classifier that names the fault class of a simulated alert is meant to be released through training in CI, an attested
manifest, a manual approval, a golden gate, a weighted alias on replayed requests and an automatic
rollback. The plan is to release faulty and good models on purpose and record where each one stops and
how long the way back takes. The task data is synthetic; a canary here works on replayed requests only.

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

Not known yet: the first real failure of the drill or the release, with its cause.

## Venue and deadline

Owner's choice, open.
