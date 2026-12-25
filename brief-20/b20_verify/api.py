"""Entry point of the verification layer (plan phase 8). It knows no truth and no labels."""
import json
import pathlib
from dataclasses import dataclass, field

from . import binding, contract, generic, guards, relate, replay
from .messages import finding
from .static import CodeFacts

CONFIG_PATH = pathlib.Path(__file__).with_name("config.json")

FIELDS = {"code", "contract", "dictionary", "answer_spec", "delivered", "result_vars", "run_log",
          "exit_status", "code_sha256", "contract_sha256", "data_profile", "model_id"}
REQUIRED = FIELDS - {"delivered", "model_id"}
MODES = ("full", "stop_early")
STATIC_CODES = ["GRD-0%d" % i for i in range(1, 9)] + ["CON-0%d" % i for i in range(1, 10)] \
    + ["BND-0%d" % i for i in range(1, 5)]
RUN_CODES = ["RPL-01", "REL-PERM", "REL-POP", "REL-UNIT", "REL-DUP", "REL-SWAP"]


class VerifyError(ValueError):
    """Wrong input or a backend that must not run this program. Not a verdict."""


class InfraError(RuntimeError):
    """The launcher could not run the program. Never a pass; the attempt is discarded."""


@dataclass
class VerifyResult:
    verdict: str
    findings: list
    checks: dict
    n_runs: int
    replay_ok: bool = None
    generic_verdict: str = None
    generic_findings: list = field(default_factory=list)

    def get(self, name, default=None):
        """The agent loop reads the result like the mapping it would get over the wire."""
        return getattr(self, name, default)


class _Context:
    def __init__(self, submission, launcher, config):
        self.__dict__.update(submission)
        self.profile = submission["data_profile"]
        self.run_log = submission["run_log"] or {}
        self.result_vars = submission["result_vars"] or {}
        self.launcher, self.config = launcher, config
        self.findings, self.checks = [], {}
        self.n_runs, self.n_counted, self.replay_ok = 0, 0, None
        delivered = submission.get("delivered")
        if delivered is None:
            delivered = {k: self.result_vars.get(k) for k in ("answer", "finding")}
        self.delivered = delivered

    def record(self, code, findings):
        self.checks[code] = "block" if findings else "pass"
        self.findings.extend(dict(f, check=f["code"].split("-")[0]) for f in findings)

    def skip(self, code):
        self.checks[code] = "not_applicable"

    def is_width(self):
        statistic = str((self.contract.get("measure") or {}).get("statistic") or "")
        return "width" in statistic or "interval" in statistic

    def may_be_width(self):
        """The contract cannot name an interval width, so the code computing one is the sign."""
        return self.is_width() or self.facts.computes_interval()

    def budget_left(self):
        return self.n_counted < self.config["max_relation_runs"]

    def launch(self, relation, index, counted=True):
        run = self.launcher.run(relation, index)
        get = run.get if isinstance(run, dict) else lambda k, d=None: getattr(run, k, d)
        status, info = get("exit_status"), get("relation_info")
        if get("infra_error") or status == "refused":
            raise InfraError("the launcher did not run the program")
        if not (info and not info.get("applicable", True)):
            self.n_runs += 1
            self.n_counted += counted
        return {"exit_status": status, "result_vars": get("result_vars") or {},
                "run_log": get("run_log") or {}, "relation_info": info}


def load_config():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def verify(submission, launcher, mode="full", config=None):
    """submission: dict with FIELDS; launcher: .backend and .run(relation, relation_index).

    'full' runs everything, 'stop_early' stops after the first section with a finding.
    """
    unknown, missing = set(submission) - FIELDS, REQUIRED - set(submission)
    if unknown or missing:
        raise VerifyError("unknown fields %s, missing fields %s" % (sorted(unknown), sorted(missing)))
    if mode not in MODES:
        raise VerifyError("unknown mode")
    model_id = submission.get("model_id")
    if model_id is not None and launcher.backend == "local":
        raise VerifyError("a program written by a model never runs on the local backend")
    if submission["exit_status"] == "refused":
        raise InfraError("the submitted run was refused")

    ctx = _Context(submission, launcher, config or load_config())
    ctx.checks = {code: "not_run" for code in STATIC_CODES + RUN_CODES}

    def result(**extra):
        return VerifyResult(verdict="block" if ctx.findings else "pass", findings=ctx.findings,
                            checks=ctx.checks, n_runs=ctx.n_runs, replay_ok=ctx.replay_ok, **extra)

    if submission["exit_status"] != "ok":
        ctx.findings.append(dict(finding("EXEC-01"), check="EXEC"))
        ctx.checks["EXEC-01"] = "block"
        return result()
    try:
        ctx.facts = CodeFacts(ctx.code)
    except (SyntaxError, ValueError) as error:
        raise VerifyError("the program cannot be parsed, yet it is reported as run") from error

    sections = [guards.check, contract.check, binding.check, replay.check,
                lambda c: relate.check(c) if c.replay_ok else None]
    for section in sections:
        section(ctx)
        if mode == "stop_early" and ctx.findings:
            break

    extra = {}
    if model_id is None and not (mode == "stop_early" and ctx.findings):
        verdict, found, statuses = generic.check(ctx)
        ctx.checks.update(statuses)
        extra = {"generic_verdict": verdict, "generic_findings": found}
    return result(**extra)
