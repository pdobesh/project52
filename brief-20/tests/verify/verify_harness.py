"""Run a committed family script through the local backend and the verification layer."""
import sys

from b20_exec import relations
from b20_exec.local import run_local
from b20_traps import csvout, family
from b20_verify import verify
from b20_verify.profile import data_profile

LIMITS = {"wall_s": 30}


def candidate(name, index=0):
    module = family.load_family(name)
    cand = family.candidate(module, "dev", index)
    tables = {n: csvout.csv_bytes(f).decode("utf-8") for n, f in cand.tables.items()}
    return module, cand, tables


class LocalLauncher:
    backend = "local"

    def __init__(self, code, tables, contract, dictionary, scratch):
        self.args = dict(code=code, tables=tables, contract=contract, dictionary=dictionary,
                         seeds=[1], question_id="0" * 16, table_set_id="1" * 16,
                         run_id="b20-20261225T000000Z-00000000", scratch=scratch)

    def run(self, relation, relation_index=0):
        info = None
        if relation not in ("none", "replay"):
            a = self.args
            info = relations.apply_relation(
                relation, tables=a["tables"], contract=a["contract"], dictionary=a["dictionary"],
                table_set_id=a["table_set_id"], relation_index=relation_index, code=a["code"])["info"]
            if not info["applicable"]:
                return {"exit_status": None, "result_vars": None, "run_log": None,
                        "relation_info": info}
        out = run_local(relation=relation, relation_index=relation_index, **self.args)
        return {"exit_status": out["exit_status"], "result_vars": out["result_vars"],
                "run_log": out["run_log"], "relation_info": info, "stdout": out["stdout"]}


def run_case(name, which, scratch, index=0, code=None, contract=None, listing=None, mode="full"):
    module, cand, tables = candidate(name, index)
    naive = which == "naive"
    code = code or family.program(name, which)
    contract = contract or family.contract_for(name, cand.params, naive=naive) \
        or family.contract_for(name, cand.params)
    launcher = LocalLauncher(code, tables, contract, cand.dictionary, scratch)
    if listing:
        launcher.args["listing"] = listing
    first = launcher.run("none")
    submission = {
        "code": code, "contract": contract, "dictionary": cand.dictionary,
        "answer_spec": cand.answer_spec, "result_vars": first["result_vars"],
        "run_log": first["run_log"], "exit_status": first["exit_status"],
        "code_sha256": __import__("hashlib").sha256(code.encode()).hexdigest(),
        "contract_sha256": __import__("b20_exec.contract", fromlist=["x"]).contract_sha256(contract),
        "data_profile": data_profile(tables, cand.dictionary),
    }
    return verify(submission, launcher, mode), first


if __name__ == "__main__":
    scratch, index = sys.argv[1], int(sys.argv[2])
    for name in sys.argv[3:] or family.FAMILIES:
        for which in ("reference", "naive"):
            try:
                result, first = run_case(name, which, scratch, index)
            except Exception as error:  # report every family, then go on
                print(name, which, "ERROR", type(error).__name__, error)
                continue
            extra = "" if first["exit_status"] == "ok" else first.get("stdout", "")[-600:]
            print(name, which, result.verdict, result.n_runs, "gen=%s" % result.generic_verdict,
                  [(f["code"], f["message"]) for f in result.findings],
                  [f["code"] for f in result.generic_findings], extra, flush=True)
