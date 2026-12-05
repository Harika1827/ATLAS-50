"""Deterministic seeding for ATLAS-50: roles, users, 6 assets, 50 clients, market data, policy."""

from decimal import Decimal, ROUND_DOWN
import json
import random

from sqlalchemy.orm import Session

from app.audit.audit_manager import AuditManager
from app.core.config import ROOT_DIR, get_settings
from app.core.security import hash_password
from app.database.models import (
    Asset,
    Client,
    ClientConstraint,
    CompliancePolicy,
    Holding,
    MarketPrice,
    Portfolio,
    Role,
    User,
)
from app.market.scenarios import ASSET_DEFINITIONS, SCENARIOS
from app.market.simulator import MarketSimulator
from app.agents.risk_agent import RiskAssessmentAgent


DEFAULT_ROLES = [
    ("admin", "Full platform administrator with simulation, execution, and review authority"),
    ("reviewer", "Compliance & human-in-the-loop reviewer able to approve/reject escalated proposals"),
    ("analyst", "Quantitative analyst able to run simulations, optimizations, and risk analyses"),
    ("viewer", "Read-only observer for executive and audit dashboards"),
]

DEFAULT_USERS = [
    ("admin", "admin@atlas50.local", "Atlas Chief Admin", "AtlasAdmin!2026", "admin"),
    ("reviewer", "reviewer@atlas50.local", "Elena Vance (Compliance Officer)", "AtlasReview!2026", "reviewer"),
    ("analyst", "analyst@atlas50.local", "Marcus Chen (Quant Analyst)", "AtlasAnalyst!2026", "analyst"),
    ("viewer", "viewer@atlas50.local", "Audit Observer", "AtlasViewer!2026", "viewer"),
]


CLIENT_FIRST_NAMES = [
    "Meridian", "Vanguardia", "Crestview", "Northstar", "Aurelia",
    "Solstice", "Beacon", "Harbor", "Summit", "Silverline",
    "Pacific", "Ironwood", "Keystone", "Caldera", "Alpenglow",
    "Bluewater", "Redwood", "Granite", "Horizon", "Polaris",
    "Oakridge", "Sequoia", "Catalyst", "Sterling", "Evergreen",
]

CLIENT_SUFFIXES = [
    "Endowment", "Family Office", "Pension Trust", "Foundation", "Capital Partners",
    "Reserve Fund", "Wealth Mandate", "Treasury Trust", "Advisory Pool", "Inst. Fund",
]


def _build_50_client_specs() -> list[dict]:
    """Generate 50 deterministic, realistic synthetic institutional client profiles."""
    rng = random.Random(2026)
    specs: list[dict] = []

    # 17 CONSERVATIVE, 18 MODERATE, 15 AGGRESSIVE = 50 total
    tier_plan = (
        ["CONSERVATIVE"] * 17
        + ["MODERATE"] * 18
        + ["AGGRESSIVE"] * 15
    )

    for idx in range(50):
        num = idx + 1
        tier = tier_plan[idx]
        name_a = CLIENT_FIRST_NAMES[idx % len(CLIENT_FIRST_NAMES)]
        name_b = CLIENT_SUFFIXES[(idx // 2 + idx) % len(CLIENT_SUFFIXES)]
        client_code = f"CL-{num:03d}"
        client_name = f"{name_a} {name_b} #{num:02d}"

        if tier == "CONSERVATIVE":
            initial_cap = Decimal(str(rng.randrange(500_000, 3_500_000, 50_000)))
            max_exp = Decimal("0.350000")
            min_liq = Decimal("0.200000")
            max_dd = Decimal("0.120000")
            restricted = ["EQ_IDX"] if idx % 3 == 0 else []
            permitted = [a["symbol"] for a in ASSET_DEFINITIONS if a["symbol"] not in restricted]
            # Compliant conservative weights summing to 1.00 (with 4% raw cash buffer -> 0.96 invested)
            if "EQ_IDX" in restricted:
                target_w = {"GOV_BOND": 0.34, "CORP_BOND": 0.25, "GOLD": 0.11, "CASH_EQ": 0.24, "BROAD_ETF": 0.06}
            else:
                target_w = {"EQ_IDX": 0.12, "GOV_BOND": 0.32, "CORP_BOND": 0.20, "GOLD": 0.10, "CASH_EQ": 0.22, "BROAD_ETF": 0.04}
            objective = "Capital Preservation & Income"
            rebal_thresh = Decimal("0.040000")
            tx_pref = "MIN_TURNOVER"
            tx_bps = Decimal("8.000000")
            max_tx = Decimal("250000.000000")
        elif tier == "MODERATE":
            initial_cap = Decimal(str(rng.randrange(750_000, 5_000_000, 50_000)))
            max_exp = Decimal("0.400000")
            min_liq = Decimal("0.100000")
            max_dd = Decimal("0.200000")
            restricted = ["GOLD"] if idx % 5 == 0 else []
            permitted = [a["symbol"] for a in ASSET_DEFINITIONS if a["symbol"] not in restricted]
            if "GOLD" in restricted:
                target_w = {"EQ_IDX": 0.28, "GOV_BOND": 0.22, "CORP_BOND": 0.18, "CASH_EQ": 0.12, "BROAD_ETF": 0.20}
            else:
                target_w = {"EQ_IDX": 0.26, "GOV_BOND": 0.20, "CORP_BOND": 0.16, "GOLD": 0.08, "CASH_EQ": 0.12, "BROAD_ETF": 0.18}
            objective = "Balanced Risk-Adjusted Growth"
            rebal_thresh = Decimal("0.050000")
            tx_pref = "LOW_COST"
            tx_bps = Decimal("10.000000")
            max_tx = Decimal("400000.000000")
        else:  # AGGRESSIVE
            initial_cap = Decimal(str(rng.randrange(1_000_000, 8_000_000, 100_000)))
            max_exp = Decimal("0.500000")
            min_liq = Decimal("0.050000")
            max_dd = Decimal("0.320000")
            restricted = ["CORP_BOND"] if idx % 4 == 0 else []
            permitted = [a["symbol"] for a in ASSET_DEFINITIONS if a["symbol"] not in restricted]
            if "CORP_BOND" in restricted:
                target_w = {"EQ_IDX": 0.44, "GOV_BOND": 0.08, "GOLD": 0.08, "CASH_EQ": 0.06, "BROAD_ETF": 0.34}
            else:
                target_w = {"EQ_IDX": 0.40, "GOV_BOND": 0.07, "CORP_BOND": 0.08, "GOLD": 0.07, "CASH_EQ": 0.06, "BROAD_ETF": 0.32}
            objective = "Long-Term Alpha & Equity Growth"
            rebal_thresh = Decimal("0.060000")
            tx_pref = "EXECUTION_PRIORITY"
            tx_bps = Decimal("12.000000")
            max_tx = Decimal("750000.000000")

        specs.append({
            "client_code": client_code,
            "name": client_name,
            "risk_category": tier,
            "investment_objective": objective,
            "investment_horizon_months": 24,
            "initial_capital": initial_cap,
            "max_single_asset_exposure": max_exp,
            "min_liquidity_ratio": min_liq,
            "max_permitted_drawdown": max_dd,
            "restricted_assets": restricted,
            "permitted_assets": permitted,
            "transaction_cost_preference": tx_pref,
            "tx_cost_bps": tx_bps,
            "rebalancing_threshold": rebal_thresh,
            "max_transaction_value": max_tx,
            "target_weights": target_w,
        })
    return specs


def seed_sample_data_files(specs: list[dict]) -> None:
    """Write deterministic JSON snapshots into sample_data/ for transparency & inspection."""
    sample_dir = ROOT_DIR / "sample_data"
    sample_dir.mkdir(parents=True, exist_ok=True)

    clients_json = []
    for s in specs:
        row = dict(s)
        for k, v in list(row.items()):
            if isinstance(v, Decimal):
                row[k] = float(v)
        clients_json.append(row)

    (sample_dir / "clients.json").write_text(json.dumps(clients_json, indent=2), encoding="utf-8")
    (sample_dir / "assets.json").write_text(json.dumps(ASSET_DEFINITIONS, indent=2), encoding="utf-8")
    scenarios_json = {
        k: {
            "label": v.label,
            "description": v.description,
            "equity_drift_shift": v.equity_drift_shift,
            "bond_drift_shift": v.bond_drift_shift,
            "vol_multiplier": v.vol_multiplier,
            "shock_day": v.shock_day,
            "shock_magnitude": v.shock_magnitude,
            "liquidity_penalty_bps": v.liquidity_penalty_bps,
            "regime_tag": v.regime_tag,
        }
        for k, v in SCENARIOS.items()
    }
    (sample_dir / "market_scenarios.json").write_text(json.dumps(scenarios_json, indent=2), encoding="utf-8")


def seed_market_scenario(
    db: Session,
    scenario: str = "bull",
    seed: int = 42,
    horizon_days: int = 504,
) -> dict:
    """Populate market_prices for the given scenario (replacing prior rows for that scenario)."""
    sim = MarketSimulator(scenario=scenario, seed=seed, horizon_days=horizon_days)
    data = sim.generate()

    assets_by_sym = {a.symbol: a for a in db.query(Asset).all()}
    db.query(MarketPrice).delete()
    db.flush()

    dates = data["dates"]
    bulk_rows: list[MarketPrice] = []
    for sym, prices in data["prices"].items():
        asset = assets_by_sym[sym]
        ind = data["indicators"][sym]
        daily_rets = ind["daily_returns"]
        roll_vols = ind["rolling_volatility_20d"]
        for day_idx, px in enumerate(prices):
            r = daily_rets[day_idx] if day_idx < len(daily_rets) else 0.0
            rv = roll_vols[day_idx] if day_idx < len(roll_vols) else 0.0
            bulk_rows.append(
                MarketPrice(
                    asset_id=asset.id,
                    scenario=scenario,
                    sim_day=day_idx,
                    price_date=dates[day_idx],
                    close_price=Decimal(str(round(px, 6))),
                    daily_return=Decimal(str(round(r, 6))),
                    log_return=Decimal(str(round(r, 6))),
                    rolling_volatility=Decimal(str(round(rv, 6))),
                    regime_label=data["detected_regime"],
                    seed=seed,
                )
            )
    db.bulk_save_objects(bulk_rows)
    db.flush()
    return data


def seed_all(db: Session) -> None:
    """Idempotently seed roles, users, policy, assets, market prices, and 50 compliant clients."""
    settings = get_settings()

    # 1. Roles
    roles_map: dict[str, Role] = {}
    for role_name, desc in DEFAULT_ROLES:
        r = db.query(Role).filter(Role.name == role_name).first()
        if not r:
            r = Role(name=role_name, description=desc)
            db.add(r)
            db.flush()
        roles_map[role_name] = r

    # 2. Users
    for uname, email, full_name, pw, role_name in DEFAULT_USERS:
        u = db.query(User).filter(User.username == uname).first()
        if not u:
            u = User(
                username=uname,
                email=email,
                full_name=full_name,
                hashed_password=hash_password(pw),
                role_id=roles_map[role_name].id,
                is_active=True,
            )
            db.add(u)

    # 3. Active Compliance Policy
    policy = (
        db.query(CompliancePolicy)
        .filter(CompliancePolicy.policy_version == settings.policy_version)
        .first()
    )
    if not policy:
        policy = CompliancePolicy(
            policy_version=settings.policy_version,
            is_active=True,
            description="ATLAS-50 Institutional Pre-Trade Zero-Breach Policy",
            rules_json={
                "checks": [
                    "1_CLIENT_IDENTITY",
                    "2_PROPOSAL_IDENTITY",
                    "3_PROPOSAL_FRESHNESS",
                    "4_AVAILABLE_CASH",
                    "5_ASSET_EXPOSURE",
                    "6_RESTRICTED_ASSETS",
                    "7_MIN_LIQUIDITY",
                    "8_MAX_TRANSACTION_SIZE",
                    "9_PORTFOLIO_ALLOCATION_TOTALS",
                    "10_CLIENT_AUTHORIZATION",
                    "11_POLICY_VERSION",
                    "12_IDEMPOTENCY_KEY",
                ],
                "allow_shorting": False,
                "allow_ai_override": False,
            },
        )
        db.add(policy)

    # 4. Assets
    assets_map: dict[str, Asset] = {}
    for ad in ASSET_DEFINITIONS:
        a = db.query(Asset).filter(Asset.symbol == ad["symbol"]).first()
        if not a:
            a = Asset(
                symbol=ad["symbol"],
                name=ad["name"],
                category=ad["category"],
                initial_price=Decimal(str(ad["initial_price"])),
                annual_drift=Decimal(str(ad["annual_drift"])),
                annual_volatility=Decimal(str(ad["annual_volatility"])),
                liquidity_score=Decimal(str(ad["liquidity_score"])),
                is_cash_equivalent=ad["is_cash_equivalent"],
                description=ad["description"],
            )
            db.add(a)
            db.flush()
        assets_map[a.symbol] = a

    # 5. Market Prices (only if empty)
    if db.query(MarketPrice).count() == 0:
        market_data = seed_market_scenario(
            db,
            scenario="bull",
            seed=settings.default_simulation_seed,
            horizon_days=settings.simulation_horizon_days,
        )
    else:
        market_data = MarketSimulator(
            scenario="bull",
            seed=settings.default_simulation_seed,
            horizon_days=settings.simulation_horizon_days,
        ).generate()

    # Latest prices for portfolio seeding
    latest_prices: dict[str, Decimal] = {}
    for sym, a in assets_map.items():
        latest = (
            db.query(MarketPrice)
            .filter(MarketPrice.asset_id == a.id)
            .order_by(MarketPrice.sim_day.desc())
            .first()
        )
        latest_prices[sym] = latest.close_price if latest else a.initial_price

    # 6. 50 Synthetic Clients & Compliant Initial Portfolios
    specs = _build_50_client_specs()
    seed_sample_data_files(specs)
    existing_count = db.query(Client).count()

    if existing_count == 0:
        risk_agent = RiskAssessmentAgent()
        audit = AuditManager()
        liquidity_scores = {a.symbol: float(a.liquidity_score) for a in assets_map.values()}

        for spec in specs:
            client = Client(
                client_code=spec["client_code"],
                name=spec["name"],
                risk_category=spec["risk_category"],
                investment_objective=spec["investment_objective"],
                investment_horizon_months=spec["investment_horizon_months"],
                is_active=True,
            )
            db.add(client)
            db.flush()

            constraint = ClientConstraint(
                client_id=client.id,
                max_single_asset_exposure=spec["max_single_asset_exposure"],
                min_liquidity_ratio=spec["min_liquidity_ratio"],
                max_permitted_drawdown=spec["max_permitted_drawdown"],
                restricted_assets=spec["restricted_assets"],
                permitted_assets=spec["permitted_assets"],
                transaction_cost_preference=spec["transaction_cost_preference"],
                tx_cost_bps=spec["tx_cost_bps"],
                rebalancing_threshold=spec["rebalancing_threshold"],
                max_transaction_value=spec["max_transaction_value"],
                target_weights=spec["target_weights"],
            )
            db.add(constraint)

            initial_cap: Decimal = spec["initial_capital"]
            # Hold 4% uninvested cash reserve + 96% allocated strictly by target_weights
            investable = initial_cap * Decimal("0.96")
            cash_spent = Decimal("0")
            holdings_to_add: list[Holding] = []
            weights_for_risk: dict[str, float] = {}

            for sym, tgt_w in spec["target_weights"].items():
                px = latest_prices[sym]
                alloc_amt = investable * Decimal(str(tgt_w))
                qty = (alloc_amt / px).quantize(Decimal("0.0001"), rounding=ROUND_DOWN)
                mkt_val = (qty * px).quantize(Decimal("0.000001"))
                cash_spent += mkt_val
                holdings_to_add.append(
                    Holding(
                        asset_id=assets_map[sym].id,
                        quantity=qty,
                        average_cost=px,
                        market_value=mkt_val,
                        weight=(mkt_val / initial_cap).quantize(Decimal("0.000001")),
                        version=1,
                    )
                )
                weights_for_risk[sym] = float(mkt_val / initial_cap)

            cash_bal = (initial_cap - cash_spent).quantize(Decimal("0.000001"))
            total_val = (cash_bal + cash_spent).quantize(Decimal("0.000001"))

            portfolio = Portfolio(
                client_id=client.id,
                initial_capital=initial_cap,
                cash_balance=cash_bal,
                total_value=total_val,
                unrealized_pnl=Decimal("0.000000"),
                last_rebalanced_day=0,
                version=1,
            )
            db.add(portfolio)
            db.flush()

            for h in holdings_to_add:
                h.portfolio_id = portfolio.id
                db.add(h)

            # Seed initial risk assessment
            risk_agent.assess(
                db,
                client_id=client.id,
                weights=weights_for_risk,
                cash_weight=float(cash_bal / total_val),
                price_history=market_data["prices"],
                liquidity_scores=liquidity_scores,
                max_permitted_drawdown=float(spec["max_permitted_drawdown"]),
                min_liquidity_ratio=float(spec["min_liquidity_ratio"]),
            )

        audit.append_event(
            db,
            event_type="SYSTEM_SEED",
            actor="SEED_BOOTSTRAP",
            decision="INITIALIZED_50_CLIENTS",
            policy_version=settings.policy_version,
            evidence={"client_count": len(specs), "scenario": "bull", "seed": settings.default_simulation_seed},
        )

    db.commit()
