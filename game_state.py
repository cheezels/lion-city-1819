"""
game_state.py — GameState dataclass and all state management.

The GameState dataclass is the single typed view of all mutable game state.
from_session() reads st.session_state; to_session() writes it back.
take_turn() is the only orchestration entry point: it builds state, calls
ai_engine, applies the result, and persists back to session_state.

This is the only module (besides init_state bootstrapping) that reads/writes
st.session_state directly.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field

import streamlit as st

from game_config import (
    ANNUAL_SUMMARY_TURNS,
    CHARACTERS,
    LOSE_CONDITIONS,
    MAX_DELTA,
    METRICS,
    STARTING_STATS,
    WIN_MESSAGE,
)
from game_utils import clamp, period_label


@dataclass
class GameState:
    stats: dict
    deltas: dict
    turn: int
    log: list
    narrative: str
    last_narrative: str
    choices: list
    messages: list
    pending_events: list
    character_dispositions: dict
    game_over: bool
    game_over_msg: str
    game_won: bool
    error: str | None
    annual_summary: str | None
    awaiting_annual_summary: bool
    scene_svg: str | None
    scene_svg_turn: int | None
    player_buildings: list

    @classmethod
    def from_session(cls) -> GameState:
        s = st.session_state
        return cls(
            stats=dict(s.get("stats", {})),
            deltas=dict(s.get("deltas", {})),
            turn=s.get("turn", 0),
            log=list(s.get("log", [])),
            narrative=s.get("narrative", ""),
            last_narrative=s.get("last_narrative", ""),
            choices=list(s.get("choices", [])),
            messages=list(s.get("messages", [])),
            pending_events=list(s.get("pending_events", [])),
            character_dispositions=dict(s.get("character_dispositions", {})),
            game_over=s.get("game_over", False),
            game_over_msg=s.get("game_over_msg", ""),
            game_won=s.get("game_won", False),
            error=s.get("error"),
            annual_summary=s.get("annual_summary"),
            awaiting_annual_summary=s.get("awaiting_annual_summary", False),
            scene_svg=s.get("scene_svg"),
            scene_svg_turn=s.get("scene_svg_turn"),
            player_buildings=list(s.get("player_buildings", [])),
        )

    def to_session(self) -> None:
        s = st.session_state
        s.stats = self.stats
        s.deltas = self.deltas
        s.turn = self.turn
        s.log = self.log
        s.narrative = self.narrative
        s.last_narrative = self.last_narrative
        s.choices = self.choices
        s.messages = self.messages
        s.pending_events = self.pending_events
        s.character_dispositions = self.character_dispositions
        s.game_over = self.game_over
        s.game_over_msg = self.game_over_msg
        s.game_won = self.game_won
        s.error = self.error
        s.annual_summary = self.annual_summary
        s.awaiting_annual_summary = self.awaiting_annual_summary
        s.scene_svg = self.scene_svg
        s.scene_svg_turn = self.scene_svg_turn
        s.player_buildings = self.player_buildings


# --------------------------------------------------------------------------- #
# Game rules
# --------------------------------------------------------------------------- #

def check_game_over(stats: dict) -> str | None:
    if (stats["settlement_progress"] >= 90
            and stats["treasury"] > 20
            and stats["dutch_hostility"] < 80
            and stats["local_goodwill"] > 20):
        return WIN_MESSAGE
    for metric, op, threshold, msg in LOSE_CONDITIONS:
        val = stats[metric]
        if (op == "<=" and val <= threshold) or (op == ">=" and val >= threshold):
            return msg
    return None


def apply_result(result: dict, state: GameState, player_action: str = "") -> GameState:
    """Apply a validated engine result dict to state, returning the updated state."""
    deltas_raw = result.get("stat_changes", {})
    before = dict(state.stats)
    for key in METRICS:
        delta = max(-MAX_DELTA, min(MAX_DELTA, int(deltas_raw.get(key, 0))))
        state.stats[key] = clamp(state.stats[key] + delta)
    state.deltas = {key: state.stats[key] - before[key] for key in METRICS}

    current_turn = state.turn
    state.pending_events = [
        e for e in state.pending_events if e["due_turn"] > current_turn
    ]
    for ev in result.get("new_pending_events", []):
        try:
            state.pending_events.append({
                "description": str(ev["description"]).strip(),
                "due_turn": current_turn + max(2, int(ev["turns_until_due"])),
            })
        except (TypeError, KeyError, ValueError):
            pass
    state.pending_events = state.pending_events[-10:]

    char_updates = result.get("character_updates", {})
    for name, delta in char_updates.items():
        if name in state.character_dispositions:
            state.character_dispositions[name] = max(
                -100, min(100, state.character_dispositions[name] + int(delta))
            )

    state.turn += 1
    state.narrative = result.get("narrative", "")
    state.last_narrative = state.narrative[:1200]
    state.choices = result.get("choices", [])[:3]
    state.log.append({
        "date": period_label(state.turn - 1),
        "action": player_action,
        "summary": result.get("log_summary", ""),
        "stats": dict(state.stats),
    })
    state.error = None

    msg = check_game_over(state.stats)
    if msg:
        state.game_over = True
        state.game_over_msg = msg
        state.game_won = (msg == WIN_MESSAGE)

    return state


def _dev_win(state: GameState) -> GameState:
    """Force stats to the win condition without an API call."""
    before = dict(state.stats)
    state.stats.update({
        "settlement_progress": 90,
        "treasury": 50,
        "dutch_hostility": 50,
        "local_goodwill": 50,
    })
    state.deltas = {key: state.stats[key] - before[key] for key in METRICS}
    state.turn += 1
    state.narrative = "[DEV] Stats forced to win condition."
    state.last_narrative = state.narrative
    state.choices = ["Continue", "Continue", "Continue"]
    state.log.append({
        "date": period_label(state.turn - 1),
        "action": "raffles win test",
        "summary": "[DEV] Stats set to win condition.",
        "stats": dict(state.stats),
    })
    state.error = None
    msg = check_game_over(state.stats)
    if msg:
        state.game_over = True
        state.game_over_msg = msg
        state.game_won = (msg == WIN_MESSAGE)
    return state


def take_turn(player_action: str) -> None:
    import ai_engine as _ai  # lazy import avoids circular dependency

    if player_action.strip().lower() == "raffles win test":
        state = GameState.from_session()
        state = _dev_win(state)
        state.to_session()
        return

    state = GameState.from_session()
    result, state = _ai.call_engine(player_action, state)

    if result:
        state = apply_result(result, state, player_action)
        if not state.game_over and state.turn % ANNUAL_SUMMARY_TURNS == 0:
            summary, state = _ai.generate_annual_summary(state)
            if summary:
                state = _ai.compress_messages(state, summary)
                state.annual_summary = summary
                state.awaiting_annual_summary = True

    state.to_session()


# --------------------------------------------------------------------------- #
# State initialization
# --------------------------------------------------------------------------- #

def init_state() -> None:
    if "initialized" in st.session_state:
        return
    st.session_state.initialized = True
    st.session_state.stats = dict(STARTING_STATS)
    st.session_state.deltas = {key: 0 for key in METRICS}
    st.session_state.turn = 0
    st.session_state.log = []
    st.session_state.error = None
    st.session_state.game_over = False
    st.session_state.game_over_msg = ""
    st.session_state.game_won = False
    st.session_state.last_narrative = ""
    st.session_state.choices = []
    st.session_state.messages = []
    st.session_state.annual_summary = None
    st.session_state.awaiting_annual_summary = False
    st.session_state.pending_events = []
    st.session_state.character_dispositions = {c["name"]: 0 for c in CHARACTERS}
    st.session_state.narrative = (
        "**29 January 1819.** The brig *Indiana* rides at anchor off the mouth "
        "of the Singapore River. Ashore lie mangrove, jungle, and a small "
        "Malay kampong under the Temenggong. The Dutch claim suzerainty over "
        "these waters, but here, at the foot of the Straits, you sense the "
        "harbour that could make the Company's fortune.\n\n"
        "Major Farquhar awaits your orders. Sultan Hussein Shah has yet to be "
        "formally installed. Time, funds, and Batavia's patience are all short.\n\n"
        "How will you begin, Sir Stamford?"
    )
    st.session_state.choices = [
        "Negotiate a treaty with the Temenggong and Sultan Hussein to legitimise the settlement.",
        "Order Farquhar to immediately raise fortifications and survey the river for defence.",
        "Open the harbour as a free port at once to attract Bugis and Chinese traders.",
    ]
    st.session_state.scene_svg = None
    st.session_state.scene_svg_turn = None
    st.session_state.player_buildings = []


# --------------------------------------------------------------------------- #
# Save / Load
# --------------------------------------------------------------------------- #

_SAVE_KEYS = [
    "stats", "deltas", "turn", "log",
    "narrative", "last_narrative", "choices",
    "game_over", "game_over_msg", "game_won",
    "pending_events", "character_dispositions",
]


def encode_save(state: GameState) -> str:
    payload: dict = {"version": 1}
    for k in _SAVE_KEYS:
        payload[k] = getattr(state, k)
    return "LC1819:" + base64.b64encode(json.dumps(payload).encode()).decode()


def decode_save(text: str) -> dict | None:
    try:
        encoded = text.strip()
        if not encoded.startswith("LC1819:"):
            return None
        raw = base64.b64decode(encoded[7:]).decode()
        return json.loads(raw)
    except Exception:
        return None


def restore_from_save(payload: dict) -> None:
    """Apply a decoded save payload to session state and reset transient fields."""
    for k in _SAVE_KEYS:
        st.session_state[k] = payload[k]
    st.session_state.error = None
    st.session_state.messages = []
    st.session_state.scene_svg = None
    st.session_state.scene_svg_turn = None
    st.session_state.annual_summary = None
    st.session_state.awaiting_annual_summary = False
