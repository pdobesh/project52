"""The holdout mode, only with throwaway seeds in temporary folders."""

import json
import secrets

import pytest

from labsim import core, triage

COMMIT, FROZEN = "0" * 40, "2026-12-24T00:00:00Z"


@pytest.fixture
def small(monkeypatch, tmp_path):
    """A small public set in a Git work tree, a folder for labels outside it, and a throwaway seed."""
    monkeypatch.setitem(triage.SETS, "triage-v1", (("train", 5, 4), ("test", 20, 1), ("holdout", 40, 1)))
    folder = tmp_path / "clone" / "triage-v1"
    triage.build(folder, "triage-v1", COMMIT, FROZEN)
    (tmp_path / "clone" / ".git").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    seed = secrets.token_hex(16)
    (outside / "s.txt").write_text(seed + "\n")
    return folder, outside, seed


def run(folder, labels_dir, seed_file):
    return triage.main(["holdout", str(folder), "--labels-dir", str(labels_dir), "--seed-file", str(seed_file)])


def test_holdout_is_written_and_nothing_secret_is_printed(small, capsys):
    folder, outside, seed = small
    before = core.sha256_file(folder / "tasks.ndjson")
    assert run(folder, outside, outside / "s.txt") == 0
    printed = "".join(capsys.readouterr())
    labels = outside / core.HOLDOUT_LABELS
    manifest = triage.read_manifest(folder)
    assert manifest["splits"] == {"train": 20, "test": 20, "holdout": 40}
    assert manifest["holdout_labels_sha256"] == core.sha256_file(labels)
    assert manifest["seed"] == triage.PUBLIC_SEED
    assert core.sha256_file(folder / "tasks.ndjson") == before
    assert core.validate_taskset(folder) == []
    assert triage.check(folder) == []
    assert not list(folder.parent.rglob(core.HOLDOUT_LABELS))

    committed = "".join(p.read_text(encoding="utf-8") for p in folder.iterdir())
    for secret in (seed, str(int(seed, 16))):
        assert secret not in printed and secret not in committed
    assert not any(name in printed for name in triage.CLASSES)
    assert {row["task_id"] for row in core.read_ndjson(labels)} == {
        t["task_id"] for t in core.read_ndjson(folder / "tasks.holdout.ndjson")}


def test_task_lines_do_not_depend_on_the_public_seed(small):
    folder, outside, seed = small
    run(folder, outside, outside / "s.txt")
    tasks = core.read_ndjson(folder / "tasks.holdout.ndjson")
    public, _ = triage.generate(triage.PUBLIC_SEED, "triage-v1", (("holdout", 40, 1),), 25, 40)
    assert [t["task_id"] for t in tasks] == [t["task_id"] for t in public]
    assert all(a["x_01"] != b["x_01"] and a["f_01"] != b["f_01"] for a, b in zip(tasks, public))
    assert all(set(t) == core.TASK_FIELDS for t in tasks)


def test_labels_inside_a_work_tree_are_refused(small, capsys):
    folder, outside, _ = small
    inside = folder.parent / "deep" / "er"
    inside.mkdir(parents=True)
    assert run(folder, inside, outside / "s.txt") == 1
    assert "Git work tree" in capsys.readouterr().err
    assert not (folder / "tasks.holdout.ndjson").exists()


def test_labels_inside_a_linked_worktree_are_refused(small, tmp_path):
    folder, outside, _ = small
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / ".git").write_text("gitdir: elsewhere\n")
    assert run(folder, linked, outside / "s.txt") == 1
    (linked / ".git").unlink()
    assert run(folder, linked, outside / "s.txt") == 0


def test_a_symlink_into_a_work_tree_is_refused(small, tmp_path):
    folder, outside, _ = small
    link = tmp_path / "link"
    link.symlink_to(folder.parent, target_is_directory=True)
    assert run(folder, link, outside / "s.txt") == 1


def test_a_seed_file_inside_a_work_tree_is_refused(small, capsys):
    folder, outside, seed = small
    (folder.parent / "s.txt").write_text(seed)
    assert run(folder, outside, folder.parent / "s.txt") == 1
    assert "seed file lies inside" in capsys.readouterr().err


def test_labels_are_never_overwritten(small, capsys):
    folder, outside, _ = small
    (outside / core.HOLDOUT_LABELS).write_text("kept")
    assert run(folder, outside, outside / "s.txt") == 1
    assert (outside / core.HOLDOUT_LABELS).read_text() == "kept"
    assert not (folder / "tasks.holdout.ndjson").exists()


def test_a_second_holdout_is_refused(small, tmp_path, capsys):
    folder, outside, _ = small
    assert run(folder, outside, outside / "s.txt") == 0
    other = tmp_path / "other"
    other.mkdir()
    assert run(folder, other, outside / "s.txt") == 1
    assert "already has a holdout" in capsys.readouterr().err


def test_a_changed_public_file_is_refused(small, capsys):
    folder, outside, _ = small
    path = folder / "tasks.ndjson"
    path.write_bytes(path.read_bytes().replace(b"minutes", b"minutez", 1))
    assert run(folder, outside, outside / "s.txt") == 1
    assert not (outside / core.HOLDOUT_LABELS).exists()


GOOD = "0123456789abcdef" * 2


@pytest.mark.parametrize("text", [GOOD, GOOD.upper(), GOOD + "ab", f"  {GOOD}\n"])
def test_seeds_that_are_accepted(text):
    assert triage.parse_seed(text) == int(text, 16)


@pytest.mark.parametrize("text", [
    "", GOOD[:31], "20270101", "0x" + GOOD, GOOD[:16] + " " + GOOD[16:], GOOD + "g", "0" * 24 + "20270101",
])
def test_seeds_that_are_refused(text):
    with pytest.raises(triage.Refused) as error:
        triage.parse_seed(text)
    assert not text or text not in str(error.value)


def test_a_seed_on_the_command_line_is_refused_and_not_repeated(small, capsys):
    folder, outside, _ = small
    for extra in (["--seed", GOOD], ["--seed=" + GOOD], [GOOD]):
        with pytest.raises(SystemExit) as stop:
            triage.main(["holdout", str(folder), "--labels-dir", str(outside), *extra])
        assert stop.value.code == 2
        assert GOOD not in "".join(capsys.readouterr())
    assert run(folder, outside, GOOD) == 1
    assert GOOD not in "".join(capsys.readouterr())


def test_the_hidden_prompt(small, monkeypatch, capsys):
    folder, outside, seed = small
    arguments = ["holdout", str(folder), "--labels-dir", str(outside)]
    answers = iter([seed, GOOD, seed, seed])
    monkeypatch.setattr(triage.getpass, "getpass", lambda prompt: next(answers))
    monkeypatch.setenv("SEED", GOOD)
    assert triage.main(arguments) == 1
    assert "differ" in capsys.readouterr().err
    assert triage.main(arguments) == 0
    assert seed not in "".join(capsys.readouterr())


def test_a_visible_prompt_is_refused(small, monkeypatch, capsys):
    folder, outside, seed = small

    def visible(prompt):
        triage.warnings.warn("echo", triage.getpass.GetPassWarning)
        return seed

    monkeypatch.setattr(triage.getpass, "getpass", visible)
    assert triage.main(["holdout", str(folder), "--labels-dir", str(outside)]) == 1
    assert "no terminal" in capsys.readouterr().err


def test_the_same_seed_gives_the_same_holdout(small, tmp_path):
    folder, outside, seed = small
    second = tmp_path / "second"
    second.mkdir()
    triage.build(tmp_path / "again", "triage-v1", COMMIT, FROZEN)
    a = triage.build_holdout(folder, outside, int(seed, 16), FROZEN)
    b = triage.build_holdout(tmp_path / "again", second, int(seed, 16), FROZEN)
    assert a == b
    assert json.loads((folder / core.MANIFEST).read_text()) == triage.read_manifest(tmp_path / "again")
