# project52: Briefs 16 to 20

Five briefs of a personal lab series about the reliability of models and agents. One question runs
through all of them: how do you know that a model, an agent or a monitor works, and how sure can you be?

**State: planning.** The assignments and the plans are here. No code has been written, nothing runs on
AWS and there are no results yet.

| Brief | Question | Assignment | Plan |
|---|---|---|---|
| 16 | Evaluation science: which statistical methods hold up at small sample sizes, and does one model configuration really beat another? | [BRIEF.md](brief-16/BRIEF.md) | [PLAN.md](brief-16/PLAN.md) |
| 17 | Model release path: how fast is a bad model release noticed and rolled back? | [BRIEF.md](brief-17/BRIEF.md) | [PLAN.md](brief-17/PLAN.md) |
| 18 | Selective automation: which answers may go out without a person, with a certified bound on the error rate? | [BRIEF.md](brief-18/BRIEF.md) | [PLAN.md](brief-18/PLAN.md) |
| 19 | Drift drills: which kinds of drift does a monitor see, how late, and at which false-alarm rate? | [BRIEF.md](brief-19/BRIEF.md) | [PLAN.md](brief-19/PLAN.md) |
| 20 | Analysis agent in a sandbox: how many wrong analyses does a verification layer stop? | [BRIEF.md](brief-20/BRIEF.md) | [PLAN.md](brief-20/PLAN.md) |

The assignments are in English, the plans in Czech.

## What to expect

- **Synthetic data.** The task sets come from a seeded simulator with a published data-generating
  process. Sources and licences are in [DATA-LICENCES.md](DATA-LICENCES.md).
- **Plan before the score.** Every measurement has an analysis plan that is fixed, hashed and tagged
  before the first live run.
- **Counts with intervals,** never a bare percentage. Failed runs and false alarms stay in the tables.
- **No regulated use,** no real customers and no production traffic. Any canary works on replayed
  requests.

## Shared files

| File | What it holds |
|---|---|
| [CLAUDE.md](CLAUDE.md) | rules for the Claude Code sessions and for the owner |
| [ds-interfaces-v1.md](ds-interfaces-v1.md) | names, schemas and hand-overs between the briefs |
| [reference-ds-stack.md](reference-ds-stack.md) | versions, limits, prices and probes |
| [docs/lab-settings.md](docs/lab-settings.md) | AWS, Terraform and GitHub settings |
| [.claude/](.claude/) | permission rules and the security reviewer that runs before every push |

## How the work is split

- One Claude Code session works on each brief and edits only its own folder. `BRIEF.md` never changes.
- While a brief is being planned, its session edits only the plan and implements nothing. The header of
  the plan shows its state: `rozpracováno` (in progress) or `hotovo` (done).
- The owner approves every plan, every change of a shared file and every push. Only the owner changes
  anything on AWS or in the GitHub settings.

## AI assistance

The plans and the shared files are written with Claude Code; the owner reviews and approves them. Each
brief will record in its `DECISIONS.md` what the agent wrote, what the owner reviewed or changed, and which
alternatives were rejected.
