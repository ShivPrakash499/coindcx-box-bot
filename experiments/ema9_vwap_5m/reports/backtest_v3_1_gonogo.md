# Pure 9 EMA + Session VWAP (v3.1 Bug-Fix Audit) — Final Go / No-Go Benchmark Report

## FINAL AUTOMATED VERDICT: FINAL NO-GO — RETIRE 9 EMA + VWAP STRATEGY

> 1 config(s) cleared standard fees (`15m / Weekly / B-Unblocked / htf_ema21_trail [ETH+SOL]`), **but ZERO configurations cleared all 4 live-readiness gates after CoinDCX India 18% GST** (`0.059%` taker + `0.02%` slip = `0.158%` RT; `0.0236%` maker).  
> **Hard Structural Invariant Audit (All Runs):** `CHOP Trades = 0`, `Balance-Zone (±0.5σ) Trades = 0`, `NEUTRAL_HTF Trades = 0`, `Whipsaw (cross>=2) Trades = 0`, `Warmup Trades = 0` (**STRICT ZERO-VIOLATION VERIFIED**).  
> **Strict Isolation:** Reused cached 3-year CoinDCX Parquet datasets (`2023-12-01` → `2026-11-30`), causally resampled (`15m`/`1H`/`4H`).

### Automated 4-Gate Scorecard (Top 10 Candidates — Standard & CoinDCX 18% GST)

| Config [Universe] | Trades (>=150) | Std Net PF | GST Net PF (>=1.25) | Pos Yrs (GST) | Max DD (GST) | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| 15m / Weekly / B-Unblocked / htf_ema21_trail [ETH+SOL] | 539 PASS | 1.261 PASS | 1.241 FAIL | 4/4 PASS | 25.6% PASS | NO-GO |
| 1H / Weekly / B-Unblocked / htf_ema9_trail [ETH+SOL] | 279 PASS | 1.24 FAIL | 1.229 FAIL | 3/4 PASS | 20.38% PASS | NO-GO |
| 1H / Weekly / B-Unblocked / htf_ema21_trail [ETH+SOL] | 268 PASS | 1.233 FAIL | 1.221 FAIL | 2/4 FAIL | 22.46% PASS | NO-GO |
| 15m / Weekly / B-Unblocked / htf_ema21_trail [ALL] | 724 PASS | 1.193 FAIL | 1.173 FAIL | 4/4 PASS | 28.21% PASS | NO-GO |
| 1H / Daily / A-Limit(Maker) / fixed_4r [ALL] | 647 PASS | 1.166 FAIL | 1.158 FAIL | 3/4 PASS | 37.56% FAIL | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail [ALL] | 614 PASS | 1.143 FAIL | 1.132 FAIL | 3/4 PASS | 45.49% FAIL | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema9_trail [ALL] | 655 PASS | 1.137 FAIL | 1.126 FAIL | 2/4 FAIL | 38.28% FAIL | NO-GO |
| 1H / Daily / B-Unblocked / htf_ema9_trail [ETH+SOL] | 352 PASS | 1.137 FAIL | 1.126 FAIL | 2/4 FAIL | 22.62% PASS | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail [ETH+SOL] | 486 PASS | 1.134 FAIL | 1.124 FAIL | 2/4 FAIL | 38.05% FAIL | NO-GO |
| 1H / Daily / A-Limit(Taker) / fixed_4r [ALL] | 647 PASS | 1.122 FAIL | 1.109 FAIL | 3/4 PASS | 39.91% FAIL | NO-GO |

## 1. Before vs. After Bug-Fix Diagnostics

### 1a. Mon–Sun Weekday Distribution on `1H / Weekly / B-Unblocked` (Fix 1: Weekly VWAP Inertia + Fix 2 & 3)

| Weekday | v3 Trend % (Buggy) | v3.1 Trend % (ER20) | v3.1 Breakout % (ER8) | v3 B-Unblocked Trades | v3.1 B-Unblocked Trades |
| --- | --- | --- | --- | --- | --- |
| Mon | 11.66 | 12.38 | 15.21 | 48 | 109 |
| Tue | 23.85 | 27.07 | 28.3 | 17 | 73 |
| Wed | 17.77 | 25.12 | 29.22 | 4 | 61 |
| Thu | 16.6 | 26.5 | 29.8 | 4 | 52 |
| Fri | 14.98 | 24.45 | 28.71 | 2 | 61 |
| Sat | 6.54 | 16.92 | 20.67 | 1 | 18 |
| Sun | 4.9 | 15.04 | 18.67 | 0 | 31 |

### 1b. UTC Hour Distribution on `1H / Daily` (Fix 2: 00:00–12:00 UTC 4H HTF Blackout Removed)

| UTC Window | v3 Non-Neutral HTF % | v3.1 Non-Neutral HTF % | v3 Trend % | v3.1 Trend % (ER20) | v3.1 Breakout % (ER8) |
| --- | --- | --- | --- | --- | --- |
| 00-03 UTC | 57.35 | 72.22 | 0.05 | 0.13 | 0.19 |
| 04-07 UTC | 0.0 | 71.61 | 0.0 | 0.99 | 2.31 |
| 08-11 UTC | 15.95 | 71.91 | 3.18 | 8.67 | 14.12 |
| 12-15 UTC | 62.85 | 71.5 | 14.8 | 14.2 | 19.98 |
| 16-19 UTC | 62.9 | 70.04 | 21.25 | 21.44 | 26.83 |
| 20-23 UTC | 72.95 | 71.66 | 23.54 | 22.81 | 25.58 |

### 1c. Reset Flattening A/B (`flatten_at_reset=False` vs. `True` — Fix 4)

| TF / Anchor | Exit | Flatten at Reset | Trades | Reset Exits | WR % | Gross PF | Net PF | Avg Win (R) | Net Ret % | Max DD % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1H / Weekly | fixed_3r | False (v3.1) | 375 | 0 | 24.27 | 0.961 | 0.89 | 2.939 | -32.94 | 43.75 |
| 1H / Weekly | fixed_3r | True (Legacy) | 455 | 126 | 36.04 | 1.246 | 1.132 | 1.915 | 36.72 | 15.14 |
| 1H / Weekly | htf_ema9_trail | False (v3.1) | 405 | 0 | 33.09 | 1.151 | 1.058 | 2.24 | 16.47 | 32.21 |
| 1H / Weekly | htf_ema9_trail | True (Legacy) | 474 | 130 | 39.66 | 1.313 | 1.187 | 1.698 | 50.37 | 18.2 |
| 1H / Weekly | htf_ema21_trail | False (v3.1) | 385 | 0 | 31.69 | 1.169 | 1.075 | 2.387 | 20.21 | 37.7 |
| 1H / Weekly | htf_ema21_trail | True (Legacy) | 462 | 152 | 37.88 | 1.254 | 1.135 | 1.749 | 36.37 | 22.76 |
| 1H / Daily | fixed_3r | False (v3.1) | 450 | 0 | 25.11 | 1.006 | 0.932 | 2.942 | -24.29 | 47.66 |
| 1H / Daily | fixed_3r | True (Legacy) | 835 | 646 | 43.83 | 1.066 | 0.887 | 0.687 | -31.99 | 38.03 |
| 1H / Daily | htf_ema9_trail | False (v3.1) | 521 | 0 | 31.48 | 1.12 | 1.029 | 2.317 | 10.88 | 39.2 |
| 1H / Daily | htf_ema9_trail | True (Legacy) | 835 | 660 | 43.83 | 1.037 | 0.861 | 0.667 | -39.28 | 44.24 |
| 1H / Daily | htf_ema21_trail | False (v3.1) | 482 | 0 | 26.76 | 1.107 | 1.022 | 2.892 | 8.09 | 46.13 |
| 1H / Daily | htf_ema21_trail | True (Legacy) | 835 | 659 | 43.83 | 1.037 | 0.861 | 0.667 | -39.3 | 44.26 |

## 2. v3.1 Regime Distribution (`15m` & `1H` × `Daily` vs. `Weekly`)

| TF | Anchor | Total Bars (3 coins) | UPTREND % | DOWNTREND % | CHOP % (Zero Trades) |
| --- | --- | --- | --- | --- | --- |
| 15m | daily_vwap | 315308 | 9.2 | 8.63 | 82.17 |
| 15m | weekly_vwap | 315308 | 7.21 | 7.08 | 85.71 |
| 1H | daily_vwap | 78831 | 6.02 | 5.35 | 88.63 |
| 1H | weekly_vwap | 78831 | 10.82 | 10.24 | 78.94 |

## 3. Master Benchmark Matrix (`flatten_at_reset=False`, `No-BE` Primary — All 4 Exits)

| TF | Anchor | Setup | Exit | Trades | CHOP | WR % | Gross PF | Net PF | Exp (R) | Net Ret % | Max DD % | Avg Win | Avg Loss | Avg SL % | Fee % 1R | MFE Med/P75 | Streak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m | Daily | B-Unblocked | fixed_3r | 1196 | 0 | 26.92 | 1.101 | 0.968 | -0.0261 | -31.19 | 93.01 | 2.888 | -1.1 | 1.725 | 9.97 | 1.064/3.022 | 22 |
| 15m | Daily | B-Unblocked | fixed_4r | 1099 | 0 | 22.38 | 1.147 | 1.017 | 0.0143 | 15.71 | 84.01 | 3.877 | -1.1 | 1.728 | 9.95 | 1.061/3.333 | 20 |
| 15m | Daily | B-Unblocked | htf_ema9_trail | 1302 | 0 | 31.72 | 1.109 | 0.964 | -0.0267 | -34.81 | 116.36 | 2.25 | -1.085 | 1.704 | 10.02 | 1.08/2.435 | 21 |
| 15m | Daily | B-Unblocked | htf_ema21_trail | 1226 | 0 | 29.93 | 1.144 | 0.996 | -0.0029 | -3.49 | 88.25 | 2.519 | -1.08 | 1.682 | 10.12 | 1.059/2.606 | 20 |
| 15m | Daily | A-Limit(Maker) | fixed_3r | 1546 | 0 | 25.36 | 1.014 | 0.931 | -0.0551 | -85.12 | 117.12 | 2.951 | -1.076 | 1.345 | 6.56 | 1.187/3.001 | 27 |
| 15m | Daily | A-Limit(Maker) | fixed_4r | 1430 | 0 | 20.56 | 1.027 | 0.946 | -0.046 | -65.81 | 101.68 | 3.936 | -1.077 | 1.345 | 6.78 | 1.216/3.074 | 30 |
| 15m | Daily | A-Limit(Maker) | htf_ema9_trail | 1577 | 0 | 30.75 | 0.958 | 0.854 | -0.1061 | -167.31 | 167.04 | 2.016 | -1.049 | 1.305 | 7.76 | 1.201/2.513 | 20 |
| 15m | Daily | A-Limit(Maker) | htf_ema21_trail | 1452 | 0 | 27.13 | 1.011 | 0.908 | -0.07 | -101.64 | 116.43 | 2.54 | -1.042 | 1.298 | 7.79 | 1.214/2.601 | 20 |
| 15m | Daily | A-Limit(Taker) | fixed_3r | 1546 | 0 | 25.36 | 1.014 | 0.87 | -0.1082 | -167.24 | 184.59 | 2.866 | -1.119 | 1.345 | 11.87 | 1.187/3.001 | 27 |
| 15m | Daily | A-Limit(Taker) | fixed_4r | 1430 | 0 | 20.56 | 1.027 | 0.891 | -0.0971 | -138.85 | 165.31 | 3.852 | -1.119 | 1.345 | 11.89 | 1.216/3.074 | 30 |
| 15m | Daily | A-Limit(Taker) | htf_ema9_trail | 1577 | 0 | 30.18 | 0.958 | 0.803 | -0.1492 | -235.27 | 222.65 | 2.012 | -1.083 | 1.305 | 12.07 | 1.201/2.513 | 21 |
| 15m | Daily | A-Limit(Taker) | htf_ema21_trail | 1452 | 0 | 26.58 | 1.011 | 0.857 | -0.1133 | -164.49 | 163.02 | 2.55 | -1.078 | 1.298 | 12.12 | 1.214/2.601 | 20 |
| 15m | Weekly | B-Unblocked | fixed_3r | 662 | 0 | 27.34 | 1.119 | 0.983 | -0.0136 | -9.02 | 35.98 | 2.869 | -1.098 | 1.759 | 9.99 | 1.089/3.024 | 16 |
| 15m | Weekly | B-Unblocked | fixed_4r | 632 | 0 | 21.68 | 1.093 | 0.969 | -0.0268 | -16.93 | 46.21 | 3.848 | -1.099 | 1.766 | 9.97 | 1.084/3.326 | 17 |
| 15m | Weekly | B-Unblocked | htf_ema9_trail | 734 | 0 | 35.01 | 1.248 | 1.084 | 0.0593 | 43.54 | 35.32 | 2.192 | -1.09 | 1.74 | 10.03 | 1.112/2.483 | 15 |
| 15m | Weekly | B-Unblocked | htf_ema21_trail | 724 | 0 | 32.87 | 1.367 | 1.193 | 0.1387 | 100.41 | 27.18 | 2.605 | -1.069 | 1.741 | 10.03 | 1.112/2.637 | 15 |
| 15m | Weekly | A-Limit(Maker) | fixed_3r | 390 | 0 | 23.85 | 0.921 | 0.847 | -0.1247 | -48.64 | 54.43 | 2.906 | -1.074 | 1.386 | 6.44 | 0.916/2.79 | 17 |
| 15m | Weekly | A-Limit(Maker) | fixed_4r | 378 | 0 | 19.58 | 0.949 | 0.876 | -0.1074 | -40.58 | 50.43 | 3.863 | -1.074 | 1.387 | 6.63 | 0.909/2.79 | 19 |
| 15m | Weekly | A-Limit(Maker) | htf_ema9_trail | 389 | 0 | 30.59 | 0.903 | 0.809 | -0.1401 | -54.51 | 59.25 | 1.935 | -1.055 | 1.367 | 7.45 | 0.915/2.465 | 14 |
| 15m | Weekly | A-Limit(Maker) | htf_ema21_trail | 387 | 0 | 26.61 | 0.894 | 0.804 | -0.1492 | -57.74 | 61.49 | 2.301 | -1.038 | 1.363 | 7.46 | 0.912/2.562 | 15 |
| 15m | Weekly | A-Limit(Taker) | fixed_3r | 390 | 0 | 23.59 | 0.921 | 0.793 | -0.1755 | -68.45 | 71.76 | 2.855 | -1.111 | 1.386 | 11.52 | 0.916/2.79 | 17 |
| 15m | Weekly | A-Limit(Taker) | fixed_4r | 378 | 0 | 19.31 | 0.949 | 0.826 | -0.1565 | -59.14 | 63.62 | 3.834 | -1.111 | 1.387 | 11.54 | 0.909/2.79 | 19 |
| 15m | Weekly | A-Limit(Taker) | htf_ema9_trail | 389 | 0 | 29.82 | 0.903 | 0.762 | -0.1815 | -70.61 | 73.84 | 1.944 | -1.085 | 1.367 | 11.58 | 0.915/2.465 | 14 |
| 15m | Weekly | A-Limit(Taker) | htf_ema21_trail | 387 | 0 | 25.06 | 0.894 | 0.759 | -0.1907 | -73.79 | 75.88 | 2.402 | -1.058 | 1.363 | 11.61 | 0.912/2.562 | 26 |
| 1H | Daily | B-Unblocked | fixed_3r | 450 | 0 | 25.11 | 1.006 | 0.932 | -0.054 | -24.29 | 47.66 | 2.942 | -1.059 | 3.046 | 5.84 | 1.081/2.994 | 15 |
| 1H | Daily | B-Unblocked | fixed_4r | 357 | 0 | 21.29 | 1.076 | 1.003 | 0.0027 | 0.95 | 34.27 | 3.921 | -1.057 | 3.159 | 5.72 | 1.103/2.975 | 18 |
| 1H | Daily | B-Unblocked | htf_ema9_trail | 521 | 0 | 31.48 | 1.12 | 1.029 | 0.0209 | 10.88 | 39.2 | 2.317 | -1.034 | 3.013 | 5.89 | 1.081/2.503 | 14 |
| 1H | Daily | B-Unblocked | htf_ema21_trail | 482 | 0 | 26.76 | 1.107 | 1.022 | 0.0168 | 8.09 | 46.13 | 2.892 | -1.034 | 2.95 | 5.94 | 1.023/2.502 | 13 |
| 1H | Daily | A-Limit(Maker) | fixed_3r | 708 | 0 | 27.68 | 1.148 | 1.089 | 0.0671 | 47.48 | 29.62 | 2.978 | -1.047 | 2.156 | 4.03 | 1.209/3.043 | 28 |
| 1H | Daily | A-Limit(Maker) | fixed_4r | 647 | 0 | 23.49 | 1.228 | 1.166 | 0.1332 | 86.16 | 37.12 | 3.978 | -1.047 | 2.157 | 4.15 | 1.25/3.549 | 25 |
| 1H | Daily | A-Limit(Maker) | htf_ema9_trail | 655 | 0 | 31.76 | 1.218 | 1.137 | 0.0943 | 61.77 | 37.42 | 2.468 | -1.01 | 2.098 | 4.86 | 1.227/2.836 | 15 |
| 1H | Daily | A-Limit(Maker) | htf_ema21_trail | 614 | 0 | 28.5 | 1.221 | 1.143 | 0.103 | 63.22 | 44.84 | 2.895 | -1.01 | 2.087 | 4.88 | 1.191/2.897 | 17 |
| 1H | Daily | A-Limit(Taker) | fixed_3r | 708 | 0 | 27.68 | 1.148 | 1.042 | 0.0328 | 23.2 | 32.25 | 2.923 | -1.073 | 2.156 | 7.46 | 1.209/3.043 | 28 |
| 1H | Daily | A-Limit(Taker) | fixed_4r | 647 | 0 | 23.49 | 1.228 | 1.122 | 0.1001 | 64.76 | 39.23 | 3.923 | -1.074 | 2.157 | 7.46 | 1.25/3.549 | 25 |
| 1H | Daily | A-Limit(Taker) | htf_ema9_trail | 655 | 0 | 31.45 | 1.218 | 1.095 | 0.0673 | 44.09 | 40.83 | 2.464 | -1.032 | 2.098 | 7.56 | 1.227/2.836 | 15 |
| 1H | Daily | A-Limit(Taker) | htf_ema21_trail | 614 | 0 | 28.01 | 1.221 | 1.102 | 0.0759 | 46.58 | 47.42 | 2.918 | -1.03 | 2.087 | 7.59 | 1.191/2.897 | 17 |
| 1H | Weekly | B-Unblocked | fixed_3r | 375 | 0 | 24.27 | 0.961 | 0.89 | -0.0878 | -32.94 | 43.75 | 2.939 | -1.058 | 3.012 | 5.85 | 1.052/2.73 | 20 |
| 1H | Weekly | B-Unblocked | fixed_4r | 355 | 0 | 18.87 | 0.931 | 0.866 | -0.115 | -40.83 | 49.12 | 3.937 | -1.058 | 2.987 | 5.87 | 1.043/2.622 | 27 |
| 1H | Weekly | B-Unblocked | htf_ema9_trail | 405 | 0 | 33.09 | 1.151 | 1.058 | 0.0407 | 16.47 | 32.21 | 2.24 | -1.047 | 2.981 | 5.92 | 1.066/2.512 | 18 |
| 1H | Weekly | B-Unblocked | htf_ema21_trail | 385 | 0 | 31.69 | 1.169 | 1.075 | 0.0525 | 20.21 | 37.7 | 2.387 | -1.03 | 2.952 | 5.97 | 1.095/2.632 | 13 |
| 1H | Weekly | A-Limit(Maker) | fixed_3r | 530 | 0 | 22.64 | 0.878 | 0.833 | -0.1355 | -71.82 | 86.87 | 2.979 | -1.047 | 2.173 | 4.12 | 0.963/2.529 | 20 |
| 1H | Weekly | A-Limit(Maker) | fixed_4r | 499 | 0 | 19.64 | 0.978 | 0.928 | -0.0602 | -30.06 | 59.25 | 3.979 | -1.047 | 2.149 | 4.22 | 0.974/2.651 | 23 |
| 1H | Weekly | A-Limit(Maker) | htf_ema9_trail | 522 | 0 | 29.12 | 0.966 | 0.902 | -0.0715 | -37.32 | 55.17 | 2.255 | -1.027 | 2.124 | 4.76 | 0.972/2.462 | 21 |
| 1H | Weekly | A-Limit(Maker) | htf_ema21_trail | 504 | 0 | 24.8 | 0.926 | 0.866 | -0.1006 | -50.7 | 73.13 | 2.612 | -0.995 | 2.119 | 4.78 | 0.983/2.542 | 21 |
| 1H | Weekly | A-Limit(Taker) | fixed_3r | 530 | 0 | 22.64 | 0.878 | 0.798 | -0.1676 | -88.81 | 101.6 | 2.927 | -1.073 | 2.173 | 7.32 | 0.963/2.529 | 20 |
| 1H | Weekly | A-Limit(Taker) | fixed_4r | 499 | 0 | 19.64 | 0.978 | 0.894 | -0.0916 | -45.73 | 72.01 | 3.927 | -1.074 | 2.149 | 7.36 | 0.974/2.651 | 23 |
| 1H | Weekly | A-Limit(Taker) | htf_ema9_trail | 522 | 0 | 28.93 | 0.966 | 0.869 | -0.098 | -51.13 | 67.3 | 2.244 | -1.051 | 2.124 | 7.41 | 0.972/2.462 | 21 |
| 1H | Weekly | A-Limit(Taker) | htf_ema21_trail | 504 | 0 | 24.01 | 0.926 | 0.835 | -0.1271 | -64.08 | 85.52 | 2.672 | -1.011 | 2.119 | 7.43 | 0.983/2.542 | 21 |

## 4. Top Qualified Configs — CoinDCX India 18% GST Friction Audit (`0.059%` Taker / `0.0236%` Maker)

| Configuration | Universe | Trades | Gross PF | Std Net PF | GST Net PF | GST Net Ret % | GST Max DD % | GST Fee % 1R | GST 4-Gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m / Weekly / B-Unblocked / htf_ema21_trail | ALL | 724 | 1.367 | 1.193 | 1.173 | 91.07 | 28.21 | 11.32 | NO-GO |
| 15m / Weekly / B-Unblocked / htf_ema21_trail | ETH+SOL | 539 | 1.429 | 1.261 | 1.241 | 94.16 | 25.6 | 10.6 | NO-GO |
| 1H / Daily / A-Limit(Maker) / fixed_4r | ALL | 647 | 1.228 | 1.166 | 1.158 | 82.27 | 37.56 | 4.75 | NO-GO |
| 1H / Daily / A-Limit(Maker) / fixed_4r | ETH+SOL | 507 | 1.121 | 1.066 | 1.059 | 24.41 | 37.15 | 4.65 | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail | ALL | 614 | 1.221 | 1.143 | 1.132 | 59.02 | 45.49 | 5.56 | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail | ETH+SOL | 486 | 1.208 | 1.134 | 1.124 | 44.68 | 38.05 | 5.38 | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema9_trail | ALL | 655 | 1.218 | 1.137 | 1.126 | 57.32 | 38.28 | 5.54 | NO-GO |
| 1H / Daily / A-Limit(Maker) / htf_ema9_trail | ETH+SOL | 518 | 1.174 | 1.099 | 1.089 | 32.64 | 34.65 | 5.35 | NO-GO |
| 1H / Daily / A-Limit(Taker) / fixed_4r | ALL | 647 | 1.228 | 1.122 | 1.109 | 58.55 | 39.91 | 8.42 | NO-GO |
| 1H / Daily / A-Limit(Taker) / fixed_4r | ETH+SOL | 507 | 1.121 | 1.027 | 1.015 | 6.62 | 39.22 | 8.16 | NO-GO |

## 5. Per-Symbol Breakdown (`B-BTC_USDT` vs. `B-ETH_USDT` vs. `B-SOL_USDT`) — Top 3 Qualified Configs

| Configuration | Symbol | Trades | WR % | Gross PF | Std Net PF | GST Net PF | GST Net Ret % | GST Max DD % | Avg SL % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 15m / Weekly / B-Unblocked / htf_ema21_trail | B-BTC_USDT | 185 | 33.51 | 1.183 | 0.998 | 0.977 | -3.09 | 20.99 | 1.356 |
| 15m / Weekly / B-Unblocked / htf_ema21_trail | B-ETH_USDT | 259 | 36.68 | 1.919 | 1.682 | 1.654 | 117.49 | 11.76 | 1.644 |
| 15m / Weekly / B-Unblocked / htf_ema21_trail | B-SOL_USDT | 280 | 28.93 | 1.019 | 0.903 | 0.889 | -23.33 | 36.88 | 2.085 |
| 1H / Daily / A-Limit(Maker) / fixed_4r | B-BTC_USDT | 140 | 29.29 | 1.657 | 1.564 | 1.551 | 57.86 | 10.84 | 1.895 |
| 1H / Daily / A-Limit(Maker) / fixed_4r | B-ETH_USDT | 223 | 20.18 | 1.011 | 0.957 | 0.95 | -9.39 | 37.38 | 2.015 |
| 1H / Daily / A-Limit(Maker) / fixed_4r | B-SOL_USDT | 284 | 23.24 | 1.211 | 1.155 | 1.148 | 33.8 | 22.96 | 2.398 |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail | B-BTC_USDT | 128 | 32.81 | 1.276 | 1.179 | 1.166 | 14.34 | 15.44 | 1.786 |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail | B-ETH_USDT | 205 | 25.37 | 1.004 | 0.936 | 0.927 | -11.41 | 35.66 | 1.965 |
| 1H / Daily / A-Limit(Maker) / htf_ema21_trail | B-SOL_USDT | 281 | 28.83 | 1.364 | 1.287 | 1.276 | 56.09 | 26.49 | 2.313 |

## 6. Year-by-Year Consistency (2023–2026) — Top 3 Qualified Configs

### #1: 15m / Weekly / B-Unblocked / htf_ema21_trail

| Year | ALL Trades | ALL Gross PF | ALL Std Net PF | ALL GST Net PF | ALL GST Ret % | ALL GST DD % | ETH+SOL Trades | ETH+SOL GST PF | ETH+SOL GST Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 19 | 1.507 | 1.265 | 1.238 | 2.54 | 4.04 | 16 | 1.613 | 5.02 |
| 2024 | 254 | 1.287 | 1.13 | 1.112 | 21.5 | 28.72 | 180 | 1.141 | 19.48 |
| 2025 | 243 | 1.529 | 1.35 | 1.329 | 57.92 | 15.93 | 192 | 1.45 | 61.61 |
| 2026 | 208 | 1.267 | 1.083 | 1.062 | 9.1 | 23.01 | 151 | 1.075 | 8.04 |

### #2: 1H / Daily / A-Limit(Maker) / fixed_4r

| Year | ALL Trades | ALL Gross PF | ALL Std Net PF | ALL GST Net PF | ALL GST Ret % | ALL GST DD % | ETH+SOL Trades | ETH+SOL GST PF | ETH+SOL GST Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 25 | 1.263 | 1.201 | 1.193 | 3.86 | 9.05 | 20 | 1.265 | 4.16 |
| 2024 | 241 | 1.239 | 1.179 | 1.171 | 33.03 | 38.77 | 177 | 0.933 | -9.96 |
| 2025 | 224 | 1.365 | 1.297 | 1.288 | 50.61 | 28.37 | 184 | 1.188 | 27.64 |
| 2026 | 157 | 1.024 | 0.968 | 0.961 | -5.22 | 21.6 | 126 | 1.025 | 2.57 |

### #3: 1H / Daily / A-Limit(Maker) / htf_ema21_trail

| Year | ALL Trades | ALL Gross PF | ALL Std Net PF | ALL GST Net PF | ALL GST Ret % | ALL GST DD % | ETH+SOL Trades | ETH+SOL GST PF | ETH+SOL GST Ret % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2023 | 22 | 0.605 | 0.569 | 0.564 | -8.2 | 13.15 | 17 | 0.775 | -3.08 |
| 2024 | 230 | 1.251 | 1.174 | 1.163 | 26.93 | 42.31 | 174 | 0.943 | -7.4 |
| 2025 | 205 | 1.34 | 1.255 | 1.243 | 34.5 | 29.16 | 170 | 1.284 | 34.27 |
| 2026 | 157 | 1.133 | 1.058 | 1.048 | 5.79 | 34.48 | 125 | 1.217 | 20.89 |
