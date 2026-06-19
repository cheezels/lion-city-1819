"""
ai_engine.py — Claude API calls for Lion City 1819.

Responsible only for talking to Claude and parsing/validating its output.
Knows nothing about game rules — all game-rule application lives in game_state.

All functions receive a GameState and return (result, GameState). The returned
GameState has only conversational fields updated (messages, error). Game-rule
mutations (stats, turn, log, etc.) are applied by game_state.apply_result().

Never touches st.session_state directly.
"""

from __future__ import annotations

import json

try:
    import anthropic
except ImportError:
    anthropic = None  # type: ignore[assignment]

from game_config import (
    ANNUAL_SUMMARY_TURNS,
    CHARACTERS,
    CHRONICLE_CONTEXT_TURNS,
    MAX_TOKENS,
    METRICS,
    MODEL,
    MONTHS_PER_TURN,
    RESPONSE_SCHEMA,
    SYSTEM_PROMPT,
)
from game_state import GameState
from game_utils import period_label, resolve_api_key


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #

def _character_dispositions_block(state: GameState) -> str:
    dispositions = state.character_dispositions
    if not dispositions:
        return ""
    lines = "\n".join(
        f"  {c['name']}: {dispositions.get(c['name'], 0):+d}"
        for c in CHARACTERS
    )
    return f"CHARACTER DISPOSITIONS (-100 hostile to +100 allied):\n{lines}\n\n"


def _due_events_block(state: GameState) -> str:
    due = [e for e in state.pending_events if e.get("due_turn", 0) <= state.turn]
    if not due:
        return ""
    lines = "\n".join(f"- {e['description']}" for e in due)
    return (
        f"EVENTS NOW ARRIVING (deferred consequences that mature this period):\n"
        f"{lines}\n"
        f"Weave these naturally into this turn's narrative — they have now occurred.\n\n"
    )


def build_prompt(player_action: str, state: GameState) -> str:
    """Construct the full-context turn prompt (used on first turn / after save-load)."""
    s = state.stats
    state_block = (
        f"CURRENT PERIOD ({MONTHS_PER_TURN} months): {period_label(state.turn)}\n"
        f"CURRENT STATS (0-100): Treasury={s['treasury']}, "
        f"Dutch Hostility={s['dutch_hostility']}, "
        f"Local Goodwill={s['local_goodwill']}, "
        f"Settlement Progress={s['settlement_progress']}\n\n"
        f"PLAYER ACTION FOR THIS PERIOD: {player_action}"
    )
    recent = state.log[-CHRONICLE_CONTEXT_TURNS:]
    chronicle_block = ""
    if recent:
        lines = "\n".join(f"- {e['date']}: {e['summary']}" for e in recent)
        chronicle_block = f"RECENT CHRONICLE (last {len(recent)} periods):\n{lines}\n\n"

    if state.last_narrative:
        state_block = f"PREVIOUS SITUATION:\n{state.last_narrative}\n\n{state_block}"

    events_block = _due_events_block(state)
    char_block = _character_dispositions_block(state)
    return f"{chronicle_block}{events_block}{char_block}{state_block}"


def _parse_json(text: str) -> dict | None:
    if not text:
        return None
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            return json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception:
            return None


def _validate(result: dict | None) -> dict | None:
    """Validate and normalize a parsed turn response.

    Enforces the contract the UI relies on: non-empty narrative, integer stat
    deltas for every metric, exactly 3 non-empty choices. Returns a cleaned
    dict or None if the payload is too malformed to use.
    """
    if not isinstance(result, dict):
        return None

    narrative = result.get("narrative")
    if not isinstance(narrative, str) or not narrative.strip():
        return None

    raw_changes = result.get("stat_changes")
    if not isinstance(raw_changes, dict):
        return None
    stat_changes = {}
    for key in METRICS:
        try:
            stat_changes[key] = int(raw_changes.get(key, 0))
        except (TypeError, ValueError):
            stat_changes[key] = 0

    raw_choices = result.get("choices")
    if not isinstance(raw_choices, list):
        return None
    choices = [str(c).strip() for c in raw_choices if str(c).strip()]
    if len(choices) < 3:
        return None

    raw_events = result.get("new_pending_events", [])
    if not isinstance(raw_events, list):
        raw_events = []
    pending_events_out = []
    for ev in raw_events:
        if (isinstance(ev, dict)
                and isinstance(ev.get("description"), str)
                and ev["description"].strip()
                and isinstance(ev.get("turns_until_due"), int)):
            pending_events_out.append({
                "description": ev["description"].strip(),
                "turns_until_due": max(1, ev["turns_until_due"]),
            })

    raw_char_updates = result.get("character_updates", {})
    char_updates = {}
    if isinstance(raw_char_updates, dict):
        valid_names = {c["name"] for c in CHARACTERS}
        for name, delta in raw_char_updates.items():
            if name in valid_names:
                try:
                    char_updates[name] = max(-30, min(30, int(delta)))
                except (TypeError, ValueError):
                    pass

    return {
        "narrative": narrative.strip(),
        "log_summary": str(result.get("log_summary", "")).strip(),
        "stat_changes": stat_changes,
        "choices": choices[:3],
        "new_pending_events": pending_events_out,
        "character_updates": char_updates,
    }


def _response_text(resp) -> str | None:
    try:
        if resp.stop_reason in ("max_tokens", "refusal"):
            return None
        for block in resp.content:
            if block.type == "text":
                return block.text
        return None
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def call_engine(player_action: str, state: GameState) -> tuple[dict | None, GameState]:
    """Call Claude with structured output; return (validated_result, updated_state).

    On success: result contains stat_changes, narrative, choices, etc. (raw from
    Claude, not yet applied to game state). state.messages is extended with the
    new exchange; state.error is cleared.

    On failure: result is None; state.error is set to a user-facing message.
    """
    api_key = resolve_api_key()
    if not api_key:
        state.error = (
            "The game is not configured with an API key. Please contact "
            "the operator."
        )
        return None, state
    if anthropic is None:
        state.error = (
            "The 'anthropic' package is not installed. "
            "Run: pip install anthropic"
        )
        return None, state

    try:
        client = anthropic.Anthropic(api_key=api_key)

        if not state.messages:
            user_content = build_prompt(player_action, state)
        else:
            events_block = _due_events_block(state)
            char_block = _character_dispositions_block(state)
            user_content = (
                f"CURRENT PERIOD ({MONTHS_PER_TURN} months): "
                f"{period_label(state.turn)}\n"
                f"CURRENT STATS (0-100): "
                f"Treasury={state.stats['treasury']}, "
                f"Dutch Hostility={state.stats['dutch_hostility']}, "
                f"Local Goodwill={state.stats['local_goodwill']}, "
                f"Settlement Progress={state.stats['settlement_progress']}\n\n"
                f"{events_block}"
                f"{char_block}"
                f"PLAYER ACTION FOR THIS PERIOD: {player_action}"
            )
        messages = state.messages + [{"role": "user", "content": user_content}]

        resp = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            messages=messages,
            output_config={
                "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}
            },
        )
        text = _response_text(resp)
        if not text:
            state.error = "The engine's reply was empty or cut off. Please try again."
            return None, state

        result = _validate(_parse_json(text))
        if result is None:
            state.error = "Engine returned malformed output. Please try again."
            return None, state

        messages.append({"role": "assistant", "content": text})
        state.messages = messages
        state.error = None
        return result, state

    except anthropic.RateLimitError:
        state.error = "API error (429): rate limit reached — wait a minute and retry."
    except anthropic.APIStatusError as e:
        code = getattr(e, "status_code", "?")
        msg = getattr(e, "message", str(e))
        state.error = f"API error ({code}): {msg}"
    except Exception as e:
        state.error = f"Unexpected error: {e}"
    return None, state


def generate_annual_summary(state: GameState) -> tuple[str, GameState]:
    """Call Claude to produce a Year-in-Review narrative. Returns (text, state)."""
    api_key = resolve_api_key()
    if not api_key or anthropic is None:
        return "", state

    summary_prompt = (
        f"You have just completed another period in the founding of Singapore "
        f"({period_label(state.turn - 1)} to "
        f"{period_label(state.turn - 1)}). "
        "Write a comprehensive Year in Review — a detailed, reflective account of "
        "everything that unfolded across the turns just completed: the key decisions "
        "Raffles made, how events played out, the turning points and close calls, "
        "how the settlement's stats shifted and why, and what trajectory the settlement "
        "is on heading into the next period. Be specific — name the people, ships, "
        "factions, and events that featured. Address Raffles as 'you', in the same "
        "evocative, period-appropriate tone as the game narrative. 4–6 paragraphs."
    )
    try:
        client = anthropic.Anthropic(api_key=api_key)
        resp = client.messages.create(
            model=MODEL,
            max_tokens=1500,
            system=SYSTEM_PROMPT,
            messages=state.messages + [{"role": "user", "content": summary_prompt}],
        )
        return _response_text(resp) or "", state
    except Exception as e:
        state.error = f"Year-in-Review error: {e}"
        return "", state


def compress_messages(state: GameState, summary_text: str) -> GameState:
    """Replace the last ANNUAL_SUMMARY_TURNS turn-pairs with a single summary message."""
    messages = state.messages
    keep = max(0, len(messages) - ANNUAL_SUMMARY_TURNS * 2)
    compressed = {
        "role": "assistant",
        "content": (
            f"[YEAR-IN-REVIEW — through {period_label(state.turn - 1)}]\n\n"
            f"{summary_text}"
        ),
    }
    state.messages = messages[:keep] + [compressed]
    return state
