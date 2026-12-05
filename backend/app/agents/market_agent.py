"""Agent 1: Market Intelligence Agent.

Uses quantitative indicators plus an XGBoost / Scikit-learn regime classifier
trained on simulated market feature windows. Read-only; never executes trades.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler

try:
    from xgboost import XGBClassifier
except Exception:  # pragma: no cover - e.g. macOS missing libomp.dylib
    XGBClassifier = None  # type: ignore[assignment]

from app.market.indicators import classify_regime, compute_asset_indicators
from app.market.simulator import MarketSimulator


REGIME_LABELS = ["BULL", "BEAR", "SIDEWAYS", "HIGH_VOLATILITY", "CRASH"]


@dataclass
class MarketIntelligenceOutput:
    market_regime: str
    ml_predicted_regime: str
    ml_confidence: float
    asset_volatility: dict[str, float]
    return_trends: dict[str, float]
    volatility_spikes: list[dict[str, Any]]
    price_anomalies: list[dict[str, Any]]
    risk_signals: list[str]
    confidence: float
    evidence: dict[str, Any]


class _RegimeMLModel:
    """Deterministic XGBoost classifier trained on multi-regime simulated features."""

    def __init__(self):
        self.scaler = StandardScaler()
        if XGBClassifier is not None:
            self.model = XGBClassifier(
                n_estimators=24,
                max_depth=3,
                learning_rate=0.15,
                random_state=42,
                eval_metric="mlogloss",
            )
            self.model_backend = "xgboost"
        else:
            self.model = GradientBoostingClassifier(
                n_estimators=24,
                max_depth=3,
                learning_rate=0.15,
                random_state=42,
            )
            self.model_backend = "sklearn_gbdt"
        self._is_trained = False

    def _extract_window_features(self, eq_prices: list[float], bond_prices: list[float]) -> list[float]:
        if len(eq_prices) < 25:
            return [0.0, 0.10, 0.0, 0.0, 0.0]
        eq = np.asarray(eq_prices[-60:], dtype=np.float64)
        bd = np.asarray(bond_prices[-60:], dtype=np.float64)
        eq_ret = np.diff(eq) / eq[:-1]
        bd_ret = np.diff(bd) / bd[:-1]
        ann_ret_20 = float(np.mean(eq_ret[-20:]) * 252.0)
        ann_vol_20 = float(np.std(eq_ret[-20:], ddof=1) * np.sqrt(252.0))
        peak = np.maximum.accumulate(eq)
        max_dd = float(np.max((peak - eq) / np.where(peak == 0, 1.0, peak)))
        skew_proxy = float(np.min(eq_ret[-20:]))
        eq_bd_corr = float(np.corrcoef(eq_ret[-20:], bd_ret[-20:])[0, 1]) if np.std(bd_ret[-20:]) > 0 else 0.0
        if np.isnan(eq_bd_corr):
            eq_bd_corr = 0.0
        return [ann_ret_20, ann_vol_20, max_dd, skew_proxy, eq_bd_corr]

    def ensure_trained(self) -> None:
        if self._is_trained:
            return
        scenario_map = {
            "bull": 0,
            "bear": 1,
            "sideways": 2,
            "high_volatility": 3,
            "crash": 4,
        }
        X: list[list[float]] = []
        y: list[int] = []
        for scen, label_idx in scenario_map.items():
            for seed in (11, 22, 33, 44):
                sim = MarketSimulator(scenario=scen, seed=seed, horizon_days=220).generate()
                eq = sim["prices"]["EQ_IDX"]
                bd = sim["prices"]["GOV_BOND"]
                for end in range(80, len(eq), 20):
                    X.append(self._extract_window_features(eq[:end], bd[:end]))
                    y.append(label_idx)
        X_arr = np.asarray(X, dtype=np.float64)
        X_scaled = self.scaler.fit_transform(X_arr)
        self.model.fit(X_scaled, np.asarray(y, dtype=np.int64))
        self._is_trained = True

    def predict(self, eq_prices: list[float], bond_prices: list[float]) -> tuple[str, float]:
        self.ensure_trained()
        feat = np.asarray([self._extract_window_features(eq_prices, bond_prices)], dtype=np.float64)
        probs = self.model.predict_proba(self.scaler.transform(feat))[0]
        idx = int(np.argmax(probs))
        return REGIME_LABELS[idx], round(float(probs[idx]), 4)


_shared_regime_model = _RegimeMLModel()


class MarketIntelligenceAgent:
    """Agent 1: Analyzes market price series and outputs structured risk signals."""

    name = "MARKET_INTELLIGENCE_AGENT"

    def analyze(self, price_history: dict[str, list[float]]) -> MarketIntelligenceOutput:
        asset_vol: dict[str, float] = {}
        return_trends: dict[str, float] = {}
        vol_spikes: list[dict[str, Any]] = []
        anomalies: list[dict[str, Any]] = []
        risk_signals: list[str] = []

        for sym, prices in price_history.items():
            ind = compute_asset_indicators(prices)
            ann_vol = ind["annualized_volatility"]
            asset_vol[sym] = ann_vol
            rets = ind["daily_returns"]
            recent_20 = rets[-20:] if len(rets) >= 20 else rets
            trend_ann = float(np.mean(recent_20) * 252.0) if recent_20 else 0.0
            return_trends[sym] = round(trend_ann, 6)

            roll_vols = ind["rolling_volatility_20d"]
            if len(roll_vols) >= 30:
                baseline_vol = float(np.mean(roll_vols[:-5]))
                latest_vol = float(roll_vols[-1])
                if baseline_vol > 1e-6 and latest_vol > baseline_vol * 1.45:
                    vol_spikes.append({
                        "symbol": sym,
                        "baseline_vol": round(baseline_vol, 4),
                        "current_vol": round(latest_vol, 4),
                        "ratio": round(latest_vol / baseline_vol, 2),
                    })

            if len(rets) >= 25:
                std_d = float(np.std(rets[:-1], ddof=1))
                mean_d = float(np.mean(rets[:-1]))
                latest_r = rets[-1]
                z = (latest_r - mean_d) / std_d if std_d > 1e-8 else 0.0
                if abs(z) >= 2.5:
                    anomalies.append({
                        "symbol": sym,
                        "latest_daily_return": round(latest_r, 6),
                        "z_score": round(z, 3),
                    })

        eq_prices = price_history.get("EQ_IDX", [])
        bd_prices = price_history.get("GOV_BOND", eq_prices)
        eq_ind = compute_asset_indicators(eq_prices)
        eq_latest_vol = eq_ind["rolling_volatility_20d"][-1] if eq_ind["rolling_volatility_20d"] else 0.0
        eq_latest_dd = abs(eq_ind["drawdowns"][-1]) if eq_ind["drawdowns"] else 0.0
        quant_regime = classify_regime(eq_ind["daily_returns"], eq_latest_vol, eq_latest_dd)

        ml_regime, ml_conf = _shared_regime_model.predict(eq_prices, bd_prices)

        if vol_spikes:
            risk_signals.append(f"Volatility spike detected in {[v['symbol'] for v in vol_spikes]}")
        if anomalies:
            risk_signals.append(f"2.5-sigma price anomaly detected in {[a['symbol'] for a in anomalies]}")
        if quant_regime in ("CRASH", "HIGH_VOLATILITY", "BEAR"):
            risk_signals.append(f"Defensive posture advised: regime={quant_regime} (ML={ml_regime})")
        if not risk_signals:
            risk_signals.append("Market conditions within normal statistical bounds.")

        confidence = round(min(0.98, 0.55 + 0.45 * ml_conf), 4)

        return MarketIntelligenceOutput(
            market_regime=quant_regime,
            ml_predicted_regime=ml_regime,
            ml_confidence=ml_conf,
            asset_volatility=asset_vol,
            return_trends=return_trends,
            volatility_spikes=vol_spikes,
            price_anomalies=anomalies,
            risk_signals=risk_signals,
            confidence=confidence,
            evidence={
                "eq_latest_rolling_vol": eq_latest_vol,
                "eq_drawdown": eq_latest_dd,
                "sample_days": len(eq_prices),
            },
        )
