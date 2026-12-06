"""
UI-Only 3D Isometric Icon & Frosted Theme Helper for Crypto Trade Pro Terminal.
Contains zero trading, strategy, or execution logic.
"""
from __future__ import annotations

import base64
import functools
import itertools
import os
import re

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_ASSETS_DIR = os.path.join(_ROOT_DIR, "assets")
_ICONS_3D_DIR = os.path.join(_ASSETS_DIR, "icons_3d")
_SVG_ID_COUNTER = itertools.count(1)

# Clean emoji-free display labels for the 7 main navigation sections
# (preserves internal NAV_SECTIONS keys for deep links, email links, and session state).
NAV_SECTION_DISPLAY: dict[str, str] = {
    "⚡ Signals": "Signals  —  Live High-Vol Scanner & Watchlist",
    "🎯 Execute": "Execute  —  Order Ticket & Bracket Builder",
    "📊 Positions": "Positions  —  Live Trades & Open Orders",
    "💰 Funds": "Funds  —  Futures Capital & Ledger",
    "📈 Chart & Levels": "Chart & Levels  —  Live Candlesticks & Box Zones",
    "🧪 Backtest": "Backtest  —  Main-Parity Portfolio Simulator",
    "🤖 AI Advisor": "AI Advisor  —  Live Quant & Trade Diagnostics",
}

NAV_SECTION_SHORT: dict[str, str] = {
    "⚡ Signals": "Signals",
    "🎯 Execute": "Execute",
    "📊 Positions": "Positions",
    "💰 Funds": "Funds",
    "📈 Chart & Levels": "Chart & Levels",
    "🧪 Backtest": "Backtest",
    "🤖 AI Advisor": "AI Advisor",
}

NAV_SECTION_ICON: dict[str, str] = {
    "⚡ Signals": "signals",
    "🎯 Execute": "execute",
    "📊 Positions": "positions",
    "💰 Funds": "funds",
    "📈 Chart & Levels": "chart",
    "🧪 Backtest": "backtest",
    "🤖 AI Advisor": "ai",
}


@functools.lru_cache(maxsize=8)
def load_bg_data_uri(is_light: bool, compact: bool = False) -> str:
    """Loads the local 3D Bull/Bear wallpaper once into memory as a base64 CSS data URI."""
    if compact:
        fname = "bg_light_3d_compact.jpg" if is_light else "bg_dark_3d_compact.jpg"
    else:
        fname = "bg_light_3d.jpg" if is_light else "bg_dark_3d.jpg"
    fpath = os.path.join(_ASSETS_DIR, fname)
    if not os.path.exists(fpath):
        return ""
    try:
        with open(fpath, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return ""


@functools.lru_cache(maxsize=2)
def load_favicon_data_uri() -> str:
    """Loads the combined 3D Bull/Bear medallion PNG as a base64 data URI (for spinning 3D loader & favicon)."""
    fpath = os.path.join(_ASSETS_DIR, "favicon_bull_bear.png")
    if not os.path.exists(fpath):
        return ""
    try:
        with open(fpath, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""


_EMOJI_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+"
)


def strip_emojis(text: str) -> str:
    """Strips plain Unicode emojis while preserving clean ASCII/currency typography."""
    if not text:
        return ""
    cleaned = _EMOJI_RE.sub("", str(text))
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def md_code_to_html(text: str) -> str:
    """Converts inline markdown backticks (`...`) into clean HTML <code> spans."""
    if not text:
        return ""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", str(text))


@functools.lru_cache(maxsize=64)
def _load_icon_png_uri(key: str) -> str:
    """Loads a pre-rendered 96px Retina transparent 3D icon PNG as a base64 data URI (100% DOMPurify-safe)."""
    fpath = os.path.join(_ICONS_3D_DIR, f"{key}.png")
    if not os.path.exists(fpath):
        return ""
    try:
        with open(fpath, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return ""


# Each entry: (top_color, mid_color, bottom_color, rim_color, glow_rgba, inner_svg_markup)
# All gradient IDs are uniquely namespaced per icon key to prevent cross-SVG DOM ID clashes.
_ICON_SPECS: dict[str, tuple[str, str, str, str, str, str]] = {
    "terminal": (
        "#38bdf8", "#2563eb", "#1e3a8a", "#93c5fd", "rgba(56,189,248,0.45)",
        '<polygon points="16,5 25,10 16,15 7,10" fill="#e0f2fe" fill-opacity="0.95"/>'
        '<polygon points="7,10 16,15 16,25 7,20" fill="#60a5fa" fill-opacity="0.92"/>'
        '<polygon points="25,10 16,15 16,25 25,20" fill="#1d4ed8" fill-opacity="0.95"/>'
        '<path d="M16.6 8.5 L12.8 14.5 H16.1 L15.1 20.5 L19.6 13.8 H16.2 Z" fill="#ffffff"/>',
    ),
    "signals": (
        "#fde047", "#f59e0b", "#b45309", "#fef08a", "rgba(245,158,11,0.45)",
        '<path d="M18.2 5.2 L9.5 16.8 H15.6 L13.8 26.8 L22.8 14.6 H16.6 Z" fill="#ffffff" fill-opacity="0.96"/>'
        '<path d="M18.2 5.2 L16.6 14.6 H22.8 L13.8 26.8 L16.2 16.2 Z" fill="#fef08a" fill-opacity="0.65"/>',
    ),
    "manual": (
        "#38bdf8", "#0ea5e9", "#0369a1", "#bae6fd", "rgba(14,165,233,0.45)",
        '<circle cx="16" cy="16" r="8.2" fill="none" stroke="#e0f2fe" stroke-width="2.1" stroke-opacity="0.95"/>'
        '<circle cx="16" cy="16" r="3.6" fill="#ffffff"/>'
        '<path d="M16 5.2 V9.4 M16 22.6 V26.8 M5.2 16 H9.4 M22.6 16 H26.8" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>',
    ),
    "execute": (
        "#34d399", "#059669", "#065f46", "#a7f3d0", "rgba(16,185,129,0.45)",
        '<circle cx="16" cy="16" r="8.5" fill="none" stroke="#ffffff" stroke-width="2" stroke-opacity="0.9"/>'
        '<circle cx="16" cy="16" r="4.5" fill="none" stroke="#a7f3d0" stroke-width="2"/>'
        '<circle cx="16" cy="16" r="2.1" fill="#ffffff"/>'
        '<path d="M21 11 L26 6 M22.5 6 H26 V9.5" stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "positions": (
        "#60a5fa", "#3b82f6", "#1d4ed8", "#bfdbfe", "rgba(59,130,246,0.45)",
        '<rect x="7.5" y="16.5" width="4.4" height="8.5" rx="1.2" fill="#93c5fd"/>'
        '<rect x="13.8" y="11.5" width="4.4" height="13.5" rx="1.2" fill="#e0f2fe"/>'
        '<rect x="20.1" y="7.2" width="4.4" height="17.8" rx="1.2" fill="#ffffff"/>',
    ),
    "funds": (
        "#fcd34d", "#d97706", "#92400e", "#fef3c7", "rgba(217,119,6,0.45)",
        '<ellipse cx="16" cy="21.5" rx="8.2" ry="3.1" fill="#fde68a" fill-opacity="0.85"/>'
        '<ellipse cx="16" cy="16.5" rx="8.2" ry="3.1" fill="#fef3c7" fill-opacity="0.92"/>'
        '<ellipse cx="16" cy="11.5" rx="8.2" ry="3.1" fill="#ffffff"/>'
        '<text x="16" y="13.2" text-anchor="middle" font-size="6.4" font-weight="900" fill="#b45309">₹</text>',
    ),
    "chart": (
        "#2dd4bf", "#0d9488", "#115e59", "#99f6e4", "rgba(20,184,166,0.45)",
        '<line x1="10.5" y1="8" x2="10.5" y2="24" stroke="#a7f3d0" stroke-width="1.6" stroke-linecap="round"/>'
        '<rect x="8.3" y="12" width="4.4" height="8" rx="1" fill="#4ade80"/>'
        '<line x1="16.5" y1="10" x2="16.5" y2="24.5" stroke="#fecdd3" stroke-width="1.6" stroke-linecap="round"/>'
        '<rect x="14.3" y="13.5" width="4.4" height="6.8" rx="1" fill="#fb7185"/>'
        '<line x1="22.5" y1="6.5" x2="22.5" y2="21" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round"/>'
        '<rect x="20.3" y="9" width="4.4" height="8.5" rx="1" fill="#ffffff"/>',
    ),
    "backtest": (
        "#a78bfa", "#7c3aed", "#4c1d95", "#ddd6fe", "rgba(124,58,237,0.45)",
        '<path d="M13 7 H19 M14.2 7 V12.8 L8.8 22.2 C8.2 23.3 9 24.6 10.2 24.6 H21.8 C23 24.6 23.8 23.3 23.2 22.2 L17.8 12.8 V7" fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M11 19.5 H21 L22.6 22.5 C22.9 23.1 22.4 23.7 21.8 23.7 H10.2 C9.6 23.7 9.1 23.1 9.4 22.5 Z" fill="#c4b5fd"/>',
    ),
    "ai": (
        "#818cf8", "#4f46e5", "#312e81", "#c7d2fe", "rgba(99,102,241,0.5)",
        '<ellipse cx="16" cy="16" rx="9.5" ry="4.2" transform="rotate(-28 16 16)" fill="none" stroke="#c7d2fe" stroke-width="1.6"/>'
        '<ellipse cx="16" cy="16" rx="9.5" ry="4.2" transform="rotate(28 16 16)" fill="none" stroke="#e0e7ff" stroke-width="1.6"/>'
        '<circle cx="16" cy="16" r="4.2" fill="#ffffff"/>'
        '<circle cx="14.7" cy="14.7" r="1.2" fill="#818cf8" fill-opacity="0.6"/>',
    ),
    "autotrade": (
        "#38bdf8", "#0284c7", "#0c4a6e", "#bae6fd", "rgba(2,132,199,0.45)",
        '<rect x="9.5" y="9.5" width="13" height="13" rx="3" fill="#ffffff" fill-opacity="0.95"/>'
        '<rect x="12.5" y="12.5" width="7" height="7" rx="1.4" fill="#0284c7"/>'
        '<path d="M13 6 V9 M19 6 V9 M13 23 V26 M19 23 V26 M6 13 H9 M6 19 H9 M23 13 H26 M23 19 H26" stroke="#e0f2fe" stroke-width="1.8" stroke-linecap="round"/>',
    ),
    "watchlist": (
        "#22d3ee", "#0891b2", "#164e63", "#a5f3fc", "rgba(6,182,212,0.45)",
        '<circle cx="16" cy="16" r="8.6" fill="none" stroke="#cffafe" stroke-width="1.5" stroke-opacity="0.85"/>'
        '<circle cx="16" cy="16" r="4.8" fill="none" stroke="#ffffff" stroke-width="1.5" stroke-opacity="0.9"/>'
        '<path d="M16 16 L22.5 10.5" stroke="#ffffff" stroke-width="2.1" stroke-linecap="round"/>'
        '<circle cx="16" cy="16" r="2.1" fill="#ffffff"/>',
    ),
    "mobile": (
        "#60a5fa", "#2563eb", "#1e3a8a", "#bfdbfe", "rgba(37,99,235,0.45)",
        '<rect x="10.2" y="6.2" width="11.6" height="19.6" rx="2.4" fill="#ffffff" fill-opacity="0.96"/>'
        '<rect x="11.8" y="8.6" width="8.4" height="13.2" rx="1" fill="#1e3a8a"/>'
        '<path d="M13.5 15.8 L15.5 13.6 L17.1 15.1 L19.2 12.2" fill="none" stroke="#34d399" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>'
        '<circle cx="16" cy="23.7" r="1" fill="#2563eb"/>',
    ),
    "bull": (
        "#4ade80", "#16a34a", "#14532d", "#bbf7d0", "rgba(34,197,94,0.5)",
        '<polygon points="16,7.2 24.5,19.8 18.8,19.8 18.8,24.8 13.2,24.8 13.2,19.8 7.5,19.8" fill="#ffffff"/>',
    ),
    "bear": (
        "#fb7185", "#e11d48", "#881337", "#fecdd3", "rgba(244,63,94,0.5)",
        '<polygon points="16,24.8 24.5,12.2 18.8,12.2 18.8,7.2 13.2,7.2 13.2,12.2 7.5,12.2" fill="#ffffff"/>',
    ),
    "neutral": (
        "#fbbf24", "#d97706", "#78350f", "#fde68a", "rgba(245,158,11,0.45)",
        '<polygon points="16,7 25,16 16,25 7,16" fill="#ffffff" fill-opacity="0.95"/>'
        '<polygon points="16,11 21,16 16,21 11,16" fill="#d97706"/>',
    ),
    "lock": (
        "#fbbf24", "#d97706", "#78350f", "#fef08a", "rgba(245,158,11,0.45)",
        '<path d="M11.8 14.5 V11.4 C11.8 9 13.7 7.2 16 7.2 C18.3 7.2 20.2 9 20.2 11.4 V14.5" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>'
        '<rect x="9.2" y="14.2" width="13.6" height="10.4" rx="2.4" fill="#ffffff"/>'
        '<circle cx="16" cy="19.2" r="1.6" fill="#b45309"/>',
    ),
    "unlock": (
        "#34d399", "#059669", "#064e3b", "#a7f3d0", "rgba(16,185,129,0.45)",
        '<path d="M11.8 14.5 V11.4 C11.8 9 13.7 7.2 16 7.2 C18.1 7.2 19.7 8.5 20.1 10.4" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>'
        '<rect x="9.2" y="14.2" width="13.6" height="10.4" rx="2.4" fill="#ffffff"/>'
        '<circle cx="16" cy="19.2" r="1.6" fill="#047857"/>',
    ),
    "shield": (
        "#60a5fa", "#2563eb", "#1e3a8a", "#bfdbfe", "rgba(59,130,246,0.45)",
        '<path d="M16 6.5 L24 9.8 V15.8 C24 20.6 20.6 24.4 16 26 C11.4 24.4 8 20.6 8 15.8 V9.8 Z" fill="#ffffff" fill-opacity="0.95"/>'
        '<path d="M12.5 16.2 L15 18.7 L20 13.2" fill="none" stroke="#2563eb" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "sync": (
        "#38bdf8", "#0284c7", "#075985", "#bae6fd", "rgba(14,165,233,0.45)",
        '<path d="M22.8 14.2 A7.2 7.2 0 0 0 10.2 11.4" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>'
        '<polygon points="23.6,10.2 23.4,15.2 18.6,14.4" fill="#ffffff"/>'
        '<path d="M9.2 17.8 A7.2 7.2 0 0 0 21.8 20.6" fill="none" stroke="#bae6fd" stroke-width="2.2" stroke-linecap="round"/>'
        '<polygon points="8.4,21.8 8.6,16.8 13.4,17.6" fill="#bae6fd"/>',
    ),
    "mail": (
        "#60a5fa", "#3b82f6", "#1d4ed8", "#dbeafe", "rgba(59,130,246,0.45)",
        '<rect x="7.2" y="9.8" width="17.6" height="12.4" rx="2.2" fill="#ffffff"/>'
        '<path d="M8.4 11.2 L16 17 L23.6 11.2" fill="none" stroke="#2563eb" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    ),
    "settings": (
        "#94a3b8", "#475569", "#1e293b", "#e2e8f0", "rgba(148,163,184,0.4)",
        '<circle cx="16" cy="16" r="4.2" fill="none" stroke="#ffffff" stroke-width="2.4"/>'
        '<path d="M16 7.2 V10 M16 22 V24.8 M7.2 16 H10 M22 16 H24.8 M9.8 9.8 L11.8 11.8 M20.2 20.2 L22.2 22.2 M22.2 9.8 L20.2 11.8 M11.8 20.2 L9.8 22.2" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>',
    ),
    "compass": (
        "#38bdf8", "#0d9488", "#134e4a", "#a7f3d0", "rgba(20,184,166,0.45)",
        '<circle cx="16" cy="16" r="8.6" fill="none" stroke="#ffffff" stroke-width="1.9"/>'
        '<polygon points="20.6,11.4 17.8,17.8 11.4,20.6 14.2,14.2" fill="#ffffff"/>'
        '<polygon points="20.6,11.4 17.8,17.8 14.2,14.2" fill="#fde047"/>',
    ),
    "ticket": (
        "#60a5fa", "#2563eb", "#1e3a8a", "#bfdbfe", "rgba(37,99,235,0.45)",
        '<rect x="7.5" y="10" width="17" height="12" rx="2.4" fill="#ffffff"/>'
        '<line x1="11" y1="14.2" x2="21" y2="14.2" stroke="#2563eb" stroke-width="1.9" stroke-linecap="round"/>'
        '<line x1="11" y1="18" x2="17.5" y2="18" stroke="#60a5fa" stroke-width="1.9" stroke-linecap="round"/>',
    ),
    "coin": (
        "#93c5fd", "#3b82f6", "#1e40af", "#dbeafe", "rgba(59,130,246,0.45)",
        '<circle cx="16" cy="16" r="8.4" fill="#ffffff" fill-opacity="0.96"/>'
        '<polygon points="16,9.8 21.4,16 16,22.2 10.6,16" fill="#2563eb"/>'
        '<polygon points="16,9.8 21.4,16 16,16" fill="#60a5fa"/>',
    ),
    "ledger": (
        "#94a3b8", "#334155", "#0f172a", "#cbd5e1", "rgba(100,116,139,0.4)",
        '<rect x="9" y="7" width="14" height="18" rx="2.2" fill="#ffffff"/>'
        '<line x1="12" y1="11.5" x2="20" y2="11.5" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="12" y1="15.8" x2="20" y2="15.8" stroke="#334155" stroke-width="1.8" stroke-linecap="round"/>'
        '<line x1="12" y1="20.1" x2="17" y2="20.1" stroke="#64748b" stroke-width="1.8" stroke-linecap="round"/>',
    ),
    "trophy": (
        "#fde047", "#eab308", "#a16207", "#fef9c3", "rgba(234,179,8,0.5)",
        '<path d="M11 8.5 H21 V14 C21 17 18.8 19.2 16 19.2 C13.2 19.2 11 17 11 14 Z" fill="#ffffff"/>'
        '<path d="M16 19.2 V22.8 M12.2 23.2 H19.8" stroke="#ffffff" stroke-width="2.2" stroke-linecap="round"/>',
    ),
}


def icon_3d(name: str, size: int = 24, margin_right: int = 8) -> str:
    """Returns a glossy 3D isometric glass/metallic Retina PNG <img> tag (100% immune to DOMPurify SVG stripping)."""
    key = name if name in _ICON_SPECS else "terminal"
    c_top, c_mid, c_bot, c_rim, glow, _ = _ICON_SPECS[key]
    mr = f"margin-right:{margin_right}px;" if margin_right else ""
    uri = _load_icon_png_uri(key)
    if uri:
        return (
            f'<img src="{uri}" width="{size}" height="{size}" alt="" '
            f'style="display:inline-block;vertical-align:middle;width:{size}px;height:{size}px;'
            f'flex-shrink:0;{mr}object-fit:contain;filter:drop-shadow(0 3px 6px {glow});" />'
        )
    # Pure CSS 3D fallback tile if asset is ever missing
    return (
        f'<span style="display:inline-block;vertical-align:middle;width:{size}px;height:{size}px;'
        f'border-radius:26%;flex-shrink:0;{mr}background:linear-gradient(135deg,{c_top},{c_mid} 55%,{c_bot});'
        f'border:1px solid {c_rim};box-shadow:0 3px 6px {glow};"></span>'
    )


def orb_3d(tone: str = "neutral", label: str = "", size: int = 11) -> str:
    """Renders a sleek 3D specular metallic sphere orb (replaces plain circle emojis in tables & captions)."""
    styles = {
        "bull": ("#6ee7b7", "#10b981", "#065f46", "rgba(16,185,129,0.55)"),
        "bear": ("#fda4af", "#ef4444", "#881337", "rgba(239,68,68,0.55)"),
        "amber": ("#fde68a", "#f59e0b", "#92400e", "rgba(245,158,11,0.50)"),
        "blue": ("#93c5fd", "#3b82f6", "#1e3a8a", "rgba(59,130,246,0.55)"),
        "cyan": ("#a5f3fc", "#06b6d4", "#155e75", "rgba(6,182,212,0.50)"),
        "neutral": ("#e2e8f0", "#94a3b8", "#475569", "rgba(148,163,184,0.40)"),
    }
    c_hi, c_mid, c_lo, glow = styles.get(tone, styles["neutral"])
    orb = (
        f'<span style="display:inline-block;width:{size}px;height:{size}px;border-radius:50%;'
        f'background:radial-gradient(circle at 32% 28%, #ffffff 0%, {c_hi} 22%, {c_mid} 62%, {c_lo} 100%);'
        f'box-shadow:0 1px 4px {glow}, inset 0 -1px 2px rgba(0,0,0,0.35);'
        f'vertical-align:middle;margin-right:{6 if label else 0}px;flex-shrink:0;"></span>'
    )
    if not label:
        return orb
    return f'<span style="display:inline-flex;align-items:center;vertical-align:middle;">{orb}<span>{label}</span></span>'


def heading_3d_html(
    icon_name: str,
    title: str,
    subtitle: str = "",
    size: int = 24,
    font_size: str = "1.18rem",
    text_color: str = "#f8fafc",
    sub_color: str = "#94a3b8",
    margin_top: str = "4px",
    margin_bottom: str = "6px",
) -> str:
    """Renders a crisp institutional heading with an aligned 3D isometric SVG icon."""
    sub_html = (
        f'<div style="font-size:0.78rem;font-weight:500;color:{sub_color};margin-top:2px;">{subtitle}</div>'
        if subtitle
        else ""
    )
    return (
        f'<div style="display:flex;align-items:center;gap:8px;margin-top:{margin_top};margin-bottom:{margin_bottom};">'
        f'{icon_3d(icon_name, size=size, margin_right=0)}'
        f'<div style="line-height:1.22;">'
        f'<div style="font-size:{font_size};font-weight:800;letter-spacing:-0.01em;color:{text_color};">{title}</div>'
        f'{sub_html}'
        f'</div></div>'
    )


def banner_3d_html(
    icon_name: str,
    title: str,
    body: str = "",
    tone: str = "info",  # "success" | "warning" | "info" | "danger"
    is_light: bool = False,
    compact: bool = False,
) -> str:
    """Renders a frosted-glass alert/status banner with a 3D isometric icon."""
    palettes = {
        "success": (
            "rgba(220,252,231,0.88)" if is_light else "rgba(6,78,59,0.52)",
            "rgba(22,163,74,0.45)" if is_light else "rgba(52,211,153,0.42)",
            "#14532d" if is_light else "#ecfdf5",
            "#166534" if is_light else "#a7f3d0",
        ),
        "warning": (
            "rgba(254,243,199,0.88)" if is_light else "rgba(120,53,15,0.48)",
            "rgba(217,119,6,0.45)" if is_light else "rgba(251,191,36,0.42)",
            "#78350f" if is_light else "#fffbeb",
            "#92400e" if is_light else "#fde68a",
        ),
        "danger": (
            "rgba(254,226,226,0.88)" if is_light else "rgba(136,19,55,0.52)",
            "rgba(225,29,72,0.45)" if is_light else "rgba(251,113,133,0.42)",
            "#881337" if is_light else "#fff1f2",
            "#9f1239" if is_light else "#fecdd3",
        ),
        "info": (
            "rgba(224,242,254,0.88)" if is_light else "rgba(15,23,42,0.72)",
            "rgba(37,99,235,0.38)" if is_light else "rgba(56,189,248,0.38)",
            "#0f172a" if is_light else "#f1f5f9",
            "#334155" if is_light else "#cbd5e1",
        ),
    }
    bg, bdr, t_col, b_col = palettes.get(tone, palettes["info"])
    pad = "7px 11px" if compact else "10px 13px"
    ic_sz = 20 if compact else 24
    body_html = f'<div style="font-size:0.78rem;color:{b_col};margin-top:2px;line-height:1.35;">{body}</div>' if body else ""
    return (
        f'<div style="display:flex;align-items:flex-start;gap:9px;background:{bg};border:1px solid {bdr};'
        f'border-radius:10px;padding:{pad};margin-bottom:8px;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);'
        f'box-shadow:0 4px 14px rgba(0,0,0,{"0.06" if is_light else "0.28"});">'
        f'{icon_3d(icon_name, size=ic_sz, margin_right=0)}'
        f'<div style="flex:1;min-width:0;">'
        f'<div style="font-size:0.84rem;font-weight:700;color:{t_col};line-height:1.3;">{title}</div>'
        f'{body_html}'
        f'</div></div>'
    )
