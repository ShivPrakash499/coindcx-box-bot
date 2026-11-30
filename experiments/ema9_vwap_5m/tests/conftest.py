"""Ensure repo root is on sys.path so `pytest experiments/ema9_vwap_5m/tests/` runs cleanly."""
from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parents[3])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
