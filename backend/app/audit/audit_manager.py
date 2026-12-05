"""Append-only audit manager and full hash-chain integrity verifier."""

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.audit.hash_chain import GENESIS_HASH, compute_record_hash
from app.database.models import AuditLog


class AuditManager:
    """Appends tamper-evident SHA-256 hash-chained records and verifies ledger integrity.

    Limitation documented in docs/known_limitations.md:
        Software-level hash chaining detects database tampering, deletions, and
        reordering in the stored chain, assuming the verification code and DB
        access controls are intact. External anchoring (WORM storage/HSM) would
        be needed to protect against a compromised host root deleting & rehashing
        the entire table from sequence 1.
    """

    def append_event(
        self,
        db: Session,
        *,
        event_type: str,
        actor: str,
        decision: str,
        policy_version: str = "v1.0.0",
        client_id: int | None = None,
        proposal_id: str | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> AuditLog:
        last = (
            db.query(AuditLog)
            .order_by(AuditLog.sequence_number.desc(), AuditLog.id.desc())
            .first()
        )
        seq = (last.sequence_number + 1) if last else 1
        prev_hash = last.current_hash if last else GENESIS_HASH
        record_id = f"AUD-{uuid.uuid4().hex[:14].upper()}"
        created_at = datetime.now(timezone.utc).replace(microsecond=0)
        evidence_payload = evidence or {}

        cur_hash = compute_record_hash(
            sequence_number=seq,
            record_id=record_id,
            previous_hash=prev_hash,
            event_type=event_type,
            client_id=client_id,
            proposal_id=proposal_id,
            actor=actor,
            decision=decision,
            policy_version=policy_version,
            evidence_json=evidence_payload,
            created_at=created_at,
        )

        entry = AuditLog(
            record_id=record_id,
            sequence_number=seq,
            previous_hash=prev_hash,
            current_hash=cur_hash,
            event_type=event_type,
            client_id=client_id,
            proposal_id=proposal_id,
            actor=actor,
            decision=decision,
            policy_version=policy_version,
            evidence_json=evidence_payload,
            created_at=created_at,
        )
        db.add(entry)
        db.flush()
        return entry

    def verify_chain(self, db: Session) -> dict[str, Any]:
        """Verify sequential numbering, previous_hash linkage, and SHA-256 recomputation."""
        records = (
            db.query(AuditLog)
            .order_by(AuditLog.id.asc())
            .all()
        )
        if not records:
            return {
                "valid": True,
                "checked_records": 0,
                "broken_at_sequence": None,
                "broken_record_id": None,
                "reason": None,
            }

        expected_prev = GENESIS_HASH
        expected_seq = 1

        for rec in records:
            if rec.sequence_number != expected_seq:
                return {
                    "valid": False,
                    "checked_records": expected_seq - 1,
                    "broken_at_sequence": rec.sequence_number,
                    "broken_record_id": rec.record_id,
                    "reason": (
                        f"Sequence gap or reordering detected: expected sequence {expected_seq}, "
                        f"found {rec.sequence_number}"
                    ),
                }

            if rec.previous_hash != expected_prev:
                return {
                    "valid": False,
                    "checked_records": expected_seq - 1,
                    "broken_at_sequence": rec.sequence_number,
                    "broken_record_id": rec.record_id,
                    "reason": (
                        f"Hash chain link broken at sequence {rec.sequence_number}: "
                        f"previous_hash mismatch"
                    ),
                }

            recomputed = compute_record_hash(
                sequence_number=rec.sequence_number,
                record_id=rec.record_id,
                previous_hash=rec.previous_hash,
                event_type=rec.event_type,
                client_id=rec.client_id,
                proposal_id=rec.proposal_id,
                actor=rec.actor,
                decision=rec.decision,
                policy_version=rec.policy_version,
                evidence_json=rec.evidence_json or {},
                created_at=rec.created_at,
            )
            if recomputed != rec.current_hash:
                return {
                    "valid": False,
                    "checked_records": expected_seq - 1,
                    "broken_at_sequence": rec.sequence_number,
                    "broken_record_id": rec.record_id,
                    "reason": f"Payload hash mismatch at sequence {rec.sequence_number} (tampered record)",
                }

            expected_prev = rec.current_hash
            expected_seq += 1

        return {
            "valid": True,
            "checked_records": len(records),
            "broken_at_sequence": None,
            "broken_record_id": None,
            "reason": None,
        }
