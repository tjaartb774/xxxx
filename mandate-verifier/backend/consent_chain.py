"""Tamper-evident consent audit chain.

Each step in a Service 1 capture session contributes to a rolling SHA-256 hash:

    chain_hash[0] = sha256("init|<flow_slug>|<session_token>")
    chain_hash[N] = sha256(chain_hash[N-1] + "|" + step_label + "|" + step_payload)

If anyone (R-Tech included) modifies any step's recorded text or timestamp later,
recomputing the chain produces a different final hash, which exposes the tampering.

Steps that contribute, in canonical order:
    1. "privacy_disclosure"    — text shown + ack timestamp + IP
    2. "biometric_notice"      — text shown + ack timestamp + IP (only if biometric capture)
    3. "mandate_authorisation" — text shown + auth timestamp + IP
    4. "signing_artifact"      — signature_hash | otp_id | voice_recording_hash + timestamp
    5. "submission"            — mandate_hash + timestamp

The final chain_hash is what gets webhooked to the customer and persisted in
CaptureEvent.audit_chain_hash. The customer can independently re-verify by
recomputing the chain from the webhook payload — provided we send each step's
canonical record alongside.
"""
import hashlib
import json
from datetime import datetime
from typing import Optional


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def init_chain(flow_slug: str, session_token: str, started_at: datetime) -> str:
    """Initialise the chain at session start. Idempotent given same inputs."""
    seed = f"init|{flow_slug}|{session_token}|{started_at.isoformat()}Z"
    return _sha(seed.encode("utf-8"))


def step(prev_hash: str, label: str, payload: dict) -> str:
    """Add a step to the chain. Payload is canonicalised with sort_keys for determinism."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    combined = f"{prev_hash}|{label}|{canonical}"
    return _sha(combined.encode("utf-8"))


def verify_chain(steps: list[dict], expected_hash: str, flow_slug: str,
                  session_token: str, started_at: datetime) -> bool:
    """Re-derive the chain from the recorded steps and confirm it matches.
    `steps` is a list of {label, payload} dicts in canonical order."""
    h = init_chain(flow_slug, session_token, started_at)
    for s in steps:
        h = step(h, s["label"], s["payload"])
    return h == expected_hash
