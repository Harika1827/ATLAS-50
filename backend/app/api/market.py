"""Market Simulation & Quantitative Indicators API."""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.agents.market_agent import MarketIntelligenceAgent
from app.audit.audit_manager import AuditManager
from app.core.config import get_settings
from app.core.security import CurrentUser, get_current_user, require_roles
from app.database.models import Asset, MarketPrice, Portfolio
from app.database.schemas import AssetResponse, SimulationControlRequest, SimulationScenarioRequest
from app.database.seed import seed_market_scenario
from app.database.session import get_db
from app.market.indicators import compute_asset_indicators, compute_correlation_matrix
from app.market.scenarios import SCENARIOS

router = APIRouter(prefix="/market", tags=["Market"])

# In-process simulation state tracker
SIM_STATE: dict[str, Any] = {
    "status": "RUNNING",
    "scenario": "bull",
    "seed": 42,
    "horizon_days": 504,
    "active_day": 503,
}


def _revalue_all_portfolios(db: Session, up_to_day: int | None = None) -> int:
    """Revalue all 50 portfolios against the current simulated market prices."""
    assets = db.query(Asset).all()
    latest_prices: dict[int, Decimal] = {}
    for a in assets:
        q = db.query(MarketPrice).filter(MarketPrice.asset_id == a.id)
        if up_to_day is not None:
            q = q.filter(MarketPrice.sim_day <= up_to_day)
        row = q.order_by(MarketPrice.sim_day.desc()).first()
        latest_prices[a.id] = row.close_price if row else a.initial_price

    portfolios = db.query(Portfolio).all()
    for p in portfolios:
        asset_sum = Decimal("0")
        for h in p.holdings:
            px = latest_prices.get(h.asset_id, h.average_cost)
            h.market_value = (h.quantity * px).quantize(Decimal("0.000001"))
            asset_sum += h.market_value
        p.total_value = (p.cash_balance + asset_sum).quantize(Decimal("0.000001"))
        p.unrealized_pnl = (p.total_value - p.initial_capital).quantize(Decimal("0.000001"))
        if p.total_value > 0:
            for h in p.holdings:
                h.weight = (h.market_value / p.total_value).quantize(Decimal("0.000001"))
    db.commit()
    return len(portfolios)


@router.get("/assets", response_model=list[AssetResponse])
def list_assets(
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Asset).order_by(Asset.id.asc()).all()


@router.get("/prices")
def get_market_prices(
    scenario: str | None = Query(default=None),
    asset_symbol: str | None = Query(default=None),
    start_day: int = Query(default=0, ge=0),
    end_day: int = Query(default=504, ge=1),
    _user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    assets = db.query(Asset).order_by(Asset.id.asc()).all()
    if asset_symbol:
        assets = [a for a in assets if a.symbol == asset_symbol.upper()]

    series: dict[str, list[float]] = {}
    dates: list[str] = []
    active_scenario = scenario or SIM_STATE["scenario"]
    regime = "NORMAL"

    for a in assets:
        q = db.query(MarketPrice).filter(
            MarketPrice.asset_id == a.id,
            MarketPrice.sim_day >= start_day,
            MarketPrice.sim_day <= end_day,
        )
        if scenario:
            q = q.filter(MarketPrice.scenario == scenario)
        rows = q.order_by(MarketPrice.sim_day.asc()).all()
        if rows:
            active_scenario = rows[-1].scenario
            regime = rows[-1].regime_label
            if not dates:
                dates = [r.price_date for r in rows]
            series[a.symbol] = [float(r.close_price) for r in rows]

    indicators = {sym: compute_asset_indicators(pxs) for sym, pxs in series.items()}
    corr = compute_correlation_matrix(series) if len(series) > 1 else {}
    intel = MarketIntelligenceAgent().analyze(series) if series else None

    latest_snapshot = []
    for a in assets:
        pxs = series.get(a.symbol, [])
        ind = indicators.get(a.symbol, {})
        latest_px = pxs[-1] if pxs else float(a.initial_price)
        prev_px = pxs[-2] if len(pxs) >= 2 else latest_px
        day_chg = ((latest_px - prev_px) / prev_px) if prev_px > 0 else 0.0
        latest_snapshot.append({
            "symbol": a.symbol,
            "name": a.name,
            "category": a.category,
            "latest_price": round(latest_px, 4),
            "daily_change_pct": round(day_chg * 100.0, 3),
            "total_return_pct": round(ind.get("total_return", 0.0) * 100.0, 2),
            "annualized_volatility_pct": round(ind.get("annualized_volatility", 0.0) * 100.0, 2),
            "max_drawdown_pct": round(ind.get("max_drawdown", 0.0) * 100.0, 2),
        })

    return {
        "simulation_state": {**SIM_STATE, "scenario": active_scenario, "regime": regime},
        "available_scenarios": [
            {"name": k, "label": v.label, "description": v.description, "regime_tag": v.regime_tag}
            for k, v in SCENARIOS.items()
        ],
        "dates": dates,
        "prices": series,
        "indicators": indicators,
        "correlation_matrix": corr,
        "latest_snapshot": latest_snapshot,
        "market_alerts": {
            "risk_signals": intel.risk_signals if intel else [],
            "volatility_spikes": intel.volatility_spikes if intel else [],
            "price_anomalies": intel.price_anomalies if intel else [],
            "ml_predicted_regime": intel.ml_predicted_regime if intel else regime,
            "ml_confidence": intel.ml_confidence if intel else 0.0,
        },
    }


@router.post("/simulation/start")
def start_simulation(
    payload: SimulationControlRequest | None = None,
    _user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    steps = payload.steps if payload else 1
    SIM_STATE["status"] = "RUNNING"
    SIM_STATE["active_day"] = min(SIM_STATE["horizon_days"] - 1, SIM_STATE["active_day"] + steps)
    revalued = _revalue_all_portfolios(db, up_to_day=SIM_STATE["active_day"])
    return {"message": f"Simulation running (advanced {steps} step(s))", "simulation_state": SIM_STATE, "portfolios_revalued": revalued}


@router.post("/simulation/pause")
def pause_simulation(
    _user: CurrentUser = Depends(require_roles("admin", "analyst")),
):
    SIM_STATE["status"] = "PAUSED"
    return {"message": "Simulation paused", "simulation_state": SIM_STATE}


@router.post("/simulation/reset")
def reset_simulation(
    user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    data = seed_market_scenario(
        db,
        scenario="bull",
        seed=settings.default_simulation_seed,
        horizon_days=settings.simulation_horizon_days,
    )
    SIM_STATE["scenario"] = "bull"
    SIM_STATE["seed"] = settings.default_simulation_seed
    SIM_STATE["horizon_days"] = settings.simulation_horizon_days
    SIM_STATE["active_day"] = settings.simulation_horizon_days - 1
    SIM_STATE["status"] = "RUNNING"

    revalued = _revalue_all_portfolios(db, up_to_day=SIM_STATE["active_day"])
    AuditManager().append_event(
        db,
        event_type="MARKET_SIGNAL",
        actor=f"USER:{user.username}",
        decision="SIMULATION_RESET",
        evidence={"scenario": "bull", "seed": settings.default_simulation_seed, "detected_regime": data["detected_regime"]},
    )
    db.commit()
    return {
        "message": "Market simulation reset to baseline 'bull' scenario (seed 42)",
        "simulation_state": SIM_STATE,
        "detected_regime": data["detected_regime"],
        "portfolios_revalued": revalued,
    }


@router.post("/simulation/scenario")
def change_scenario(
    payload: SimulationScenarioRequest,
    user: CurrentUser = Depends(require_roles("admin", "analyst")),
    db: Session = Depends(get_db),
):
    data = seed_market_scenario(
        db,
        scenario=payload.scenario,
        seed=payload.seed,
        horizon_days=payload.horizon_days,
    )
    SIM_STATE["scenario"] = payload.scenario
    SIM_STATE["seed"] = payload.seed
    SIM_STATE["horizon_days"] = payload.horizon_days
    SIM_STATE["active_day"] = payload.horizon_days - 1
    SIM_STATE["status"] = "RUNNING"

    revalued = _revalue_all_portfolios(db)
    AuditManager().append_event(
        db,
        event_type="MARKET_SIGNAL",
        actor=f"USER:{user.username}",
        decision=f"SCENARIO_{payload.scenario.upper()}",
        evidence={"seed": payload.seed, "horizon_days": payload.horizon_days, "detected_regime": data["detected_regime"]},
    )
    db.commit()
    return {
        "message": f"Market scenario switched to '{payload.scenario}'",
        "simulation_state": SIM_STATE,
        "detected_regime": data["detected_regime"],
        "portfolios_revalued": revalued,
    }
