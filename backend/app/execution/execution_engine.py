"""Atomic, idempotent simulated trade execution engine."""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
import uuid

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.compliance.authorization import PreTradeAuthorizationGateway
from app.database.models import (
    Asset,
    ComplianceDecision,
    Holding,
    HumanReview,
    MarketPrice,
    OptimizationProposal,
    Portfolio,
    Transaction,
)
from app.database.session import atomic_transaction
from app.execution.idempotency import derive_trade_idempotency_key, find_existing_transactions_by_proposal
from app.execution.reconciliation import reconcile_portfolio


class ExecutionError(Exception):
    """Raised when execution is blocked by authorization, concurrency, or invariant checks."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class ExecutionOutcome:
    proposal_id: str
    client_id: int
    status: str
    idempotent_replay: bool
    transactions: list[Transaction] = field(default_factory=list)
    reconciliation: dict[str, Any] = field(default_factory=dict)


def _q6(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


class ExecutionEngine:
    """Executes only authorized proposals inside atomic, OCC-protected DB transactions."""

    def __init__(self):
        self.gateway = PreTradeAuthorizationGateway()
        self.audit = AuditManager()

    def _latest_prices_and_assets(self, db: Session) -> tuple[dict[str, Asset], dict[str, Decimal]]:
        assets = db.query(Asset).all()
        asset_map = {a.symbol: a for a in assets}
        prices: dict[str, Decimal] = {}
        for a in assets:
            latest = (
                db.query(MarketPrice)
                .filter(MarketPrice.asset_id == a.id)
                .order_by(MarketPrice.sim_day.desc(), MarketPrice.id.desc())
                .first()
            )
            prices[a.symbol] = latest.close_price if latest else a.initial_price
        return asset_map, prices

    def execute_proposal(
        self,
        db: Session,
        proposal_id: str,
        request_idempotency_key: str | None = None,
        actor: str = "EXECUTION_AGENT",
    ) -> ExecutionOutcome:
        proposal = (
            db.query(OptimizationProposal)
            .filter(OptimizationProposal.proposal_id == proposal_id)
            .first()
        )
        if not proposal:
            raise ExecutionError("PROPOSAL_NOT_FOUND", f"Proposal '{proposal_id}' not found.", 404)

        # Idempotent replay check before doing anything
        existing_txs = find_existing_transactions_by_proposal(db, proposal_id)
        if proposal.status == "EXECUTED" or existing_txs:
            portfolio = db.query(Portfolio).filter(Portfolio.client_id == proposal.client_id).first()
            rec = reconcile_portfolio(db, portfolio) if portfolio else {}
            return ExecutionOutcome(
                proposal_id=proposal_id,
                client_id=proposal.client_id,
                status="EXECUTED",
                idempotent_replay=True,
                transactions=existing_txs,
                reconciliation=rec,
            )

        base_idem_key = request_idempotency_key or proposal.idempotency_key

        # Also check if the exact proposal already has executed transactions
        if request_idempotency_key:
            existing_by_key = (
                db.query(Transaction)
                .filter(Transaction.proposal_id == proposal_id)
                .all()
            )
            if existing_by_key:
                portfolio = db.query(Portfolio).filter(Portfolio.client_id == proposal.client_id).first()
                rec = reconcile_portfolio(db, portfolio) if portfolio else {}
                return ExecutionOutcome(
                    proposal_id=proposal_id,
                    client_id=proposal.client_id,
                    status="EXECUTED",
                    idempotent_replay=True,
                    transactions=existing_by_key,
                    reconciliation=rec,
                )

        if proposal.status in ("FAILED", "REJECTED"):
            raise ExecutionError(
                "PROPOSAL_REJECTED",
                f"Proposal '{proposal_id}' has status '{proposal.status}' and cannot be executed.",
                403,
            )

        # Authorization verification: must have ComplianceDecision
        latest_decision = (
            db.query(ComplianceDecision)
            .filter(ComplianceDecision.proposal_id == proposal_id)
            .order_by(ComplianceDecision.id.desc())
            .first()
        )
        if not latest_decision:
            raise ExecutionError(
                "UNVERIFIED_PROPOSAL",
                f"Proposal '{proposal_id}' has no ComplianceDecision; execution denied.",
                403,
            )

        if latest_decision.outcome == "REJECT":
            raise ExecutionError(
                "COMPLIANCE_REJECTED",
                f"Proposal '{proposal_id}' was rejected by Compliance Gateway.",
                403,
            )

        if latest_decision.outcome == "PENDING":
            raise ExecutionError(
                "PENDING_VERIFICATION",
                f"Proposal '{proposal_id}' is pending required market/policy verification.",
                409,
            )

        if latest_decision.outcome == "ESCALATE":
            review = (
                db.query(HumanReview)
                .filter(HumanReview.proposal_id == proposal_id)
                .order_by(HumanReview.id.desc())
                .first()
            )
            if not review or review.action != "APPROVE":
                raise ExecutionError(
                    "HUMAN_APPROVAL_REQUIRED",
                    f"Proposal '{proposal_id}' is escalated and awaits human reviewer approval.",
                    403,
                )

        # Atomic execution + pre-execution revalidation + OCC
        try:
            with atomic_transaction(db):
                # Re-fetch proposal & portfolio inside transaction
                prop = (
                    db.query(OptimizationProposal)
                    .filter(OptimizationProposal.proposal_id == proposal_id)
                    .first()
                )
                if prop.status == "EXECUTED":
                    existing = find_existing_transactions_by_proposal(db, proposal_id)
                    port = db.query(Portfolio).filter(Portfolio.client_id == prop.client_id).first()
                    return ExecutionOutcome(
                        proposal_id=proposal_id,
                        client_id=prop.client_id,
                        status="EXECUTED",
                        idempotent_replay=True,
                        transactions=existing,
                        reconciliation=reconcile_portfolio(db, port) if port else {},
                    )

                port_query = db.query(Portfolio).filter(Portfolio.client_id == prop.client_id)
                if db.bind is not None and db.bind.dialect.name != "sqlite":
                    port_query = port_query.with_for_update()
                portfolio = port_query.first()
                if not portfolio:
                    raise ExecutionError("PORTFOLIO_NOT_FOUND", "Client portfolio not found.", 404)

                expected_version = portfolio.version

                # Revalidate constraints against live portfolio state right before execution
                reval, _ = self.gateway.verify_proposal(db, prop, persist=False)
                if reval.outcome == "REJECT":
                    prop.status = "REJECTED"
                    self.audit.append_event(
                        db,
                        event_type="REJECTION",
                        actor=actor,
                        decision="REJECT",
                        policy_version=reval.policy_version,
                        client_id=prop.client_id,
                        proposal_id=prop.proposal_id,
                        evidence={"reason": "Pre-execution revalidation failed", "violations": reval.violations},
                    )
                    raise ExecutionError(
                        "PRE_EXECUTION_REVALIDATION_FAILED",
                        reval.explanation,
                        403,
                    )

                asset_map, prices_map = self._latest_prices_and_assets(db)
                tx_bps = Decimal(str(portfolio.client.constraints.tx_cost_bps if portfolio.client and portfolio.client.constraints else 10))
                tx_rate = tx_bps / Decimal("10000")

                holdings_by_sym: dict[str, Holding] = {}
                for h in portfolio.holdings:
                    if h.asset:
                        holdings_by_sym[h.asset.symbol] = h

                ordered_trades = sorted(
                    prop.proposed_trades or [],
                    key=lambda t: 0 if str(t.get("side", "")).upper() == "SELL" else 1,
                )

                created_txs: list[Transaction] = []
                cash = Decimal(str(portfolio.cash_balance))

                for idx, tr in enumerate(ordered_trades):
                    sym = str(tr["symbol"])
                    side = str(tr["side"]).upper()
                    qty = _q6(Decimal(str(tr["quantity"])))
                    if qty <= Decimal("0"):
                        raise ExecutionError("INVALID_QUANTITY", f"Trade quantity must be positive for {sym}.", 400)
                    if sym not in asset_map:
                        raise ExecutionError("UNKNOWN_ASSET", f"Unknown asset '{sym}'.", 400)

                    asset = asset_map[sym]
                    px = _q6(prices_map[sym])
                    gross = _q6(qty * px)
                    cost = _q6(gross * tx_rate)

                    if side == "SELL":
                        holding = holdings_by_sym.get(sym)
                        if not holding or holding.quantity < qty:
                            raise ExecutionError(
                                "INSUFFICIENT_HOLDINGS",
                                f"Cannot sell {qty} {sym}; held {holding.quantity if holding else 0}.",
                                400,
                            )
                        holding.quantity = _q6(holding.quantity - qty)
                        holding.version += 1
                        net = _q6(gross - cost)
                        cash = _q6(cash + net)
                    elif side == "BUY":
                        net = _q6(gross + cost)
                        if cash < net:
                            raise ExecutionError(
                                "INSUFFICIENT_CASH",
                                f"Insufficient cash (${cash:.2f}) to buy {qty} {sym} (${net:.2f}).",
                                400,
                            )
                        cash = _q6(cash - net)
                        holding = holdings_by_sym.get(sym)
                        if not holding:
                            holding = Holding(
                                portfolio_id=portfolio.id,
                                asset_id=asset.id,
                                asset=asset,
                                quantity=qty,
                                average_cost=px,
                                market_value=gross,
                                weight=Decimal("0"),
                                version=1,
                            )
                            db.add(holding)
                            holdings_by_sym[sym] = holding
                        else:
                            prev_val = holding.quantity * holding.average_cost
                            new_qty = _q6(holding.quantity + qty)
                            holding.average_cost = _q6((prev_val + gross) / new_qty) if new_qty > 0 else px
                            holding.quantity = new_qty
                            holding.version += 1
                    else:
                        raise ExecutionError("INVALID_SIDE", f"Unsupported trade side '{side}'.", 400)

                    leg_idem = derive_trade_idempotency_key(base_idem_key, prop.proposal_id, idx, sym, side)
                    tx_row = Transaction(
                        transaction_id=f"TX-{uuid.uuid4().hex[:12].upper()}",
                        client_id=prop.client_id,
                        proposal_id=prop.proposal_id,
                        authorization_id=latest_decision.decision_id,
                        asset_id=asset.id,
                        side=side,
                        quantity=qty,
                        execution_price=px,
                        gross_amount=gross,
                        transaction_cost=cost,
                        net_amount=net,
                        idempotency_key=leg_idem,
                        status="EXECUTED",
                    )
                    db.add(tx_row)
                    created_txs.append(tx_row)

                # Revalue all holdings and total portfolio value
                total_asset_val = Decimal("0")
                for sym, h in holdings_by_sym.items():
                    px = prices_map.get(sym, h.average_cost)
                    h.market_value = _q6(h.quantity * px)
                    total_asset_val += h.market_value

                total_val = _q6(cash + total_asset_val)
                for sym, h in holdings_by_sym.items():
                    h.weight = _q6(h.market_value / total_val) if total_val > 0 else Decimal("0")

                if cash < Decimal("0"):
                    raise ExecutionError("NEGATIVE_CASH_INVARIANT", "Cash balance cannot be negative.", 409)

                db.flush()

                # OCC version check & update on portfolios row
                res = db.execute(
                    update(Portfolio)
                    .where(Portfolio.id == portfolio.id, Portfolio.version == expected_version)
                    .values(
                        cash_balance=cash,
                        total_value=total_val,
                        unrealized_pnl=_q6(total_val - portfolio.initial_capital),
                        version=expected_version + 1,
                    )
                )
                if res.rowcount != 1:
                    raise ExecutionError(
                        "CONCURRENCY_CONFLICT",
                        "Concurrent portfolio modification detected; execution aborted safely.",
                        409,
                    )

                db.refresh(portfolio)
                db.expire(portfolio, ["holdings"])

                rec = reconcile_portfolio(db, portfolio, prices_override=prices_map)
                if not rec["reconciled"]:
                    raise ExecutionError(
                        "RECONCILIATION_FAILURE",
                        f"Post-trade reconciliation failed: discrepancy={rec['discrepancy']}",
                        500,
                    )

                prop.status = "EXECUTED"
                self.audit.append_event(
                    db,
                    event_type="EXECUTION",
                    actor=actor,
                    decision="EXECUTED",
                    policy_version=latest_decision.policy_version,
                    client_id=prop.client_id,
                    proposal_id=prop.proposal_id,
                    evidence={
                        "authorization_id": latest_decision.decision_id,
                        "transaction_ids": [t.transaction_id for t in created_txs],
                        "trade_count": len(created_txs),
                        "cash_balance": str(cash),
                        "total_value": str(total_val),
                    },
                )

                return ExecutionOutcome(
                    proposal_id=prop.proposal_id,
                    client_id=prop.client_id,
                    status="EXECUTED",
                    idempotent_replay=False,
                    transactions=created_txs,
                    reconciliation=rec,
                )
        except IntegrityError as exc:
            # Unique idempotency key collision under concurrent submit -> replay safely
            existing = find_existing_transactions_by_proposal(db, proposal_id)
            if existing:
                port = db.query(Portfolio).filter(Portfolio.client_id == proposal.client_id).first()
                return ExecutionOutcome(
                    proposal_id=proposal_id,
                    client_id=proposal.client_id,
                    status="EXECUTED",
                    idempotent_replay=True,
                    transactions=existing,
                    reconciliation=reconcile_portfolio(db, port) if port else {},
                )
            raise ExecutionError("INTEGRITY_ERROR", f"Execution integrity error: {exc}", 409) from exc
