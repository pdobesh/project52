"""Checks before a model file is loaded (plan steps 8 and 16), and the rebuild count."""
import importlib.util
import re
import subprocess
from collections import Counter
from pathlib import Path

from .common import sha256_hex

WORKFLOW = ".github/workflows/model-release.yml"


# gh exits 1 for a refusal and for a failed request alike, so the message decides.
# Anything not recognised as a refusal is a tool error: it stops the job all the same.
TRANSPORT_ERRORS = re.compile(
    r"dial tcp|error connecting|no such host|connection (refused|reset)|timeout|timed out|deadline exceeded"
    r"|\btls\b|x509: certificate signed|proxyconnect|unexpected eof|rate limit|http (401|403|429|5\d\d)"
    r"|tuf client", re.IGNORECASE)
REFUSALS = re.compile(
    r"no attestations? found|verification failed|verifying with issuer|failed to verify certificate identity"
    r"|expected \w+ to be .+, got", re.IGNORECASE)


class ToolError(Exception):
    """gh could not run or could not decide; this is not a rejection."""


class Rejected(Exception):
    def __init__(self, check, detail=""):
        super().__init__(f"{check}: {detail}")
        self.check = check


def _is_pickle(data):
    path = Path(__file__).resolve().parents[1] / "tools" / "mask_evidence.py"
    spec = importlib.util.spec_from_file_location("b17_mask_evidence", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_pickle(data)


def gh_verify(path, repo, source_ref="refs/heads/main", bundle=None, trusted_root=None,
              runner=subprocess.run):
    """True when gh accepts the attestation, False when it rejects it."""
    command = ["gh", "attestation", "verify", str(path), "-R", repo,
               "--signer-workflow", f"{repo}/{WORKFLOW}", "--source-ref", source_ref]
    if bundle:
        command += ["--bundle", str(bundle)]
    if trusted_root:
        command += ["--custom-trusted-root", str(trusted_root)]
    try:
        done = runner(command, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ToolError(str(error)) from error
    if done.returncode == 0:
        return True
    message = done.stderr or ""
    if done.returncode == 1 and not TRANSPORT_ERRORS.search(message) and REFUSALS.search(message):
        return False
    raise ToolError(f"gh exit code {done.returncode}")


def verify_release(model_path, manifest_path, manifest, expected_sha256, attested,
                   model_bundle_path=None):
    """Pickle, digest and both attestations; attested(path) returns True or False."""
    data = Path(model_path).read_bytes()
    if _is_pickle(data):
        raise Rejected("pickle")
    digest = sha256_hex(data)
    if digest != expected_sha256 or digest != manifest["artefact_sha256"]:
        raise Rejected("digest")
    if not attested(model_path):
        raise Rejected("model_attestation")
    if not attested(manifest_path):
        raise Rejected("manifest_attestation")
    if model_bundle_path is not None:
        if sha256_hex(Path(model_bundle_path).read_bytes()) != manifest["attestation_sha256"]:
            raise Rejected("attestation_sha256")
    return digest


def rebuild_summary(builds):
    """builds: dicts with canonical_sha256, artefact_sha256 and cpu; counts of agreement."""
    summary = {"n": len(builds)}
    for field in ("canonical_sha256", "artefact_sha256"):
        counts = Counter(build[field] for build in builds)
        summary[f"{field}_agree"] = max(counts.values()) if counts else 0
    summary["cpus"] = sorted({build["cpu"] for build in builds})
    return summary
