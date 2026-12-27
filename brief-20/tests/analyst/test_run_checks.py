"""The checks of deployment 2 through ``b20_exec.run``: the fake invoke is the real analyst handler."""

from __future__ import annotations

import hashlib
import json

import pytest

from b20_exec import canon, run
from test_lambda_handlers import CONTRACT, CSV, EXTRA, QUESTION, SET, World, ok, sets  # noqa: F401


class Invoke:
    def __init__(self, world):
        self.world, self.requests, self.answers = world, [], []
        ids = iter(f"{n:016x}" for n in range(1, 99))
        world.analyst.new_id = lambda: next(ids)

    def invoke(self, request):
        self.requests.append(request)
        self.answers.append(self.world.analyst.handle(request))
        return self.answers[-1]


@pytest.fixture
def demo(sets, tmp_path):  # noqa: F811
    folder, traps = sets / "frozen", tmp_path / "traps"
    rows = [{"name": name, "path": f"data/{SET}/{name}.csv",
             "sha256": hashlib.sha256(text.encode()).hexdigest()}
            for name, text in (("cases", CSV), ("extra", EXTRA))]
    task = json.loads((folder / "tasks.ndjson").read_text(encoding="utf-8"))
    (folder / "tasks.ndjson").write_text(json.dumps({**task, "tables": rows}) + "\n")
    (folder / "dgp.yaml").write_text(json.dumps({"tasks": [{"task_id": QUESTION, "family": "f"}]}))
    (traps / "f").mkdir(parents=True)
    (traps / "f" / "reference.py").write_bytes(b"import b20_rt\nb20_rt.emit(answer=1)\n")
    (traps / "f" / "contract.json").write_text(json.dumps(CONTRACT))

    def call(*steps, extra=()):
        world = World(sets, *steps)
        client = Invoke(world)
        code = run.main(["--backend", "lambda", "--question", QUESTION, "--script", "reference",
                         *extra], runner=client, set_folder=folder, traps=traps)
        return code, client, world

    return call


def test_one_relation(demo, capsys):
    code, client, world = demo(extra=("--relation", "dup_rows"))
    assert code == 0, capsys.readouterr().err
    assert [r["relation"] for r in client.requests] == ["dup_rows"]
    assert client.answers[0]["manifest"]["inputs"][0]["relation"] == "dup_rows"
    assert world.sandbox.sent[0]["tables"][0]["rows"] == 8
    assert "relation_info: " in capsys.readouterr().out


def test_replay(demo, capsys):
    code, client, _ = demo(extra=("--relation", "replay"))
    assert code == 0, capsys.readouterr().err
    first, second = client.requests
    assert first["relation"] == "none" and "replay_of" not in first
    assert second["relation"] == "replay" and second["replay_of"] == {
        "exec_id": client.answers[0]["exec_id"],
        "result_vars_sha256": canon.result_vars_sha256(client.answers[0]["result_vars"])}
    assert client.answers[1]["manifest"]["replay_ok"] is True
    assert "replay_ok: true" in capsys.readouterr().out


def test_a_replay_that_differs(demo, capsys):
    code, _, _ = demo(ok(), ok(result_vars={"answer": 3}), extra=("--relation", "replay"))
    assert code == 6 and "replay_ok: false" in capsys.readouterr().out


def test_an_invalid_contract_is_refused_and_nothing_runs(demo, capsys):
    code, _, world = demo(extra=("--invalid-contract",))
    assert code == 3 and "refused: contract_invalid" in capsys.readouterr().err
    assert not world.sandbox.sent and not world.s3.objects


@pytest.mark.parametrize("extra", [
    ("--invalid-contract", "--relation", "replay"), ("--invalid-contract", "--repeat", "2"),
    ("--relation", "replay", "--repeat", "2"), ("--relation", "nothing"),
])
def test_arguments_that_do_not_go_together(demo, extra):
    code, client, _ = demo(extra=extra)
    assert code == 2 and not client.requests
