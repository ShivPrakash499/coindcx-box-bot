# Pure 9 EMA + Session VWAP (v3) — Final Go / No-Go Benchmark Report

## AUTOMATED VERDICT: NO-GO — RETIRE 9 EMA + VWAP STRATEGY

> **Zero configurations** (across both `ALL: BTC+ETH+SOL` and `ALT-ONLY: ETH+SOL`, `15m` & `1H`, `daily_vwap` & `weekly_vwap`, `Setup B-Unblocked` & `Setup A-Limit` Maker/Taker, `No-BE` & `BE@2R`) passed all 4 live-readiness gates (`Trades >= 150`, `Net PF >= 1.25`, `>= 3/4 positive years incl. 2025/2026`, `Max DD <= 30%`).  
> **Hard-CHOP Audit:** `0` trades executed in `CHOP` across all v3 runs (`STRICT ZERO-TRADE CHOP VERIFIED`).  
> **Strict Isolation:** Reused cached 3-year CoinDCX Parquet datasets (`2023-12-01` → `2026-11-30`), causally resampled to `15m`/`1H`/`4H` (completed bars only, zero lookahead). `5m` dropped completely.

### Automated 4-Gate Scorecard (Best Qualified Configs — ALL vs. ALT-ONLY ETH+SOL)

| Config [Universe] | Trades (>=150) | Net PF (>=1.25) | Pos Yrs (>=3/4 & 25/26) | Max DD (<=30%) | Verdict |
| --- | --- | --- | --- | --- | --- |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R [ALL] | 367 PASS | 1.077 FAIL | 2/4 FAIL | 23.1% PASS | NO-GO |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE [ALL] | 364 PASS | 1.072 FAIL | 3/4 PASS | 22.38% PASS | NO-GO |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R [ETH+SOL] | 306 PASS | 1.048 FAIL | 2/4 FAIL | 23.37% PASS | NO-GO |
| 1H / Daily / A-Limit(maker_limit) / fixed_3r / BE@2R [ETH+SOL] | 549 PASS | 1.045 FAIL | 2/4 FAIL | 27.25% PASS | NO-GO |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE [ETH+SOL] | 303 PASS | 1.041 FAIL | 3/4 PASS | 22.63% PASS | NO-GO |
| 1H / Daily / A-Limit(maker_limit) / fixed_3r / No-BE [ETH+SOL] | 549 PASS | 1.04 FAIL | 2/4 FAIL | 28.31% PASS | NO-GO |
| 1H / Daily / A-Limit(maker_limit) / fixed_4r / No-BE [ETH+SOL] | 549 PASS | 1.04 FAIL | 2/4 FAIL | 28.36% PASS | NO-GO |
| 1H / Daily / A-Limit(maker_limit) / fixed_4r / BE@2R [ETH+SOL] | 549 PASS | 1.038 FAIL | 2/4 FAIL | 27.31% PASS | NO-GO |

## 1. Regime Distribution (`daily_vwap` vs. `weekly_vwap` on 15m & 1H)

| TF | Anchor | Total Bars (3 coins) | UPTREND % | DOWNTREND % | CHOP % (Zero Trades) |
| --- | --- | --- | --- | --- | --- |
| 15m | daily_vwap | 315308 | 8.96 | 8.3 | 82.74 |
| 15m | weekly_vwap | 315308 | 5.37 | 5.1 | 89.53 |
| 1H | daily_vwap | 78831 | 5.5 | 4.97 | 89.53 |
| 1H | weekly_vwap | 78831 | 7.07 | 6.67 | 86.26 |

## 2. Master Benchmark Matrix (`No-BE` Primary — All 15m & 1H × Daily/Weekly × Setup × Exit)

| TF | Anchor | Setup | Exit | Trades | CHOP | WR % | Gross PF | Net PF | Exp (R) | Net Ret % | Max DD % | Avg Win | Avg Loss | Avg SL % | Fee % 1R | MFE Med/P75 | MAE Med | Streak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m | Daily | B-Unblocked | fixed_3r | 467 | 0 | 40.04 | 1.081 | 0.913 | -0.0477 | -22.26 | 28.44 | 1.246 | -0.912 | 1.955 | 8.75 | 0.743/1.456 | 0.867 | 10 |
| 15m | Daily | B-Unblocked | fixed_4r | 465 | 0 | 39.57 | 1.05 | 0.887 | -0.0628 | -29.21 | 32.21 | 1.24 | -0.916 | 1.933 | 8.78 | 0.744/1.46 | 0.876 | 10 |
| 15m | Daily | B-Unblocked | htf_ema_trail | 466 | 0 | 39.48 | 1.006 | 0.844 | -0.0846 | -39.42 | 42.2 | 1.162 | -0.898 | 1.936 | 8.77 | 0.743/1.458 | 0.867 | 10 |
| 15m | Daily | A-Limit (Maker) | fixed_3r | 1674 | 0 | 34.47 | 1.041 | 0.928 | -0.0456 | -76.4 | 91.0 | 1.717 | -0.973 | 1.328 | 7.0 | 0.922/2.039 | 1.028 | 18 |
| 15m | Daily | A-Limit (Maker) | fixed_4r | 1663 | 0 | 32.83 | 1.037 | 0.923 | -0.0503 | -83.72 | 94.55 | 1.838 | -0.973 | 1.326 | 7.26 | 0.922/2.038 | 1.034 | 18 |
| 15m | Daily | A-Limit (Maker) | htf_ema_trail | 1648 | 0 | 34.71 | 0.971 | 0.848 | -0.0942 | -155.21 | 148.97 | 1.518 | -0.951 | 1.308 | 7.76 | 0.923/2.037 | 1.019 | 18 |
| 15m | Daily | A-Limit (Taker) | fixed_3r | 1674 | 0 | 33.45 | 1.041 | 0.857 | -0.0955 | -159.84 | 157.91 | 1.706 | -1.001 | 1.328 | 11.98 | 0.922/2.039 | 1.028 | 18 |
| 15m | Daily | A-Limit (Taker) | fixed_4r | 1663 | 0 | 31.81 | 1.037 | 0.857 | -0.0977 | -162.46 | 156.3 | 1.841 | -1.002 | 1.326 | 12.0 | 0.922/2.038 | 1.034 | 18 |
| 15m | Daily | A-Limit (Taker) | htf_ema_trail | 1648 | 0 | 33.43 | 0.971 | 0.789 | -0.1373 | -226.26 | 205.67 | 1.533 | -0.976 | 1.308 | 12.07 | 0.923/2.037 | 1.019 | 21 |
| 15m | Weekly | B-Unblocked | fixed_3r | 90 | 0 | 28.89 | 1.031 | 0.929 | -0.0539 | -4.85 | 16.45 | 2.439 | -1.066 | 2.378 | 7.59 | 1.112/2.059 | 1.056 | 13 |
| 15m | Weekly | B-Unblocked | fixed_4r | 90 | 0 | 26.67 | 1.168 | 1.057 | 0.0441 | 3.97 | 14.35 | 3.056 | -1.051 | 2.378 | 7.6 | 1.112/2.059 | 1.056 | 13 |
| 15m | Weekly | B-Unblocked | htf_ema_trail | 92 | 0 | 30.43 | 1.147 | 1.033 | 0.0243 | 2.24 | 18.97 | 2.484 | -1.052 | 2.389 | 7.56 | 1.112/2.027 | 1.054 | 13 |
| 15m | Weekly | A-Limit (Maker) | fixed_3r | 364 | 0 | 28.85 | 1.167 | 1.072 | 0.0551 | 20.06 | 22.38 | 2.844 | -1.076 | 1.398 | 6.36 | 1.105/3.044 | 1.089 | 15 |
| 15m | Weekly | A-Limit (Maker) | fixed_4r | 357 | 0 | 22.69 | 1.087 | 1.0 | 0.0002 | 0.08 | 39.16 | 3.668 | -1.076 | 1.399 | 6.67 | 1.145/3.182 | 1.104 | 22 |
| 15m | Weekly | A-Limit (Maker) | htf_ema_trail | 362 | 0 | 35.36 | 1.1 | 0.983 | -0.0115 | -4.15 | 35.09 | 1.903 | -1.059 | 1.388 | 7.46 | 1.146/2.631 | 1.063 | 15 |
| 15m | Weekly | A-Limit (Taker) | fixed_3r | 364 | 0 | 28.57 | 1.167 | 1.004 | 0.0029 | 1.06 | 28.33 | 2.794 | -1.113 | 1.398 | 11.58 | 1.105/3.044 | 1.089 | 15 |
| 15m | Weekly | A-Limit (Taker) | fixed_4r | 357 | 0 | 22.41 | 1.087 | 0.943 | -0.049 | -17.48 | 47.17 | 3.642 | -1.115 | 1.399 | 11.59 | 1.145/3.182 | 1.104 | 22 |
| 15m | Weekly | A-Limit (Taker) | htf_ema_trail | 362 | 0 | 35.08 | 1.1 | 0.926 | -0.0529 | -19.16 | 42.78 | 1.879 | -1.097 | 1.388 | 11.61 | 1.146/2.631 | 1.063 | 15 |
| 1H | Daily | B-Unblocked | fixed_3r | 397 | 0 | 44.08 | 1.11 | 0.922 | -0.0243 | -9.64 | 17.72 | 0.651 | -0.556 | 3.24 | 5.52 | 0.445/0.877 | 0.404 | 12 |
| 1H | Daily | B-Unblocked | fixed_4r | 397 | 0 | 44.08 | 1.125 | 0.935 | -0.0201 | -7.97 | 18.07 | 0.66 | -0.556 | 3.24 | 5.52 | 0.445/0.877 | 0.404 | 12 |
| 1H | Daily | B-Unblocked | htf_ema_trail | 397 | 0 | 44.08 | 1.115 | 0.926 | -0.023 | -9.14 | 18.26 | 0.654 | -0.556 | 3.24 | 5.52 | 0.445/0.877 | 0.404 | 12 |
| 1H | Daily | A-Limit (Maker) | fixed_3r | 686 | 0 | 45.48 | 1.129 | 0.983 | -0.0061 | -4.2 | 30.07 | 0.77 | -0.654 | 2.053 | 4.86 | 0.647/1.121 | 0.512 | 10 |
| 1H | Daily | A-Limit (Maker) | fixed_4r | 686 | 0 | 45.48 | 1.135 | 0.987 | -0.0047 | -3.25 | 30.13 | 0.773 | -0.654 | 2.053 | 4.92 | 0.647/1.121 | 0.514 | 10 |
| 1H | Daily | A-Limit (Maker) | htf_ema_trail | 686 | 0 | 45.34 | 1.099 | 0.952 | -0.017 | -11.65 | 30.71 | 0.749 | -0.652 | 2.053 | 4.95 | 0.647/1.121 | 0.514 | 10 |
| 1H | Daily | A-Limit (Taker) | fixed_3r | 686 | 0 | 44.31 | 1.129 | 0.907 | -0.0346 | -23.73 | 39.63 | 0.761 | -0.669 | 2.053 | 7.71 | 0.647/1.121 | 0.512 | 10 |
| 1H | Daily | A-Limit (Taker) | fixed_4r | 686 | 0 | 44.31 | 1.135 | 0.912 | -0.0326 | -22.39 | 39.51 | 0.765 | -0.669 | 2.053 | 7.7 | 0.647/1.121 | 0.514 | 10 |
| 1H | Daily | A-Limit (Taker) | htf_ema_trail | 686 | 0 | 44.17 | 1.099 | 0.88 | -0.0445 | -30.53 | 40.01 | 0.741 | -0.668 | 2.053 | 7.7 | 0.647/1.121 | 0.514 | 10 |
| 1H | Weekly | B-Unblocked | fixed_3r | 76 | 0 | 40.79 | 1.66 | 1.531 | 0.3092 | 23.5 | 8.86 | 2.185 | -0.983 | 3.199 | 5.32 | 1.24/2.819 | 1.029 | 9 |
| 1H | Weekly | B-Unblocked | fixed_4r | 76 | 0 | 38.16 | 1.676 | 1.551 | 0.3361 | 25.54 | 7.43 | 2.48 | -0.987 | 3.199 | 5.33 | 1.24/2.821 | 1.045 | 9 |
| 1H | Weekly | B-Unblocked | htf_ema_trail | 76 | 0 | 43.42 | 1.727 | 1.589 | 0.3227 | 24.52 | 7.48 | 2.006 | -0.969 | 3.199 | 5.33 | 1.24/2.712 | 0.906 | 7 |
| 1H | Weekly | A-Limit (Maker) | fixed_3r | 371 | 0 | 25.07 | 0.898 | 0.851 | -0.1157 | -42.92 | 58.18 | 2.635 | -1.036 | 2.279 | 4.01 | 0.97/2.391 | 1.119 | 28 |
| 1H | Weekly | A-Limit (Maker) | fixed_4r | 369 | 0 | 21.68 | 0.884 | 0.838 | -0.1312 | -48.42 | 68.81 | 3.127 | -1.033 | 2.277 | 4.14 | 0.974/2.403 | 1.126 | 28 |
| 1H | Weekly | A-Limit (Maker) | htf_ema_trail | 363 | 0 | 28.93 | 0.908 | 0.85 | -0.1096 | -39.79 | 60.48 | 2.148 | -1.029 | 2.265 | 4.55 | 0.97/2.372 | 1.103 | 17 |
| 1H | Weekly | A-Limit (Taker) | fixed_3r | 371 | 0 | 25.07 | 0.898 | 0.816 | -0.146 | -54.15 | 68.16 | 2.59 | -1.061 | 2.279 | 7.04 | 0.97/2.391 | 1.119 | 28 |
| 1H | Weekly | A-Limit (Taker) | fixed_4r | 369 | 0 | 21.68 | 0.884 | 0.807 | -0.1603 | -59.15 | 78.12 | 3.085 | -1.059 | 2.277 | 7.04 | 0.974/2.403 | 1.126 | 28 |
| 1H | Weekly | A-Limit (Taker) | htf_ema_trail | 363 | 0 | 28.93 | 0.908 | 0.82 | -0.1349 | -48.98 | 67.16 | 2.124 | -1.054 | 2.265 | 7.08 | 0.97/2.372 | 1.103 | 17 |

## 3. Breakeven Sensitivity (`No-BE` vs. `BE @ +2.0R`)

| TF | Anchor | Setup | Exit | BE Rule | Trades | WR % | Gross PF | Net PF | Exp (R) | Net Ret % | Max DD % | Avg Win |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m | Daily | B-Unblocked | fixed_3r | No-BE | 467 | 40.04 | 1.081 | 0.913 | -0.0477 | -22.26 | 28.44 | 1.246 |
| 15m | Daily | B-Unblocked | fixed_3r | BE @ +2.0R | 467 | 39.19 | 1.057 | 0.889 | -0.06 | -28.0 | 32.32 | 1.223 |
| 15m | Daily | B-Unblocked | fixed_4r | No-BE | 465 | 39.57 | 1.05 | 0.887 | -0.0628 | -29.21 | 32.21 | 1.24 |
| 15m | Daily | B-Unblocked | fixed_4r | BE @ +2.0R | 465 | 38.92 | 1.046 | 0.879 | -0.0656 | -30.52 | 33.49 | 1.222 |
| 15m | Daily | A-Limit (Maker) | fixed_3r | No-BE | 1674 | 34.47 | 1.041 | 0.928 | -0.0456 | -76.4 | 91.0 | 1.717 |
| 15m | Daily | A-Limit (Maker) | fixed_3r | BE @ +2.0R | 1677 | 31.96 | 1.027 | 0.909 | -0.0555 | -93.04 | 102.14 | 1.726 |
| 15m | Daily | A-Limit (Maker) | fixed_4r | No-BE | 1663 | 32.83 | 1.037 | 0.923 | -0.0503 | -83.72 | 94.55 | 1.838 |
| 15m | Daily | A-Limit (Maker) | fixed_4r | BE @ +2.0R | 1668 | 29.56 | 1.012 | 0.891 | -0.0662 | -110.45 | 114.49 | 1.831 |
| 15m | Weekly | B-Unblocked | fixed_3r | No-BE | 90 | 28.89 | 1.031 | 0.929 | -0.0539 | -4.85 | 16.45 | 2.439 |
| 15m | Weekly | B-Unblocked | fixed_3r | BE @ +2.0R | 91 | 27.47 | 1.034 | 0.927 | -0.0532 | -4.84 | 16.51 | 2.462 |
| 15m | Weekly | B-Unblocked | fixed_4r | No-BE | 90 | 26.67 | 1.168 | 1.057 | 0.0441 | 3.97 | 14.35 | 3.056 |
| 15m | Weekly | B-Unblocked | fixed_4r | BE @ +2.0R | 91 | 25.27 | 1.193 | 1.074 | 0.0543 | 4.94 | 14.29 | 3.108 |
| 15m | Weekly | A-Limit (Maker) | fixed_3r | No-BE | 364 | 28.85 | 1.167 | 1.072 | 0.0551 | 20.06 | 22.38 | 2.844 |
| 15m | Weekly | A-Limit (Maker) | fixed_3r | BE @ +2.0R | 367 | 25.89 | 1.187 | 1.077 | 0.0529 | 19.4 | 23.1 | 2.84 |
| 15m | Weekly | A-Limit (Maker) | fixed_4r | No-BE | 357 | 22.69 | 1.087 | 1.0 | 0.0002 | 0.08 | 39.16 | 3.668 |
| 15m | Weekly | A-Limit (Maker) | fixed_4r | BE @ +2.0R | 363 | 18.73 | 1.105 | 0.997 | -0.0023 | -0.85 | 39.96 | 3.655 |
| 1H | Daily | B-Unblocked | fixed_3r | No-BE | 397 | 44.08 | 1.11 | 0.922 | -0.0243 | -9.64 | 17.72 | 0.651 |
| 1H | Daily | B-Unblocked | fixed_3r | BE @ +2.0R | 397 | 44.08 | 1.11 | 0.922 | -0.0243 | -9.64 | 17.72 | 0.651 |
| 1H | Daily | B-Unblocked | fixed_4r | No-BE | 397 | 44.08 | 1.125 | 0.935 | -0.0201 | -7.97 | 18.07 | 0.66 |
| 1H | Daily | B-Unblocked | fixed_4r | BE @ +2.0R | 397 | 44.08 | 1.125 | 0.935 | -0.0201 | -7.97 | 18.07 | 0.66 |
| 1H | Daily | A-Limit (Maker) | fixed_3r | No-BE | 686 | 45.48 | 1.129 | 0.983 | -0.0061 | -4.2 | 30.07 | 0.77 |
| 1H | Daily | A-Limit (Maker) | fixed_3r | BE @ +2.0R | 686 | 45.34 | 1.134 | 0.987 | -0.0046 | -3.18 | 29.03 | 0.772 |
| 1H | Daily | A-Limit (Maker) | fixed_4r | No-BE | 686 | 45.48 | 1.135 | 0.987 | -0.0047 | -3.25 | 30.13 | 0.773 |
| 1H | Daily | A-Limit (Maker) | fixed_4r | BE @ +2.0R | 686 | 45.19 | 1.134 | 0.985 | -0.0052 | -3.55 | 29.08 | 0.774 |
| 1H | Weekly | B-Unblocked | fixed_3r | No-BE | 76 | 40.79 | 1.66 | 1.531 | 0.3092 | 23.5 | 8.86 | 2.185 |
| 1H | Weekly | B-Unblocked | fixed_3r | BE @ +2.0R | 76 | 34.21 | 1.609 | 1.469 | 0.2494 | 18.96 | 7.81 | 2.285 |
| 1H | Weekly | B-Unblocked | fixed_4r | No-BE | 76 | 38.16 | 1.676 | 1.551 | 0.3361 | 25.54 | 7.43 | 2.48 |
| 1H | Weekly | B-Unblocked | fixed_4r | BE @ +2.0R | 76 | 31.58 | 1.687 | 1.539 | 0.2882 | 21.91 | 6.77 | 2.605 |
| 1H | Weekly | A-Limit (Maker) | fixed_3r | No-BE | 371 | 25.07 | 0.898 | 0.851 | -0.1157 | -42.92 | 58.18 | 2.635 |
| 1H | Weekly | A-Limit (Maker) | fixed_3r | BE @ +2.0R | 371 | 22.64 | 0.916 | 0.863 | -0.0973 | -36.11 | 54.9 | 2.705 |
| 1H | Weekly | A-Limit (Maker) | fixed_4r | No-BE | 369 | 21.68 | 0.884 | 0.838 | -0.1312 | -48.42 | 68.81 | 3.127 |
| 1H | Weekly | A-Limit (Maker) | fixed_4r | BE @ +2.0R | 369 | 19.24 | 0.923 | 0.868 | -0.0934 | -34.48 | 58.49 | 3.203 |

## 4. Universe Split: `ALL (BTC+ETH+SOL)` vs. `ALT-ONLY (ETH+SOL)` (Top 4 Configs)

| Configuration | Universe | Trades | WR % | Gross PF | Net PF | Exp (R) | Net Ret % | Max DD % | Avg Win | Avg SL % | Fee % 1R | MFE Med/P75 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R | ALL (BTC+ETH+SOL) | 367 | 25.89 | 1.187 | 1.077 | 0.0529 | 19.4 | 23.1 | 2.84 | 1.399 | 6.45 | 1.102/2.973 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R | ALT-ONLY (ETH+SOL) | 306 | 25.16 | 1.152 | 1.048 | 0.0331 | 10.12 | 23.37 | 2.853 | 1.448 | 6.27 | 1.09/2.884 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE | ALL (BTC+ETH+SOL) | 364 | 28.85 | 1.167 | 1.072 | 0.0551 | 20.06 | 22.38 | 2.844 | 1.398 | 6.36 | 1.105/3.044 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE | ALT-ONLY (ETH+SOL) | 303 | 28.05 | 1.13 | 1.041 | 0.0317 | 9.59 | 22.63 | 2.864 | 1.447 | 6.18 | 1.095/3.038 |
| 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE | ALL (BTC+ETH+SOL) | 364 | 28.57 | 1.167 | 1.004 | 0.0029 | 1.06 | 28.33 | 2.794 | 1.398 | 11.58 | 1.105/3.044 |
| 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE | ALT-ONLY (ETH+SOL) | 303 | 27.72 | 1.13 | 0.976 | -0.0193 | -5.84 | 27.98 | 2.82 | 1.447 | 11.27 | 1.095/3.038 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_4r / No-BE | ALL (BTC+ETH+SOL) | 357 | 22.69 | 1.087 | 1.0 | 0.0002 | 0.08 | 39.16 | 3.668 | 1.399 | 6.67 | 1.145/3.182 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_4r / No-BE | ALT-ONLY (ETH+SOL) | 296 | 21.62 | 1.03 | 0.951 | -0.0413 | -12.24 | 39.62 | 3.701 | 1.449 | 6.49 | 1.126/3.174 |

## 4b. Per-Symbol Breakdown (`B-BTC_USDT` vs. `B-ETH_USDT` vs. `B-SOL_USDT`)

_Includes Top 4 qualified configs (`>= 100` trades) plus best small-sample (`< 100` trades) outlier for full visibility._

| Configuration | Symbol | Trades | WR % | Gross PF | Net PF | Exp (R) | Net Ret % | Max DD % | Avg SL % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R | B-BTC_USDT | 61 | 29.51 | 1.372 | 1.227 | 0.1521 | 9.28 | 6.3 | 1.156 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R | B-ETH_USDT | 119 | 27.73 | 1.246 | 1.132 | 0.0916 | 10.91 | 16.26 | 1.337 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R | B-SOL_USDT | 187 | 23.53 | 1.091 | 0.994 | -0.0042 | -0.78 | 14.15 | 1.518 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE | B-BTC_USDT | 61 | 32.79 | 1.364 | 1.234 | 0.1716 | 10.47 | 7.95 | 1.156 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE | B-ETH_USDT | 118 | 29.66 | 1.213 | 1.112 | 0.0851 | 10.04 | 17.62 | 1.335 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE | B-SOL_USDT | 185 | 27.03 | 1.078 | 0.997 | -0.0024 | -0.45 | 18.19 | 1.519 |
| 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE | B-BTC_USDT | 61 | 32.79 | 1.364 | 1.148 | 0.1132 | 6.9 | 9.2 | 1.156 |
| 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE | B-ETH_USDT | 118 | 29.66 | 1.213 | 1.04 | 0.0315 | 3.71 | 20.18 | 1.335 |
| 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE | B-SOL_USDT | 185 | 26.49 | 1.078 | 0.936 | -0.0516 | -9.55 | 21.07 | 1.519 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_4r / No-BE | B-BTC_USDT | 61 | 27.87 | 1.384 | 1.257 | 0.202 | 12.32 | 7.01 | 1.156 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_4r / No-BE | B-ETH_USDT | 116 | 24.14 | 1.199 | 1.101 | 0.0829 | 9.62 | 22.13 | 1.335 |
| 15m / Weekly / A-Limit(maker_limit) / fixed_4r / No-BE | B-SOL_USDT | 180 | 20.0 | 0.927 | 0.858 | -0.1214 | -21.86 | 32.03 | 1.522 |
| 1H / Weekly / B-Unblocked / htf_ema_trail / No-BE | B-BTC_USDT | 28 | 42.86 | 1.658 | 1.512 | 0.2893 | 8.1 | 4.5 | 2.909 |
| 1H / Weekly / B-Unblocked / htf_ema_trail / No-BE | B-ETH_USDT | 22 | 45.45 | 1.982 | 1.824 | 0.4232 | 9.31 | 3.71 | 3.175 |
| 1H / Weekly / B-Unblocked / htf_ema_trail / No-BE | B-SOL_USDT | 26 | 42.31 | 1.604 | 1.489 | 0.2736 | 7.11 | 5.76 | 3.531 |

## 5. Year-by-Year Consistency (2023–2026 — Top 3 Qualified Configs with `Trades >= 100`)

### #1: 15m / Weekly / A-Limit(maker_limit) / fixed_3r / BE@2R

| Year | ALL Trades | ALL Gross PF | ALL Net PF | ALL Net Ret % | ALL Max DD % | ETH+SOL Trades | ETH+SOL Net PF | ETH+SOL Net Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 15 | 1.0 | 0.917 | -0.8 | 4.46 | 14 | 0.926 | -0.71 |
| 2024 | 140 | 1.312 | 1.192 | 17.74 | 17.01 | 117 | 1.158 | 12.37 |
| 2025 | 128 | 1.352 | 1.23 | 19.24 | 16.67 | 112 | 1.259 | 18.59 |
| 2026 | 84 | 0.822 | 0.74 | -16.77 | 26.38 | 63 | 0.598 | -20.12 |

### #2: 15m / Weekly / A-Limit(maker_limit) / fixed_3r / No-BE

| Year | ALL Trades | ALL Gross PF | ALL Net PF | ALL Net Ret % | ALL Max DD % | ETH+SOL Trades | ETH+SOL Net PF | ETH+SOL Net Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 15 | 1.5 | 1.403 | 4.26 | 3.19 | 14 | 1.123 | 1.3 |
| 2024 | 138 | 1.157 | 1.065 | 6.93 | 22.19 | 115 | 1.051 | 4.56 |
| 2025 | 127 | 1.385 | 1.276 | 25.46 | 13.3 | 111 | 1.308 | 24.81 |
| 2026 | 84 | 0.838 | 0.761 | -16.6 | 26.21 | 63 | 0.61 | -21.08 |

### #3: 15m / Weekly / A-Limit(taker_rt) / fixed_3r / No-BE

| Year | ALL Trades | ALL Gross PF | ALL Net PF | ALL Net Ret % | ALL Max DD % | ETH+SOL Trades | ETH+SOL Net PF | ETH+SOL Net Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 15 | 1.5 | 1.324 | 3.53 | 3.46 | 14 | 1.061 | 0.66 |
| 2024 | 138 | 1.157 | 0.999 | -0.14 | 24.83 | 115 | 0.987 | -1.23 |
| 2025 | 127 | 1.385 | 1.197 | 18.88 | 14.92 | 111 | 1.228 | 19.06 |
| 2026 | 84 | 0.838 | 0.707 | -21.2 | 29.92 | 63 | 0.567 | -24.33 |
