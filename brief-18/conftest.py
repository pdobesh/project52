"""Checks of the offline job. ci/offline.sh sets B18_OFFLINE; a plain pytest run at a desk skips them."""

import importlib.util
import os
import sys

import pytest

# Set by GitHub when a job may ask for an ID token.
TOKEN_VARIABLES = ("ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_ID_TOKEN_REQUEST_TOKEN")


def offline_findings(environ, version, find_spec=importlib.util.find_spec) -> list[str]:
    """What the offline job must not have. Names of variables only, never a value."""
    found = [f"the variable {name} is set" for name in sorted(environ)
             if name.startswith("AWS_") or name in TOKEN_VARIABLES]
    found += [f"{module} is installed" for module in ("boto3", "botocore") if find_spec(module)]
    if tuple(version[:2]) != (3, 12):
        found.append("Python is not 3.12")
    return found


def pytest_sessionstart(session):
    if os.environ.get("B18_OFFLINE") == "1":
        found = offline_findings(os.environ, sys.version_info)
        if found:
            pytest.exit("offline job: " + "; ".join(found), returncode=2)
