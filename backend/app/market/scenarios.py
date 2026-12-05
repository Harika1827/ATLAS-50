"""Market scenario definitions and asset universe specification."""

from dataclasses import dataclass


ASSET_DEFINITIONS: list[dict] = [
    {
        "symbol": "EQ_IDX",
        "name": "Global Equity Index Fund",
        "category": "Equity Index Funds",
        "initial_price": 100.0,
        "annual_drift": 0.09,
        "annual_volatility": 0.17,
        "liquidity_score": 0.90,
        "is_cash_equivalent": False,
        "description": "Cap-weighted large-cap global equity index fund.",
    },
    {
        "symbol": "GOV_BOND",
        "name": "Sovereign Treasury Bond Fund",
        "category": "Government Bonds",
        "initial_price": 100.0,
        "annual_drift": 0.04,
        "annual_volatility": 0.055,
        "liquidity_score": 0.95,
        "is_cash_equivalent": False,
        "description": "Intermediate-duration AAA/AA sovereign government bonds.",
    },
    {
        "symbol": "CORP_BOND",
        "name": "Investment-Grade Corporate Bond Fund",
        "category": "Corporate Bonds",
        "initial_price": 100.0,
        "annual_drift": 0.055,
        "annual_volatility": 0.08,
        "liquidity_score": 0.85,
        "is_cash_equivalent": False,
        "description": "Diversified investment-grade corporate credit portfolio.",
    },
    {
        "symbol": "GOLD",
        "name": "Physical Gold Reserve ETC",
        "category": "Gold",
        "initial_price": 100.0,
        "annual_drift": 0.05,
        "annual_volatility": 0.14,
        "liquidity_score": 0.88,
        "is_cash_equivalent": False,
        "description": "Allocated bullion-backed defensive store-of-value ETC.",
    },
    {
        "symbol": "CASH_EQ",
        "name": "Treasury Money Market Fund",
        "category": "Cash Equivalents",
        "initial_price": 100.0,
        "annual_drift": 0.032,
        "annual_volatility": 0.008,
        "liquidity_score": 1.00,
        "is_cash_equivalent": True,
        "description": "Overnight T-bill and prime money-market liquidity reserve.",
    },
    {
        "symbol": "BROAD_ETF",
        "name": "Broad Multi-Asset Market ETF",
        "category": "Broad-Market ETFs",
        "initial_price": 100.0,
        "annual_drift": 0.08,
        "annual_volatility": 0.15,
        "liquidity_score": 0.92,
        "is_cash_equivalent": False,
        "description": "Total-market multi-sector exchange-traded index fund.",
    },
]

ASSET_SYMBOLS = [a["symbol"] for a in ASSET_DEFINITIONS]

# Base 6x6 correlation matrix in ASSET_SYMBOLS order:
# [EQ_IDX, GOV_BOND, CORP_BOND, GOLD, CASH_EQ, BROAD_ETF]
BASE_CORRELATION_MATRIX = [
    [1.00, -0.22, 0.35, 0.05, 0.02, 0.88],
    [-0.22, 1.00, 0.62, 0.20, 0.10, -0.15],
    [0.35, 0.62, 1.00, 0.12, 0.05, 0.40],
    [0.05, 0.20, 0.12, 1.00, 0.03, 0.08],
    [0.02, 0.10, 0.05, 0.03, 1.00, 0.02],
    [0.88, -0.15, 0.40, 0.08, 0.02, 1.00],
]


@dataclass(frozen=True)
class ScenarioConfig:
    name: str
    label: str
    description: str
    equity_drift_shift: float
    bond_drift_shift: float
    vol_multiplier: float
    shock_day: int | None = None
    shock_magnitude: float = 0.0
    correlation_stress: float = 0.0
    liquidity_penalty_bps: float = 0.0
    regime_tag: str = "NORMAL"


SCENARIOS: dict[str, ScenarioConfig] = {
    "bull": ScenarioConfig(
        name="bull",
        label="Bull Market",
        description="Sustained economic expansion with positive equity drift and calm volatility.",
        equity_drift_shift=0.06,
        bond_drift_shift=0.005,
        vol_multiplier=0.85,
        regime_tag="BULL",
    ),
    "bear": ScenarioConfig(
        name="bear",
        label="Bear Market",
        description="Prolonged contraction with negative equity drift and elevated volatility.",
        equity_drift_shift=-0.16,
        bond_drift_shift=0.015,
        vol_multiplier=1.35,
        correlation_stress=0.15,
        regime_tag="BEAR",
    ),
    "sideways": ScenarioConfig(
        name="sideways",
        label="Sideways Market",
        description="Range-bound consolidation with muted directional drift.",
        equity_drift_shift=-0.06,
        bond_drift_shift=0.0,
        vol_multiplier=0.95,
        regime_tag="SIDEWAYS",
    ),
    "high_volatility": ScenarioConfig(
        name="high_volatility",
        label="High Volatility",
        description="Macro uncertainty driving 2.1x volatility clustering across risky assets.",
        equity_drift_shift=-0.02,
        bond_drift_shift=0.0,
        vol_multiplier=2.10,
        correlation_stress=0.25,
        liquidity_penalty_bps=15.0,
        regime_tag="HIGH_VOLATILITY",
    ),
    "crash": ScenarioConfig(
        name="crash",
        label="Sudden Market Crash",
        description="Abrupt liquidity shock and -22% multi-day equity drawdown around trading day 180.",
        equity_drift_shift=-0.10,
        bond_drift_shift=0.02,
        vol_multiplier=1.90,
        shock_day=180,
        shock_magnitude=-0.22,
        correlation_stress=0.45,
        liquidity_penalty_bps=35.0,
        regime_tag="CRASH",
    ),
    "recovery": ScenarioConfig(
        name="recovery",
        label="Post-Crash Recovery",
        description="Early drawdown followed by V-shaped rebound and normalizing spreads.",
        equity_drift_shift=0.09,
        bond_drift_shift=0.01,
        vol_multiplier=1.15,
        shock_day=60,
        shock_magnitude=-0.12,
        regime_tag="RECOVERY",
    ),
    "liquidity_stress": ScenarioConfig(
        name="liquidity_stress",
        label="Liquidity Stress",
        description="Credit spread widening, corporate bond stress, and 50 bps slippage friction.",
        equity_drift_shift=-0.08,
        bond_drift_shift=-0.03,
        vol_multiplier=1.75,
        correlation_stress=0.40,
        liquidity_penalty_bps=50.0,
        regime_tag="LIQUIDITY_STRESS",
    ),
}
