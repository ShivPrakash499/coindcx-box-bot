"""
v3 Decoupled Entry Setups:
  1. `setup_b_unblocked`: Unblocked VWAP Expansion Breakout out of ±0.5σ Balance Band
  2. `setup_a_limit`: Passive Maker Limit Pullback to 9 EMA in Active Trend

HARD INVARIANT: Strictly 0 signals permitted when `regime == CHOP`.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .v2_regime import REGIME_CHOP, REGIME_DOWNTREND, REGIME_UPTREND
from .v2_resampler import HTF_BEAR, HTF_BULL
from .v3_config import V3RegimeConfig, V3StrategyConfig


def generate_v3_signals(
    df: pd.DataFrame,
    strat_cfg: V3StrategyConfig = V3StrategyConfig(),
    regime_cfg: V3RegimeConfig = V3RegimeConfig(),
) -> pd.DataFrame:
    """
    Appends:
      - `signal_dir`: 1 (LONG), -1 (SHORT), 0 (NONE)
      - `limit_price`: NaN for market setups, `ema9[t]` for `setup_a_limit`
      - `signal_regime`: Active regime label for trade attribution (`UPTREND`/`DOWNTREND`/`CHOP`)
    """
    if df.empty:
        return df.copy()

    out = df.copy()
    n = len(out)

    closes = out["close"].to_numpy(dtype=np.float64)
    highs = out["high"].to_numpy(dtype=np.float64)
    lows = out["low"].to_numpy(dtype=np.float64)
    vols = out["volume"].to_numpy(dtype=np.float64)
    sma_vol = out["sma_vol_20"].to_numpy(dtype=np.float64)
    vwap = out["vwap"].to_numpy(dtype=np.float64)
    vwap_std = out["vwap_std"].to_numpy(dtype=np.float64)
    ema9 = out["ema9"].to_numpy(dtype=np.float64)
    atr14 = out["atr14"].to_numpy(dtype=np.float64)
    bsr = out["bars_since_reset"].to_numpy(dtype=np.int32)
    regime = out["regime"].to_numpy()
    regime_b = out["regime_breakout"].to_numpy() if "regime_breakout" in out.columns else regime
    htf_trend = out["htf_trend"].to_numpy() if "htf_trend" in out.columns else np.full(n, "", dtype=object)
    structural_chop = (
        out["structural_chop"].to_numpy(dtype=bool)
        if "structural_chop" in out.columns
        else (regime == REGIME_CHOP)
    )

    sig = np.zeros(n, dtype=np.int8)
    limit_px = np.full(n, np.nan, dtype=np.float64)
    sig_regime = regime.copy()

    upper_05 = vwap + float(regime_cfg.balance_band_sigma) * vwap_std
    lower_05 = vwap - float(regime_cfg.balance_band_sigma) * vwap_std

    if strat_cfg.setup == "setup_b_unblocked":
        # Unblocked Expansion Breakout:
        # Either (A) EMA9 crossed VWAP in trade direction within last 1..6 bars, OR
        #        (B) First decisive close outside ±0.5σ after price touched/consolidated within ±0.5σ in prior 6 bars
        cross_lb = max(1, int(strat_cfg.breakout_cross_lookback))
        bal_lb = max(1, int(strat_cfg.breakout_balance_lookback))

        prev_ema9 = np.roll(ema9, 1)
        prev_vwap = np.roll(vwap, 1)
        prev_ema9[0] = ema9[0]
        prev_vwap[0] = vwap[0]
        same_sess = bsr > 0

        raw_cu = same_sess & (prev_ema9 <= prev_vwap) & (ema9 > vwap)
        raw_cd = same_sess & (prev_ema9 >= prev_vwap) & (ema9 < vwap)

        recent_cu = pd.Series(raw_cu.astype(np.int32)).rolling(cross_lb, min_periods=1).max().to_numpy() > 0
        recent_cd = pd.Series(raw_cd.astype(np.int32)).rolling(cross_lb, min_periods=1).max().to_numpy() > 0

        # Touched or closed inside ±0.5σ balance zone on prior bars (strictly shifted by 1 so bar t breaks OUT)
        in_bal = (lows <= upper_05) & (highs >= lower_05)
        prev_in_bal_any = pd.Series(in_bal.astype(np.int32)).shift(1, fill_value=0).rolling(bal_lb, min_periods=1).max().to_numpy() > 0

        prev_close = np.roll(closes, 1)
        prev_u05 = np.roll(upper_05, 1)
        prev_l05 = np.roll(lower_05, 1)
        active_reg = regime_b if regime_cfg.use_breakout_er8 else regime
        prev_reg = np.roll(active_reg, 1)
        prev_close[0] = closes[0]
        prev_u05[0] = upper_05[0]
        prev_l05[0] = lower_05[0]
        prev_reg[0] = REGIME_CHOP

        # First decisive breakout close outside ±0.5σ OR recent EMA9/VWAP cross on regime transition
        break_up = same_sess & (closes > upper_05) & (closes > ema9) & (
            ((prev_close <= prev_u05) & prev_in_bal_any) | (recent_cu & (prev_reg != REGIME_UPTREND))
        )
        break_dn = same_sess & (closes < lower_05) & (closes < ema9) & (
            ((prev_close >= prev_l05) & prev_in_bal_any) | (recent_cd & (prev_reg != REGIME_DOWNTREND))
        )

        vol_ok = (sma_vol > 0.0) & (vols >= float(strat_cfg.breakout_vol_mult) * sma_vol)
        overext_ok = np.where(atr14 > 0.0, np.abs(closes - vwap) <= float(strat_cfg.breakout_overext_atr) * atr14, True)

        if regime_cfg.use_breakout_er8:
            # v3.1 Fix 3: Admit breakout when ER(8) breakout regime is active OR on a fresh breakout bar
            # outside ±0.5σ with aligned HTF, bsr>=warmup, vwap_cross_count<2, vol>=1.3x, overext<=3 ATR.
            # Structural Hard-CHOP (warmup, NEUTRAL_HTF, ±0.5σ balance, whipsaw>=2) is NEVER bypassed!
            fresh_up = (~structural_chop) & (htf_trend == HTF_BULL) & (ema9 > vwap) & break_up & vol_ok & overext_ok
            fresh_dn = (~structural_chop) & (htf_trend == HTF_BEAR) & (ema9 < vwap) & break_dn & vol_ok & overext_ok
            long_sig = ((regime_b == REGIME_UPTREND) & break_up & vol_ok & overext_ok) | fresh_up
            short_sig = ((regime_b == REGIME_DOWNTREND) & break_dn & vol_ok & overext_ok) | fresh_dn
            sig = np.where(long_sig, 1, np.where(short_sig, -1, 0)).astype(np.int8)
            sig_regime = np.where(
                structural_chop,
                REGIME_CHOP,
                np.where(long_sig, REGIME_UPTREND, np.where(short_sig, REGIME_DOWNTREND, regime_b)),
            )
            sig = np.where(~structural_chop, sig, 0).astype(np.int8)
        else:
            long_sig = (regime == REGIME_UPTREND) & break_up & vol_ok & overext_ok
            short_sig = (regime == REGIME_DOWNTREND) & break_dn & vol_ok & overext_ok
            sig = np.where(long_sig, 1, np.where(short_sig, -1, 0)).astype(np.int8)
            sig_regime = regime.copy()
            sig = np.where(regime != REGIME_CHOP, sig, 0).astype(np.int8)

    elif strat_cfg.setup == "setup_a_limit":
        # Passive Maker Limit Pullback: strictly requires mature trend (`regime != CHOP`, i.e., ER(20) >= 0.30)
        overext_ok = np.where(atr14 > 0.0, np.abs(closes - vwap) <= float(strat_cfg.limit_overext_atr) * atr14, True)
        long_sig = (regime == REGIME_UPTREND) & overext_ok & (closes > ema9) & (ema9 > vwap)
        short_sig = (regime == REGIME_DOWNTREND) & overext_ok & (closes < ema9) & (ema9 < vwap)
        sig = np.where(long_sig, 1, np.where(short_sig, -1, 0)).astype(np.int8)
        sig = np.where(regime != REGIME_CHOP, sig, 0).astype(np.int8)
        sig_regime = regime.copy()
        limit_px = np.where(sig != 0, ema9, np.nan)
    else:
        raise ValueError(f"Unknown v3 setup: {strat_cfg.setup}")

    # Hard CHOP zero-trade enforcement
    sig = np.where(sig_regime != REGIME_CHOP, sig, 0).astype(np.int8)
    limit_px = np.where(sig != 0, limit_px, np.nan)

    out["signal_dir"] = sig
    out["limit_price"] = limit_px
    out["signal_regime"] = sig_regime
    return out
