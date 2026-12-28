"""Tamper drill, offline part (plan step 16): each bad artefact is refused before any package is built.

Attestations are stood in for by a set of attested digests; "another workflow or branch" by a fake gh that
compares the two flags. The last test checks a real bundle once the first demo has saved one; its file
names are a proposal; "another branch" as the case (question 15) was approved by the owner, 2026-12-27.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from b17_release import inputs, jobs, verify
from b17_release.common import ReleaseError, sha256_hex

GOOD = b"\x08\x07onnx-model-bytes"
BUNDLE = b"bundle"


class Store:
    def __init__(self, objects):
        self.objects = objects

    def get(self, bucket, key):
        return self.objects[key]


def registry(model=GOOD, named=None):
    """The objects of one model under the hash `named` (default: its own)."""
    named = named or sha256_hex(model)
    manifest = json.dumps({"artefact_sha256": named, "taskset_sha256": "d" * 64,
                           "attestation_sha256": sha256_hex(BUNDLE)}).encode()
    prefix = f"models/triage-clf/{named}/"
    return named, {prefix + "model.onnx": model, prefix + "manifest.json": manifest,
                   f"{prefix}attestation-model-{sha256_hex(BUNDLE)}.jsonl": BUNDLE}


def attested_by(*blobs):
    """attested(path): gh exits 0 only for the files whose digest was attested."""
    digests = {sha256_hex(blob) for blob in blobs}

    def attested(path):
        class Done:
            returncode = 0 if sha256_hex(Path(path).read_bytes()) in digests else 1
            stderr = "no attestation found"

        return verify.gh_verify(path, "owner/repo", runner=lambda command, **_: Done)

    return attested


def refused_by(tmp_path, named, objects, attested):
    try:
        inputs.fetch_verified(Store(objects), "reg", named, tmp_path, attested)
    except verify.Rejected as error:
        return error.check
    return None


def manifest_of(objects):
    return next(data for key, data in objects.items() if key.endswith("manifest.json"))


def test_the_untouched_artefact_passes(tmp_path):
    named, objects = registry()
    assert refused_by(tmp_path, named, objects, attested_by(GOOD, manifest_of(objects))) is None


def test_flipped_byte(tmp_path):
    named, objects = registry()
    flipped = GOOD[:-1] + bytes([GOOD[-1] ^ 1])
    objects[f"models/triage-clf/{named}/model.onnx"] = flipped
    assert refused_by(tmp_path, named, objects, attested_by(GOOD, manifest_of(objects))) == "digest"


def test_missing_attestation(tmp_path):
    named, objects = registry()
    assert refused_by(tmp_path, named, objects,
                      attested_by(manifest_of(objects))) == "model_attestation"


def test_wrong_file_under_the_right_name(tmp_path):
    other = b"\x08\x07another attested model"
    named, objects = registry()
    objects[f"models/triage-clf/{named}/model.onnx"] = other
    assert refused_by(tmp_path, named, objects,
                      attested_by(GOOD, other, manifest_of(objects))) == "digest"


def test_pickle(tmp_path):
    # Built at run time; even attested and named by its own hash it is refused.
    bad = bytes([0x80, 4]) + b"K\x01."
    named, objects = registry(bad)
    assert refused_by(tmp_path, named, objects,
                      attested_by(bad, manifest_of(objects))) == "pickle"


@pytest.mark.parametrize("made_by", [
    {"--source-ref": "refs/heads/other"},
    {"--signer-workflow": "owner/repo/.github/workflows/other.yml"}])
def test_attested_by_another_workflow_or_branch(tmp_path, made_by):
    named, objects = registry()
    expected = {"--source-ref": "refs/heads/main",
                "--signer-workflow": f"owner/repo/{verify.WORKFLOW}"}
    made = dict(expected, **made_by)

    def runner(command, **_):
        class Done:
            ok = all(command[command.index(flag) + 1] == value for flag, value in made.items())
            returncode = 0 if ok else 1
            stderr = "verifying with issuer: expected SourceRepositoryRef to be main, got other"

        return Done

    assert refused_by(tmp_path, named, objects,
                      lambda path: verify.gh_verify(path, "owner/repo", runner=runner)
                      ) == "model_attestation"


SAVED = Path(__file__).resolve().parent / "fixtures" / "attestation"


@pytest.mark.skipif(not SAVED.is_dir(), reason="no saved bundle yet: the first demo makes it")
def test_saved_bundle_is_refused_for_another_branch():
    # An old gh has no `attestation` command: skip on such a machine, but never in CI.
    usable = shutil.which("gh") and subprocess.run(["gh", "attestation", "--help"],
                                                   capture_output=True).returncode == 0
    if not usable and not os.environ.get("CI"):
        pytest.skip("gh with the attestation command is not installed")
    assert usable, "a saved bundle needs gh with the attestation command"
    how = {"bundle": SAVED / "bundle.jsonl", "trusted_root": SAVED / "trusted_root.jsonl"}
    repo = (SAVED / "repo.txt").read_text(encoding="utf-8").strip()
    assert verify.gh_verify(SAVED / "model.onnx", repo, **how) is True
    assert verify.gh_verify(SAVED / "model.onnx", repo, source_ref="refs/heads/other", **how) is False


def test_changed_bundle(tmp_path):
    named, objects = registry()
    objects[f"models/triage-clf/{named}/attestation-model-{sha256_hex(BUNDLE)}.jsonl"] = b"other"
    assert refused_by(tmp_path, named, objects,
                      attested_by(GOOD, manifest_of(objects))) == "attestation_sha256"


def test_a_refused_model_never_reaches_a_package(tmp_path):
    named, objects = registry()
    env = {"WORK_DIR": str(tmp_path), "REGISTRY_BUCKET": "reg"}
    job = jobs.Job(env, None, attested_by())

    class Deps:
        store = Store(objects)

    with pytest.raises(verify.Rejected):
        job.verify(Deps, [named], "d" * 64)
    with pytest.raises(ReleaseError, match="verified"):
        job.build(named)
