"""Deterministic 12-check Compliance Policy Engine.

AI agents MUST NOT override decisions from this module.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any


@dataclass
class PolicyEvaluationResult:
    outcome: str  # ALLOW | REJECT | ESCALATE | PENDING
    policy_version: str
    checks_passed: list[str] = field(default_factory=list)
    violations: list[dict[str, Any]] = field(default_factory=list)
    explanation: str = ""


class DeterministicPolicyEngine:
    """Evaluates proposed transactions against all 12 deterministic compliance checks."""

    def evaluate(
        self,
        *,
        client_active: bool,
        client_id: int,
        proposal_id: str,
        proposal_client_id: int,
        solver_status: str,
        expires_at: datetime,
        idempotency_key: str,
        already_executed: bool,
        cash_balance: Decimal,
        holdings_qty: dict[str, Decimal],
        current_prices: dict[str, Decimal],
        proposed_weights: dict[str, float],
        proposed_trades: list[dict[str, Any]],
        constraints_cfg: dict[str, Any],
        liquidity_scores: dict[str, float],
        policy_version: str,
        risk_alert_level: str = "LOW",
        now: datetime | None = None,
    ) -> PolicyEvaluationResult:
        now_dt = now or datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=timezone.utc)

        checks_passed: list[str] = []
        hard_violations: list[dict[str, Any]] = []
        escalation_flags: list[dict[str, Any]] = []
        pending_reasons: list[dict[str, Any]] = []

        # 1. Client identity & 10. Client authorization
        if client_active and client_id == proposal_client_id:
            checks_passed.append("1_CLIENT_IDENTITY")
            checks_passed.append("10_CLIENT_AUTHORIZATION")
        else:
            hard_violations.append({
                "check": "1_CLIENT_IDENTITY",
                "severity": "HARD",
                "detail": "Client is inactive or proposal client_id mismatch.",
            })

        # 2. Proposal identity & solver validity
        if proposal_id and solver_status == "OPTIMAL":
            checks_passed.append("2_PROPOSAL_IDENTITY")
        else:
            hard_violations.append({
                "check": "2_PROPOSAL_IDENTITY",
                "severity": "HARD",
                "detail": f"Proposal solver status '{solver_status}' is not OPTIMAL.",
            })

        # 3. Proposal freshness
        if expires_at > now_dt:
            checks_passed.append("3_PROPOSAL_FRESHNESS")
        else:
            hard_violations.append({
                "check": "3_PROPOSAL_FRESHNESS",
                "severity": "HARD",
                "detail": f"Proposal expired at {expires_at.isoformat()}.",
            })

        # 11. Policy version
        if policy_version:
            checks_passed.append("11_POLICY_VERSION")
        else:
            pending_reasons.append({
                "check": "11_POLICY_VERSION",
                "severity": "PENDING",
                "detail": "Active policy version unavailable.",
            })

        # 12. Idempotency key
        if idempotency_key and not already_executed:
            checks_passed.append("12_IDEMPOTENCY_KEY")
        else:
            hard_violations.append({
                "check": "12_IDEMPOTENCY_KEY",
                "severity": "HARD",
                "detail": "Missing idempotency key or proposal already executed.",
            })

        # Verify market prices exist for all involved symbols
        involved_syms = set(holdings_qty.keys()) | {t.get("symbol", "") for t in proposed_trades} | set(proposed_weights.keys())
        missing_prices = [s for s in involved_syms if s and current_prices.get(s, Decimal("0")) <= Decimal("0")]
        if missing_prices:
            pending_reasons.append({
                "check": "MARKET_PRICE_VERIFICATION",
                "severity": "PENDING",
                "detail": f"Missing or stale prices for assets: {sorted(missing_prices)}",
            })

        # Simulate trade execution step-by-step for Checks 4, 5, 6, 7, 8
        restricted = set(constraints_cfg.get("restricted_assets", []))
        permitted = set(constraints_cfg.get("permitted_assets", []))
        max_exposure = Decimal(str(constraints_cfg.get("max_single_asset_exposure", "0.40")))
        min_liquidity = Decimal(str(constraints_cfg.get("min_liquidity_ratio", "0.10")))
        max_tx_val = Decimal(str(constraints_cfg.get("max_transaction_value", "250000")))

        sim_cash = Decimal(str(cash_balance))
        sim_holdings = {k: Decimal(str(v)) for k, v in holdings_qty.items()}

        restricted_breach = False
        tx_size_escalate = False
        negative_qty_breach = False
        oversell_breach = False

        # Process SELLs first, then BUYs (matching ExecutionEngine order)
        ordered_trades = sorted(
            proposed_trades,
            key=lambda t: 0 if str(t.get("side", "")).upper() == "SELL" else 1,
        )

        total_turnover = Decimal("0")
        for tr in ordered_trades:
            sym = str(tr.get("symbol", ""))
            side = str(tr.get("side", "")).upper()
            qty = Decimal(str(tr.get("quantity", "0")))
            px = current_prices.get(sym, Decimal(str(tr.get("estimated_price", "0"))))
            cost = Decimal(str(tr.get("estimated_cost", "0")))

            if qty <= Decimal("0") or px <= Decimal("0"):
                negative_qty_breach = True
                hard_violations.append({
                    "check": "TRADE_QUANTITY_POSITIVE",
                    "severity": "HARD",
                    "detail": f"Invalid non-positive quantity/price for {sym}: qty={qty}, px={px}",
                })
                continue

            gross = qty * px
            total_turnover += gross

            if gross > max_tx_val:
                tx_size_escalate = True
                escalation_flags.append({
                    "check": "8_MAX_TRANSACTION_SIZE",
                    "severity": "ESCALATE",
                    "detail": f"{side} {sym} notional ${gross:,.2f} exceeds auto-approval limit ${max_tx_val:,.2f}",
                })

            if side == "BUY":
                if sym in restricted or (permitted and sym not in permitted):
                    restricted_breach = True
                    hard_violations.append({
                        "check": "6_RESTRICTED_ASSETS",
                        "severity": "HARD",
                        "detail": f"Attempted BUY of restricted/unpermitted asset '{sym}'",
                    })
                sim_cash -= (gross + cost)
                sim_holdings[sym] = sim_holdings.get(sym, Decimal("0")) + qty
            elif side == "SELL":
                owned = sim_holdings.get(sym, Decimal("0"))
                if qty > owned + Decimal("0.000001"):
                    oversell_breach = True
                    hard_violations.append({
                        "check": "HOLDING_SUFFICIENCY",
                        "severity": "HARD",
                        "detail": f"SELL quantity {qty} for {sym} exceeds held quantity {owned}",
                    })
                sim_cash += (gross - cost)
                sim_holdings[sym] = max(Decimal("0"), owned - qty)
            else:
                hard_violations.append({
                    "check": "TRADE_SIDE",
                    "severity": "HARD",
                    "detail": f"Unknown trade side '{side}'",
                })

        # 4. Available cash
        if sim_cash >= Decimal("0") and not oversell_breach:
            checks_passed.append("4_AVAILABLE_CASH")
        elif sim_cash < Decimal("0"):
            hard_violations.append({
                "check": "4_AVAILABLE_CASH",
                "severity": "HARD",
                "detail": f"Post-trade cash balance would become negative (${sim_cash:,.2f})",
            })

        # 6. Also check proposed_weights for restricted assets
        for sym, w in proposed_weights.items():
            if (sym in restricted or (permitted and sym not in permitted)) and float(w) > 1e-4:
                restricted_breach = True
                hard_violations.append({
                    "check": "6_RESTRICTED_ASSETS",
                    "severity": "HARD",
                    "detail": f"Proposed weight {w:.2%} allocates to restricted asset '{sym}'",
                })
        if not restricted_breach:
            checks_passed.append("6_RESTRICTED_ASSETS")

        # Compute post-trade total value, exposures, and liquidity
        post_asset_vals: dict[str, Decimal] = {}
        total_asset_val = Decimal("0")
        for sym, qty in sim_holdings.items():
            if qty > Decimal("0") and sym in current_prices:
                v = qty * current_prices[sym]
                post_asset_vals[sym] = v
                total_asset_val += v

        post_total_val = max(Decimal("0"), sim_cash) + total_asset_val

        # 5. Asset exposure
        exposure_ok = True
        if post_total_val > Decimal("0"):
            for sym, val in post_asset_vals.items():
                weight = val / post_total_val
                if weight > max_exposure + Decimal("0.005"):
                    exposure_ok = False
                    hard_violations.append({
                        "check": "5_ASSET_EXPOSURE",
                        "severity": "HARD",
                        "detail": f"Post-trade {sym} exposure {float(weight):.2%} exceeds max {float(max_exposure):.2%}",
                    })
        for sym, w in proposed_weights.items():
            if Decimal(str(w)) > max_exposure + Decimal("0.005"):
                exposure_ok = False
                hard_violations.append({
                    "check": "5_ASSET_EXPOSURE",
                    "severity": "HARD",
                    "detail": f"Proposed {sym} weight {w:.2%} exceeds max {float(max_exposure):.2%}",
                })
        if exposure_ok:
            checks_passed.append("5_ASSET_EXPOSURE")

        # 7. Minimum liquidity
        if post_total_val > Decimal("0"):
            liq_numerator = max(Decimal("0"), sim_cash)
            for sym, val in post_asset_vals.items():
                score = Decimal(str(liquidity_scores.get(sym, 0.85)))
                liq_numerator += val * score
            post_liq = liq_numerator / post_total_val
            if post_liq + Decimal("0.002") >= min_liquidity:
                checks_passed.append("7_MIN_LIQUIDITY")
            else:
                hard_violations.append({
                    "check": "7_MIN_LIQUIDITY",
                    "severity": "HARD",
                    "detail": f"Post-trade liquidity {float(post_liq):.2%} below minimum {float(min_liquidity):.2%}",
                })

        # 8. Max transaction size pass check
        if not tx_size_escalate and not negative_qty_breach:
            checks_passed.append("8_MAX_TRANSACTION_SIZE")

        # 9. Portfolio allocation totals
        if proposed_weights:
            w_sum = sum(float(v) for v in proposed_weights.values())
            has_neg = any(float(v) < -1e-6 for v in proposed_weights.values())
            if abs(w_sum - 1.0) <= 0.015 and not has_neg:
                checks_passed.append("9_PORTFOLIO_ALLOCATION_TOTALS")
            else:
                hard_violations.append({
                    "check": "9_PORTFOLIO_ALLOCATION_TOTALS",
                    "severity": "HARD",
                    "detail": f"Proposed weights sum to {w_sum:.4f} (or contain negative entries); expected 1.0000.",
                })
        else:
            hard_violations.append({
                "check": "9_PORTFOLIO_ALLOCATION_TOTALS",
                "severity": "HARD",
                "detail": "Proposed weights dictionary is empty.",
            })

        # Escalate if risk alert is CRITICAL and turnover is significant
        if risk_alert_level == "CRITICAL" and total_turnover > Decimal("0"):
            escalation_flags.append({
                "check": "RISK_ALERT_GOVERNANCE",
                "severity": "ESCALATE",
                "detail": "Portfolio risk alert level is CRITICAL; requires human sign-off.",
            })

        # Final deterministic verdict
        if hard_violations:
            outcome = "REJECT"
            explanation = f"Rejected by deterministic policy {policy_version}: {len(hard_violations)} hard violation(s)."
        elif pending_reasons:
            outcome = "PENDING"
            explanation = f"Pending verification under {policy_version}: missing required market/policy data."
        elif escalation_flags:
            outcome = "ESCALATE"
            explanation = f"Escalated for human review under {policy_version}: {len(escalation_flags)} governance trigger(s)."
        else:
            outcome = "ALLOW"
            explanation = f"Authorized by deterministic policy {policy_version}: all 12 checks passed."

        return PolicyEvaluationResult(
            outcome=outcome,
            policy_version=policy_version,
            checks_passed=checks_passed,
            violations=hard_violations + escalation_flags + pending_reasons,
            explanation=explanation,
        )
