# Brief 20: decisions

What the coding agent wrote, what the owner reviewed or changed, and what was rejected. The plan and its
open questions are in `PLAN.md`.

## 2026-12-25: freeze of `analysis-v1`

**Written by the coding agent.** The generators, graders, screening and freeze tools, the screen table
`results/detail/b20-screen-v1.json` and the set.

**Owner.** The agent gave the screening counts and a file with ten questions (chosen by the rule of the
plan, kept outside Git) and asked whether to freeze. The owner answered "Zmrazit" (freeze). No question
was changed.

**Commits.** The screening ran from `f0a8bda`. The set was written later, from `38fdf17`, which the
manifest names as `generator_commit`; another brief had committed in between. `git diff f0a8bda 38fdf17`
is empty for `brief-20/`, and a dry run from `f0a8bda` gave the same `taskset_sha256`.

A later defect means a new set, `analysis-v2`; this one is not rewritten.
