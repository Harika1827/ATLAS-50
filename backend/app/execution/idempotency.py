"""Idempotency key generation and lookup helpers."""

import hashlib
from sqlalchemy.orm import Session

from app.database.models import Transaction


def derive_trade_idempotency_key(base_key: str, proposal_id: str, idx: int, symbol: str, side: str) -> str:
    """Create a deterministic per-leg idempotency key from the request key."""
    raw = f"{base_key}:{proposal_id}:{idx}:{symbol}:{side}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"IDEM-{digest}"


def find_existing_transactions_by_proposal(db: Session, proposal_id: str) -> list[Transaction]:
    return (
        db.query(Transaction)
        .filter(Transaction.proposal_id == proposal_id)
        .order_by(Transaction.id.asc())
        .all()
    )
