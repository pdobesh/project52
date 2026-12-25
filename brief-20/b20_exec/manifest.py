"""Compose and validate one ``sandbox-run/v1``. Used by the ``local`` backend and by the analyst."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import canon

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "contracts" / "sandbox-run-v1.schema.json"


class ManifestError(ValueError):
    pass


@lru_cache(maxsize=1)
def _validator():
    import jsonschema

    return jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))


def validate(manifest: dict) -> dict:
    """The schema and the two rules it cannot express. Returns the manifest."""
    errors = [f"{e.json_path}: {e.validator}" for e in _validator().iter_errors(manifest)]
    if errors:
        raise ManifestError("; ".join(sorted(errors)[:5]))
    relations = {entry["relation"] for entry in manifest["inputs"]}
    if len(relations) > 1:
        raise ManifestError("inputs name different relations")
    if manifest["replay_ok"] is not None and relations != {"replay"}:
        raise ManifestError("replay_ok is filled only for the relation replay")
    return manifest


def _outputs(result_vars, run_log) -> list[dict]:
    out = []
    for name, value in (("result_vars", result_vars), ("run_log", run_log)):
        if value is not None:
            data = canon.canonical_bytes(value)
            out.append({"name": name, "sha256": canon.sha256_hex(data), "bytes": len(data)})
    return out


def build(*, exec_id, run_id, question_id, backend, package_sha256, python_version, model_id,
          prompt_sha256, contract_sha256, executor_contract_sha256, code_sha256, inputs, seeds,
          duration_ms, peak_memory_mb, exit_status, stdout, stdout_truncated, result_vars, run_log,
          replay_ok) -> dict:
    """``stdout`` and ``run_log`` are given as they are returned; the manifest keeps their hashes."""
    result_vars = result_vars if exit_status == "ok" else None
    return validate({
        "exec_id": exec_id, "run_id": run_id, "question_id": question_id, "backend": backend,
        "package_sha256": package_sha256, "python_version": python_version, "model_id": model_id,
        "prompt_sha256": prompt_sha256, "contract_sha256": contract_sha256,
        "executor_contract_sha256": executor_contract_sha256, "code_sha256": code_sha256,
        "inputs": list(inputs), "seeds": list(seeds), "duration_ms": duration_ms,
        "peak_memory_mb": peak_memory_mb, "exit_status": exit_status,
        "stdout_sha256": canon.sha256_hex((stdout or "").encode("utf-8")),
        "stdout_truncated": stdout_truncated, "outputs": _outputs(result_vars, run_log),
        "result_vars": result_vars, "replay_ok": replay_ok,
    })


def manifest_bytes(manifest: dict) -> bytes:
    """Written as it is, without rounding: the numbers were rounded when it was composed."""
    text = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)
    return (text + "\n").encode("ascii")
