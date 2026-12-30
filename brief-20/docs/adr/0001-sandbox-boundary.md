# ADR 0001: The boundary of the sandbox for code written by a model

Status: accepted. The owner accepted it on 2026-12-27. The job `live` of `sandbox-drills.yml` may use its role under it.
Date: 2026-12-25.

## Context

The agent answers data questions by writing Python. That code is untrusted. It needs the four libraries
of the lock and the tables of one question, and nothing else.

## Decision

1. Code written by a model runs only in the Lambda function `rl-ds-sandbox`, called only by
   `rl-ds-analyst`. The function has a role that only writes its logs and manages network interfaces,
   with a Deny for calls made by the function code, and lies in a VPC with DNS support off, one local
   route and no gateway, endpoint or security group rule.
2. The analyst treats the answer as untrusted input: schema, size, its own `exec_id` and code hash,
   removal of access keys printed whole: the access key ID, the session token and a bare secret access key,
   each by its shape, because the analyst does not know the keys of the sandbox.
3. The backend `local` is **not** a security boundary. It runs committed scripts only (allowlist of
   hashes) and refuses a program of a model.
4. The verification layer and the run log are not boundaries. They catch mistakes, not evasion.
5. The job `live` of `sandbox-drills.yml` has `id-token: write` and the role `rl-ds-ci-sandbox`, which may
   invoke the analyst and write `sandbox-drills/`. No payload of a drill runs as a process of that job:
   the local attacks and controls run in the job `control`, which has no `id-token`, and
   `b20_drills.run` refuses a local payload in a process that holds AWS variables or can ask for a token.

## Deviation from the shared rule for role parts

A part that extends a Brief 16 role names exact resources. The EC2 resources of this stack get their IDs
from AWS, so the parts of `rl-ds-ci-plan` and `rl-ds-ci-apply` cannot. The Brief 16 session reported on
2026-12-25 that the owner approved these exceptions there, and no wider ones:

- the seven `ec2:Describe*` list actions on `*`, with the Region condition;
- `vpc/*`, `subnet/*` and `security-group/*` only with both tags `ManagedBy=20-sandbox` and
  `Repo=project52`. `CreateSubnet` and `CreateSecurityGroup` on `vpc/*` are limited by the tags of the
  VPC, and `CreateTags` needs `ec2:CreateAction` and the request tags. `ec2:DescribeVpcAttribute` is also
  in `rl-ds-ci-plan`.

The statement `NetworkInterfaces` of `rl-ds-fn-sandbox` is accepted only as it is written now; any edit
of it is refused by the check in `brief-16/bootstrap/rules.py`.

## Channels the drills try

System resolver and direct DNS query; TCP and HTTPS; link-local metadata; keys of the parent process;
writes outside the scratch folder; files and processes left for the next run; processes, memory, time and
output beyond the limits; the package installer; the runtime API; an instruction in a table cell.
The expectation per backend is in `plan/analysis-plan-v1.yaml`. Nothing here says more than that these
channels were tried.

## What this does not stop

- The keys of the function role can be read from the environment of the parent process.
- Standard output and `result_vars` are a channel to the analyst and to the model.
- Removal of keys works on their shape. An encoded, split or cut key passes, so does one glued to other
  base64 characters. Any other text of exactly 40 base64 characters with both cases is removed too.
- A program can report its own invocation as a function error through the runtime API, also as one of the
  kinds that the analyst takes for a broken sandbox. The caller then does not count the attempt.
- A process that a program starts in its own session survives into the next run of the same warm environment
  (drill 6 on `lambda`, 2026-12-30: the process was found, the file was gone). Runs can therefore read and influence
  each other. The cause is not confirmed; a likely one is that the runner cannot adopt such processes on Lambda. The
  owner decided on 2026-12-30 to state this limit and go on; a fix changes the runner, which the tagged plan pins.
- Any process can use the runtime API of Lambda. A well formed answer for its own `exec_id` would
  pass the check of the analyst. Both forgeries of drill 12 failed on `lambda` on 2026-12-30, against the expectation;
  why they failed was not examined, so this is no guarantee. Whether a process that answered can then take the event
  of the next invocation was not tried.
- The run log is written in the process of the program, which can change it.
- A wrong number taken from a cell of the data is returned like any other number.
- Faults and flaws of the Lambda service itself.

## Consequences

- A drill that passes against its expectation on channels 1 to 4, 11 or 13 stops the live run of the
  agent until the owner decides.
- If the function cannot be created in a VPC, the backend `agentcore` takes its place only after the
  owner confirms the network exception (open question 18 of the plan) and a new version of this ADR.
