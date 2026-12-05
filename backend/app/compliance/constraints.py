"""Client constraint validation helpers."""

from typing import Any


def validate_weights_against_constraints(
    weights: dict[str, float],
    constraints_cfg: dict[str, Any],
    liquidity_scores: dict[str, float],
    cash_weight: float = 0.0,
) -> list[dict[str, Any]]:
    """Validate an allocation dictionary against client mandate constraints."""
    violations: list[dict[str, Any]] = []
    restricted = set(constraints_cfg.get("restricted_assets", []))
    permitted = set(constraints_cfg.get("permitted_assets", []))
    max_exp = float(constraints_cfg.get("max_single_asset_exposure", 0.40))
    min_liq = float(constraints_cfg.get("min_liquidity_ratio", 0.10))

    total_w = sum(float(v) for v in weights.values()) + cash_weight
    if abs(total_w - 1.0) > 0.02:
        violations.append({
            "rule": "ALLOCATION_TOTAL",
            "severity": "HARD",
            "detail": f"Portfolio weights plus cash sum to {total_w:.4f}, expected ~1.0000",
        })

    for sym, w in weights.items():
        wf = float(w)
        if wf < -1e-6:
            violations.append({
                "rule": "NEGATIVE_WEIGHT",
                "severity": "HARD",
                "detail": f"Asset {sym} has negative weight {wf:.4f}",
            })
        if sym in restricted and wf > 1e-4:
            violations.append({
                "rule": "RESTRICTED_ASSET",
                "severity": "HARD",
                "detail": f"Restricted asset {sym} has non-zero weight {wf:.4f}",
            })
        if permitted and sym not in permitted and wf > 1e-4:
            violations.append({
                "rule": "UNPERMITTED_ASSET",
                "severity": "HARD",
                "detail": f"Asset {sym} is not in client permitted_assets",
            })
        if wf > max_exp + 1e-3:
            violations.append({
                "rule": "MAX_SINGLE_ASSET_EXPOSURE",
                "severity": "HARD",
                "detail": f"Asset {sym} weight {wf:.2%} exceeds limit {max_exp:.2%}",
            })

    liq = cash_weight + sum(
        max(0.0, float(w)) * float(liquidity_scores.get(sym, 0.85))
        for sym, w in weights.items()
    )
    if liq + 1e-3 < min_liq:
        violations.append({
            "rule": "MIN_LIQUIDITY_RATIO",
            "severity": "HARD",
            "detail": f"Portfolio liquidity ratio {liq:.2%} is below minimum {min_liq:.2%}",
        })

    return violations
