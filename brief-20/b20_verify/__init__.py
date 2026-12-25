"""Verification layer of Brief 20: named checks on an executed analysis, before it is delivered."""
from .api import InfraError, VerifyError, VerifyResult, verify

__all__ = ["InfraError", "VerifyError", "VerifyResult", "verify"]
