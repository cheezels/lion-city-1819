"""
game_utils.py — Pure helpers shared across all modules.

No game state, no Streamlit rendering. Only imports: game_config + stdlib + st.secrets.
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from game_config import API_KEY_FILE, START_YEAR, START_MONTH, MONTHS_PER_TURN, MONTH_NAMES


def resolve_api_key() -> str | None:
    """Resolve the Anthropic API key.

    Resolution order (first hit wins):
      1. api_key.txt file next to this module (git-ignored)
      2. .streamlit/secrets.toml  (ANTHROPIC_API_KEY)
      3. ANTHROPIC_API_KEY environment variable
    """
    key_path = Path(__file__).resolve().parent / API_KEY_FILE
    try:
        file_key = key_path.read_text(encoding="utf-8").strip()
        if file_key:
            return file_key
    except OSError:
        pass
    try:
        if "ANTHROPIC_API_KEY" in st.secrets:
            return st.secrets["ANTHROPIC_API_KEY"]
    except Exception:
        pass
    return os.environ.get("ANTHROPIC_API_KEY")


def clamp(value: int) -> int:
    return max(0, min(100, int(value)))


def period_label(turn: int) -> str:
    """Convert a turn number to a human-readable date span.

    turn 0 -> "January–February 1819", etc.
    Handles year boundaries (e.g. "November 1819 – February 1820").
    """
    start_idx = (START_MONTH - 1) + turn * MONTHS_PER_TURN
    end_idx = start_idx + MONTHS_PER_TURN - 1
    start_year = START_YEAR + start_idx // 12
    end_year = START_YEAR + end_idx // 12
    start_month = MONTH_NAMES[start_idx % 12]
    end_month = MONTH_NAMES[end_idx % 12]
    if start_year == end_year:
        return f"{start_month}–{end_month} {start_year}"
    return f"{start_month} {start_year} – {end_month} {end_year}"
