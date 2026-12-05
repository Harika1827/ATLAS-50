"""Canonical SHA-256 hash chaining utilities for audit records."""

from datetime import datetime, timezone
import hashlib
import json
from typing import Any


GENESIS_HASH = "0" * 64


def normalize_timestamp_iso(dt: datetime) -> str:
    """Normalize timestamp to UTC ISO-8601 without microseconds for cross-DB stability."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def compute_record_hash(
    *,
    sequence_number: int,
    record_id: str,
    previous_hash: str,
    event_type: str,
    client_id: int | None,
    proposal_id: str | None,
    actor: str,
    decision: str,
    policy_version: str,
    evidence_json: dict[str, Any],
    created_at: datetime,
) -> str:
    """Compute deterministic SHA-256 hash over all immutable fields of an audit entry."""
    canonical_evidence = json.dumps(evidence_json or {}, sort_keys=True, separators=(",", ":"), default=str)
    ts = normalize_timestamp_iso(created_at)
    payload = "|".join([
        str(sequence_number),
        record_id,
        previous_hash,
        event_type,
        "" if client_id is None else str(client_id),
        "" if proposal_id is None else proposal_id,
        actor,
        decision,
        policy_version,
        canonical_evidence,
        ts,
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
