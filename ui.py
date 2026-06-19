"""
ui.py — All Streamlit rendering for Lion City 1819.

Reads st.session_state for display only. All mutations flow through game_state.
main() is the top-level render orchestrator called on every Streamlit rerun.
"""

from __future__ import annotations

import random

import streamlit as st

import game_state
from game_config import (
    CHARACTERS,
    CUSTOM_ACTION_PLACEHOLDERS,
    METRIC_HELP,
    METRIC_HIGHER_IS_BETTER,
    METRICS,
    MONTHS_PER_TURN,
    WARN_METRICS,
)
from game_state import GameState, _SAVE_KEYS, decode_save, encode_save, restore_from_save
from game_utils import period_label

try:
    from settlement_visual import render_settlement_widget
except ImportError:
    render_settlement_widget = None  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
# Metric display helpers
# --------------------------------------------------------------------------- #

def _goodness(key: str, val: int) -> float:
    frac = val / 100
    return frac if METRIC_HIGHER_IS_BETTER[key] else 1.0 - frac


def _bar_color(goodness: float) -> str:
    hue = 120 * max(0.0, min(1.0, goodness))
    return f"hsl({hue:.0f}, 68%, 42%)"


def _bar_html(val: int, color: str) -> str:
    return (
        '<div style="background:rgba(128,128,128,0.22);border-radius:6px;'
        'height:12px;width:100%;overflow:hidden;margin:-4px 0 6px 0;">'
        f'<div style="background:{color};width:{val}%;height:100%;'
        'border-radius:6px;transition:width .35s ease;"></div></div>'
    )


def disposition_label(score: int) -> str:
    if score >= 60:
        return "Loyal"
    if score >= 20:
        return "Friendly"
    if score >= -20:
        return "Neutral"
    if score >= -60:
        return "Wary"
    return "Hostile"


def build_metric_help(key: str) -> str:
    base = METRIC_HELP.get(key, "")
    chars = [c for c in CHARACTERS if c["stat"] == key]
    if not chars:
        return base
    dispositions = st.session_state.get("character_dispositions", {})
    lines = [
        f"{c['name']}: {disposition_label(dispositions.get(c['name'], 0))} "
        f"({dispositions.get(c['name'], 0):+d})"
        for c in chars
    ]
    return base + "\n\nCharacter Relations:\n" + "\n" + "  \n".join(lines)


# --------------------------------------------------------------------------- #
# Render functions
# --------------------------------------------------------------------------- #

def render_metrics() -> None:
    s = st.session_state.stats
    deltas = st.session_state.get("deltas", {})
    cols = st.columns(4)
    for col, (key, label) in zip(cols, METRICS.items()):
        with col:
            val = s[key]
            delta = int(deltas.get(key, 0))
            st.metric(
                label, val,
                delta=delta,
                delta_color=("off" if delta == 0
                             else "normal" if METRIC_HIGHER_IS_BETTER[key]
                             else "inverse"),
                help=build_metric_help(key),
            )
            st.markdown(
                _bar_html(val, _bar_color(_goodness(key, val))),
                unsafe_allow_html=True,
            )
            if key in WARN_METRICS and _goodness(key, val) <= 0.2:
                st.caption("⚠️ Critically low" if METRIC_HIGHER_IS_BETTER[key]
                           else "⚠️ Dangerously high")


def render_game_over() -> None:
    period_str = period_label(st.session_state.turn)
    turns = st.session_state.turn
    months = turns * MONTHS_PER_TURN
    settlement = st.session_state.stats["settlement_progress"]

    if st.session_state.get("game_won"):
        st.success(
            f"**Victory: {period_str}**\n\n"
            f"{st.session_state.game_over_msg}"
        )
        st.markdown(
            f"You built Singapore over **{turns} turn(s)** "
            f"(**{months} months**), achieving a Settlement Progress of "
            f"**{settlement}**."
        )
    else:
        st.error(
            f"**Game Over — {period_str}**\n\n"
            f"{st.session_state.game_over_msg}"
        )
        st.markdown(
            f"You survived **{turns} turn(s)** "
            f"(**{months} months**), reaching a Settlement Progress of "
            f"**{settlement}**."
        )
    if st.button("Start a New Game", type="primary"):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()


def render_play_area() -> None:
    st.caption(f"🗓️ {period_label(st.session_state.turn)}  ·  Singapore Settlement")

    if st.session_state.get("awaiting_annual_summary"):
        with st.container(height=300):
            st.subheader("Year in Review")
            st.info(st.session_state.annual_summary)
        if st.button("Continue to next period →", type="primary"):
            st.session_state.annual_summary = None
            st.session_state.awaiting_annual_summary = False
            st.rerun()
        return

    with st.container(height=500):
        st.markdown(st.session_state.narrative)

    if st.session_state.error:
        st.error(st.session_state.error)

    placeholder = random.Random(st.session_state.turn).choice(CUSTOM_ACTION_PLACEHOLDERS)
    custom = st.chat_input(placeholder)
    if custom and custom.strip():
        with st.spinner(f"Advancing to {period_label(st.session_state.turn + 1)}..."):
            game_state.take_turn(custom.strip())
        st.rerun()


def render_chronicle() -> None:
    with st.expander("📜 Chronicle", expanded=False):
        if not st.session_state.log:
            st.caption("No events recorded yet.")
        for entry in reversed(st.session_state.log[-12:]):
            st.markdown(f"**{entry['date']}** — {entry['summary']}")


def render_pending_events() -> None:
    events = st.session_state.get("pending_events", [])
    if not events:
        return
    current_turn = st.session_state.turn
    with st.expander("In Motion", expanded=False):
        st.caption("Dispatches and events now underway.")
        for ev in events:
            turns_left = max(1, ev["due_turn"] - current_turn)
            label = "turn" if turns_left == 1 else "turns"
            st.markdown(f"- {ev['description']} *(expires in {turns_left} {label})*")


def render_save_load() -> None:
    with st.expander("💾 Save / Load Game"):
        save_tab, load_tab = st.tabs(["Save", "Load"])

        with save_tab:
            st.caption("Copy this code to save your current game state.")
            state = GameState.from_session()
            st.code(encode_save(state), language=None)

        with load_tab:
            st.caption("Paste a save code below and click Resume.")
            paste = st.text_area("Save code", height=80, key="_load_paste",
                                 label_visibility="collapsed")
            if st.button("Resume from save", key="_load_btn"):
                payload = decode_save(paste)
                if payload is None:
                    st.error("Invalid save code — make sure you copied the full LC1819:… string.")
                else:
                    payload.setdefault("pending_events", [])
                    payload.setdefault("character_dispositions",
                                       {c["name"]: 0 for c in CHARACTERS})
                    missing = [k for k in _SAVE_KEYS if k not in payload]
                    if missing:
                        st.error(f"Save code is missing fields: {', '.join(missing)}")
                    else:
                        restore_from_save(payload)
                        st.rerun()


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def main() -> None:
    st.set_page_config(page_title="Lion City 1819", page_icon="🦁", layout="wide")
    game_state.init_state()

    st.title("Lion City 1819")
    st.caption("A historical survival simulation · Sir Stamford Raffles & the "
               "founding of Singapore")

    col_map, col_chat = st.columns([3, 1])

    with col_map:
        if render_settlement_widget is not None:
            render_settlement_widget()

    with col_chat:
        if st.session_state.game_over:
            render_game_over()
        else:
            render_play_area()

    render_metrics()
    st.divider()

    if not st.session_state.game_over:
        render_chronicle()
        render_pending_events()
    render_save_load()
