"""
Lion City 1819 — An AI-driven text-based historical survival simulator.

You play Sir Stamford Raffles, founding the British East India Company (EIC)
settlement at Singapore from January 1819. Survive political, economic, and
military pressure while growing the settlement, four months at a time.

Run with:  streamlit run app.py
Requires:  GEMINI_API_KEY (api_key.txt file, st.secrets, or env var)
           Get a free key at https://aistudio.google.com/apikey
"""

from __future__ import annotations

import json
import random

import streamlit as st

try:
    from google import genai
    from google.genai import types
    from google.genai import errors as genai_errors
except ImportError:  # pragma: no cover
    genai = None


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

# --- Gemini API key -------------------------------------------------------- #
# The key lives in a separate, git-ignored file so it is never committed.
# Create a plain-text file named `api_key.txt` next to app.py containing only
# your key (looks like "AIza..."). Get a free key at
# https://aistudio.google.com/apikey
# Alternatively use .streamlit/secrets.toml or the GEMINI_API_KEY env var.
API_KEY_FILE = "api_key.txt"

# Free-tier Flash model. Alternatives you can swap in: "gemini-2.0-flash",
# "gemini-3-flash", "gemini-3.5-flash" (check availability on your key).
MODEL = "gemini-2.5-flash"
# Headroom so the structured JSON (narrative + 3 choices + stats) is never
# truncated mid-object — truncated JSON is the main cause of parse failures.
MAX_TOKENS = 3000

# Metric keys -> display label. Order here drives the metric column order.
METRICS = {
    "treasury": "East Indies Treasury",
    "dutch_hostility": "Dutch Hostility",
    "local_goodwill": "Local Goodwill",
    "settlement_progress": "Settlement Progress",
}

STARTING_STATS = {
    "treasury": 60,
    "dutch_hostility": 30,
    "local_goodwill": 50,
    "settlement_progress": 10,
}

# Orientation from the player's perspective: True if a higher value is good.
# Dutch Hostility is the odd one out — the player wants it LOW.
METRIC_HIGHER_IS_BETTER = {
    "treasury": True,
    "dutch_hostility": False,
    "local_goodwill": True,
    "settlement_progress": True,
}

# Metrics that carry a lose condition and so warrant a danger caption.
WARN_METRICS = {"treasury", "dutch_hostility", "local_goodwill"}

# Per-metric explanation shown in the st.metric help tooltip (the "?" icon).
METRIC_HELP = {
    "treasury": (
        "East Indies Treasury (0–100): the funds and EIC confidence backing "
        "the venture. Spent on garrisons, works, and trade. If it hits 0 the "
        "Company pulls all funding and the settlement is abandoned. Higher is "
        "better."
    ),
    "dutch_hostility": (
        "Dutch Hostility (0–100): how aggressively the Dutch in Malacca and "
        "Batavia contest your presence. If it reaches 100 they declare the "
        "settlement an illegal incursion and end it by blockade or invasion. "
        "Lower is better — keep them placated."
    ),
    "local_goodwill": (
        "Local Goodwill (0–100): the support of Sultan Hussein, the "
        "Temenggong, and the Malay, Bugis, and Chinese communities. If it hits "
        "0 the chiefs withdraw and a local uprising overruns the settlement. "
        "Higher is better."
    ),
    "settlement_progress": (
        "Settlement Progress (0–100): how far Singapore has grown as a "
        "free-trade entrepot — infrastructure, population, and commerce. Your "
        "long-term goal; it advances with investment and falls under sustained "
        "crisis. Higher is better."
    ),
}

# Rotating placeholders for the free-form action box. One is chosen at random
# per turn (seeded by turn number so it stays stable across Streamlit reruns).
CUSTOM_ACTION_PLACEHOLDERS = [
    "e.g. Send an envoy to the Bugis with gifts of cloth and opium.",
    "e.g. Order a census of every household, junk, and godown in the settlement.",
    "e.g. Write to Calcutta begging the directors for an emergency grant.",
    "e.g. Grant the Temenggong's followers a tract of land along the river.",
    "e.g. Build a stockade and mount cannon to cover the harbour mouth.",
    "e.g. Throw a feast for Sultan Hussein to cement the treaty.",
    "e.g. Hire Chinese labourers to clear the jungle and drain the swamps.",
    "e.g. Quietly negotiate a secret understanding with a Dutch official in Malacca.",
    "e.g. Proclaim a ban on the slave trade within the settlement.",
    "e.g. Lay out separate kampongs for the Malay, Chinese, and Indian quarters.",
    "e.g. Dispatch a fast schooner to spy on the Dutch fleet at Riau.",
    "e.g. Offer reduced port duties to any captain who winters at Singapore.",
    "e.g. Commission a survey of the island for fresh water and timber.",
    "e.g. Recruit sepoys from Bengkulu to reinforce the garrison.",
    "e.g. Establish a court of justice with the Temenggong as co-magistrate.",
    "e.g. Open a school and printing press to win over the merchant families.",
    "e.g. Stockpile rice against the threat of famine and blockade.",
    "e.g. Send agents upriver to make contact with the Orang Laut.",
    "e.g. Auction plots of waterfront land to fund new public works.",
    "e.g. Crack down on the pirates preying on traders in the Straits.",
]

START_YEAR, START_MONTH = 1819, 1
MONTHS_PER_TURN = 4  # Each turn advances time by this many months.
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

# Game-over conditions: (metric, comparison, threshold, message)
LOSE_CONDITIONS = [
    ("treasury", "<=", 0,
     "The EIC directors in Calcutta lose faith and pull all funding. "
     "The Singapore venture is abandoned."),
    ("dutch_hostility", "<=", 0,
     "The Dutch declare the settlement an illegal incursion. A naval "
     "blockade and invasion force ends the British presence."),
    ("local_goodwill", "<=", 0,
     "The Malay chiefs withdraw their support. A local uprising overruns "
     "the fledgling settlement."),
]


# --------------------------------------------------------------------------- #
# System prompt & response schema
# --------------------------------------------------------------------------- #

SYSTEM_PROMPT = """\
You are the simulation engine for a serious historical survival game set in \
early colonial Singapore. The player is Sir Thomas Stamford Raffles, acting for \
the British East India Company (EIC), beginning January 1819.

HISTORICAL GROUNDING — stay faithful to the period and place:
- Key figures: Sultan Hussein Shah of Johor, the Temenggong Abdul Rahman, \
Major-General William Farquhar (first Resident & Commandant), the Dutch in \
Malacca and Batavia, the Bugis and Chinese trader communities.
- Real conditions: the Anglo-Dutch rivalry over the East Indies, the value of \
a free-trade entrepot, the northeast/southwest monsoons, malaria and tropical \
disease, piracy in the Straits and Riau archipelago, gambier and pepper \
plantations, opium and gambling tax farms as revenue.
- Tone: grounded, evocative, period-appropriate. No anachronisms (no modern \
technology, slang, or 20th-century concepts). Keep narration 3-5 short \
paragraphs.

GAMEPLAY RULES:
- Each decision advances time by exactly FOUR months (one season/quarter). \
Narrate the sweep of events across this whole period, not a single day: let \
the player's action play out over the months, show how it unfolds, and reflect \
seasonality (the northeast/southwest monsoons) and the slow pace of 1800s \
communication (letters to Calcutta/London take months, so envoys, replies, and \
reinforcements that were dispatched earlier may arrive within this window).
- You MUST respond with a single JSON object matching the required schema \
(narrative, log_summary, stat_changes, choices). Never reply in plain prose \
and never wrap the JSON in markdown fences.
- Stat changes are DELTAS applied to the current values, which are bounded \
0-100. Treasury hitting 0, Dutch Hostility hitting 100, or Local Goodwill \
hitting 0 ends the game. Because a turn spans four months, consequences should \
be LARGER and more impactful than a single month — typically in the -40..+40 \
range, with several stats often moving at once as multiple developments \
compound over the season. Make them meaningful but fair, grounded in the \
player's action. Settlement Progress can advance substantially when the player \
invests over the period, and can fall sharply under sustained crisis.
- Offer 3 distinct, plausible choices each turn that a Resident of 1819 might \
realistically weigh over the coming months. The player may also type a \
free-form action; honor it within historical plausibility. Ensure that these \
choices are suitably lengthy and comprehensive for a 4 month plan. \
- Across a four-month span, weave together several developments: introduce \
historical events, dilemmas, envoys, arriving or departing ships, plantation \
and trade fortunes, disease, and seasonal hazards, and let them build toward a \
consequential turning point that keeps the open-ended survival tense.

Instructions for each stat:
- Treasury: The East Indies Treasury (0–100): the funds and EIC confidence backing the venture. \
Decreased when spent on garrisons and development projects. Increased when revenue is collected directly or indirectly. \
- Dutch Hostility: Dutch Hostility (0–100): how aggressively the Dutch in Malacca and \
Increased when we show increased presence or threaten the Dutch's rule of the area. Decreased slightly when we show cooperation or peace. \
It can also be decreased if we reduce their influence directly by military action, reducing their trade power, or other means. \
- Local Goodwill: Local Goodwill (0–100): the support of Sultan Hussein, or the local population. Policies and actions that directly help them increases this. \
Policies and actions that harm them, or only benefit European traders or our own wealth decreases this (they do not like being exploited). \
- Settlement Progress: Settlement Progress (0–100): how far Singapore has grown as a colony. \
Increases when Singapore is more developed, more populous, and more prosperous. \
Decreases when Singapore is more impoverished, more disease-ridden, or more under threat. \
If stagnant for too long, this should decrease slightly. \

Write this four-month period's events as a direct consequence of the player's \
last action."""

# Gemini structured-output schema (OpenAPI subset) guarantees JSON every turn.
# propertyOrdering keeps the model's output stable and well-formed.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "narrative": {
            "type": "string",
            "description": "3-5 short paragraphs narrating the key events across "
                           "this four-month period and the situation the player "
                           "now faces.",
        },
        "log_summary": {
            "type": "string",
            "description": "One concise sentence summarizing what happened over "
                           "the period.",
        },
        "stat_changes": {
            "type": "object",
            "description": "Integer deltas applied to the current stats.",
            "properties": {
                "treasury": {"type": "integer"},
                "dutch_hostility": {"type": "integer"},
                "local_goodwill": {"type": "integer"},
                "settlement_progress": {"type": "integer"},
            },
            "required": ["treasury", "dutch_hostility",
                         "local_goodwill", "settlement_progress"],
            "propertyOrdering": ["treasury", "dutch_hostility",
                                 "local_goodwill", "settlement_progress"],
        },
        "choices": {
            "type": "array",
            "description": "Exactly 3 distinct action choices for the player.",
            "items": {"type": "string"},
            "minItems": 3,
            "maxItems": 3,
        },
    },
    "required": ["narrative", "log_summary", "stat_changes", "choices"],
    "propertyOrdering": ["narrative", "log_summary", "stat_changes", "choices"],
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def get_api_key() -> str | None:
    """Resolve the Gemini API key.

    Resolution order (first hit wins):
      1. api_key.txt file next to app.py (path in API_KEY_FILE; git-ignored)
      2. .streamlit/secrets.toml  (GEMINI_API_KEY or GOOGLE_API_KEY)
      3. GEMINI_API_KEY / GOOGLE_API_KEY environment variables

    The key is resolved entirely server-side; the player is never asked for it.
    """
    from pathlib import Path

    key_path = Path(__file__).resolve().parent / API_KEY_FILE
    try:
        file_key = key_path.read_text(encoding="utf-8").strip()
        if file_key:
            return file_key
    except OSError:
        pass
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        try:
            if name in st.secrets:
                return st.secrets[name]
        except Exception:
            pass
    import os
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def clamp(value: int) -> int:
    return max(0, min(100, int(value)))


def period_label(turn: int) -> str:
    """turn 0 -> the first MONTHS_PER_TURN-month period (Jan–Apr 1819),
    advancing MONTHS_PER_TURN months per turn.

    Returns a span such as "January–April 1819", or "November 1819 –
    February 1820" when the period crosses a year boundary.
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


def check_game_over() -> str | None:
    s = st.session_state.stats
    for metric, op, threshold, msg in LOSE_CONDITIONS:
        val = s[metric]
        if (op == "<=" and val <= threshold) or (op == ">=" and val >= threshold):
            return msg
    return None


def build_prompt(player_action: str) -> str:
    """Construct the turn prompt from running history + current state + action."""
    s = st.session_state.stats
    state_block = (
        f"CURRENT PERIOD ({MONTHS_PER_TURN} months): {period_label(st.session_state.turn)}\n"
        f"CURRENT STATS (0-100): Treasury={s['treasury']}, "
        f"Dutch Hostility={s['dutch_hostility']}, "
        f"Local Goodwill={s['local_goodwill']}, "
        f"Settlement Progress={s['settlement_progress']}\n\n"
        f"PLAYER ACTION FOR THIS PERIOD: {player_action}"
    )
    # Keep the prior narrative as light context (trimmed) for continuity.
    history = st.session_state.get("last_narrative", "")
    if history:
        state_block = f"PREVIOUS SITUATION:\n{history}\n\n{state_block}"
    return state_block


def _parse_json(text: str) -> dict | None:
    """Parse model output, tolerating stray markdown fences."""
    if not text:
        return None
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # last resort: grab the outermost braces
        try:
            return json.loads(text[text.find("{"): text.rfind("}") + 1])
        except Exception:
            return None


def _validate(result: dict | None) -> dict | None:
    """Validate and normalize a parsed turn so it can be displayed safely.

    Enforces the contract the UI relies on: a non-empty narrative, integer
    stat deltas for every metric, and exactly 3 non-empty choices. Returns a
    cleaned dict, or None if the payload is too malformed to use.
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

    return {
        "narrative": narrative.strip(),
        "log_summary": str(result.get("log_summary", "")).strip(),
        "stat_changes": stat_changes,
        "choices": choices[:3],
    }


def _response_text(resp) -> str | None:
    """Extract text from a Gemini response, guarding against blocked or
    truncated candidates that would otherwise yield None or raise."""
    try:
        candidates = getattr(resp, "candidates", None) or []
        if candidates:
            reason = getattr(candidates[0], "finish_reason", None)
            # MAX_TOKENS means the JSON was cut off and won't parse.
            if reason is not None and str(reason).endswith("MAX_TOKENS"):
                return None
        return resp.text
    except Exception:
        return None


def call_engine(player_action: str) -> dict | None:
    """Call Gemini with structured JSON output; return parsed dict or None."""
    api_key = get_api_key()
    if not api_key:
        st.session_state.error = (
            "The game is not configured with an API key. Please contact "
            "the operator."
        )
        return None
    if genai is None:
        st.session_state.error = (
            "The 'google-genai' package is not installed. "
            "Run: pip install google-genai"
        )
        return None

    try:
        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=MODEL,
            contents=build_prompt(player_action),
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.9,
                max_output_tokens=MAX_TOKENS,
                response_mime_type="application/json",
                response_schema=RESPONSE_SCHEMA,
            ),
        )
        text = _response_text(resp)
        if not text:
            st.session_state.error = (
                "The engine's reply was empty or cut off. Please try again."
            )
            return None
        result = _validate(_parse_json(text))
        if result is None:
            st.session_state.error = (
                "Engine returned malformed output. Please try again."
            )
            return None
        return result
    except genai_errors.APIError as e:  # auth, quota, rate limit, etc.
        code = getattr(e, "code", "?")
        msg = getattr(e, "message", str(e))
        if str(code) == "429":
            msg += " (Free-tier rate limit — wait a minute and retry.)"
        st.session_state.error = f"API error ({code}): {msg}"
    except Exception as e:  # pragma: no cover - defensive catch-all
        st.session_state.error = f"Unexpected error: {e}"
    return None


def apply_result(result: dict, player_action: str) -> None:
    """Apply deltas, advance time, and record history."""
    deltas = result.get("stat_changes", {})
    before = dict(st.session_state.stats)
    for key in METRICS:
        st.session_state.stats[key] = clamp(
            st.session_state.stats[key] + int(deltas.get(key, 0))
        )
    # Record the actual visible movement after clamping — this is what the
    # bars show, so the displayed change always matches the displayed value.
    st.session_state.deltas = {
        key: st.session_state.stats[key] - before[key] for key in METRICS
    }
    st.session_state.turn += 1
    st.session_state.narrative = result.get("narrative", "")
    st.session_state.last_narrative = st.session_state.narrative[:1200]
    st.session_state.choices = result.get("choices", [])[:3]
    st.session_state.log.append({
        "date": period_label(st.session_state.turn - 1),
        "action": player_action,
        "summary": result.get("log_summary", ""),
        "stats": dict(st.session_state.stats),
    })
    st.session_state.error = None

    over = check_game_over()
    if over:
        st.session_state.game_over = True
        st.session_state.game_over_msg = over


def take_turn(player_action: str) -> None:
    with st.spinner(f"Advancing to {period_label(st.session_state.turn + 1)}..."):
        result = call_engine(player_action)
    if result:
        apply_result(result, player_action)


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
    st.session_state.last_narrative = ""
    st.session_state.choices = []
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


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #

def render_chronicle() -> None:
    """Event log, shown inline in the main area (the sidebar has been removed)."""
    with st.expander("📜 Chronicle", expanded=False):
        if not st.session_state.log:
            st.caption("No events recorded yet.")
        for entry in reversed(st.session_state.log[-12:]):
            st.markdown(f"**{entry['date']}** — {entry['summary']}")


def _goodness(key: str, val: int) -> float:
    """Map a stat value to 0.0 (bad for the player) .. 1.0 (good)."""
    frac = val / 100
    return frac if METRIC_HIGHER_IS_BETTER[key] else 1.0 - frac


def _bar_color(goodness: float) -> str:
    """Red (bad) -> amber -> green (good), as a hue sweep."""
    hue = 120 * max(0.0, min(1.0, goodness))  # 0=red, 60=amber, 120=green
    return f"hsl({hue:.0f}, 68%, 42%)"


def _bar_html(val: int, color: str) -> str:
    """A custom progress bar — st.progress() can't be coloured per value."""
    return (
        '<div style="background:rgba(128,128,128,0.22);border-radius:6px;'
        'height:12px;width:100%;overflow:hidden;margin:-4px 0 6px 0;">'
        f'<div style="background:{color};width:{val}%;height:100%;'
        'border-radius:6px;transition:width .35s ease;"></div></div>'
    )


def render_metrics() -> None:
    s = st.session_state.stats
    deltas = st.session_state.get("deltas", {})
    cols = st.columns(4)
    for col, (key, label) in zip(cols, METRICS.items()):
        with col:
            val = s[key]
            delta = int(deltas.get(key, 0))
            # st.metric's delta arrow colours green=good / red=bad. For metrics
            # where a rise is bad (Dutch Hostility), invert so the player still
            # reads green as "good for me". 0 → no arrow.
            st.metric(
                label, val,
                delta=delta or None,
                delta_color=("normal" if METRIC_HIGHER_IS_BETTER[key]
                             else "inverse"),
                help=METRIC_HELP.get(key, "Change since last turn"),
            )
            st.markdown(
                _bar_html(val, _bar_color(_goodness(key, val))),
                unsafe_allow_html=True,
            )
            if key in WARN_METRICS and _goodness(key, val) <= 0.2:
                st.caption("⚠️ Critically low" if METRIC_HIGHER_IS_BETTER[key]
                           else "⚠️ Dangerously high")


def render_game_over() -> None:
    st.error(f"**Game Over — {period_label(st.session_state.turn)}**\n\n"
             f"{st.session_state.game_over_msg}")
    st.markdown(
        f"You survived **{st.session_state.turn} turn(s)** "
        f"(**{st.session_state.turn * MONTHS_PER_TURN} months**), "
        f"reaching a Settlement Progress of "
        f"**{st.session_state.stats['settlement_progress']}**."
    )
    if st.button("Start a New Game", type="primary"):
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.rerun()


def render_play_area() -> None:
    st.caption(f"🗓️ {period_label(st.session_state.turn)}  ·  Singapore Settlement")
    st.markdown(st.session_state.narrative)
    st.divider()

    if st.session_state.error:
        st.error(st.session_state.error)

    st.subheader("Your decision")
    # AI-generated choices as buttons.
    for i, choice in enumerate(st.session_state.choices):
        if st.button(choice, key=f"choice_{st.session_state.turn}_{i}",
                     use_container_width=True):
            take_turn(choice)
            st.rerun()

    # Free-form custom action.
    # Seed by turn so the placeholder is stable across reruns within a turn
    # but varies turn to turn.
    placeholder = random.Random(st.session_state.turn).choice(
        CUSTOM_ACTION_PLACEHOLDERS
    )
    with st.form(key=f"custom_{st.session_state.turn}", clear_on_submit=True):

        st.markdown("""
            <style>
            div[data-testid="stTextArea"][aria-label="your_label"] small {
                display: none !important;
            }
            </style>
        """, unsafe_allow_html=True)

        custom = st.text_area(
            "…or issue your own order:",
            placeholder=placeholder,
            height=80,
        )
        submitted = st.form_submit_button("Act", use_container_width=True)
    if submitted and custom.strip():
        take_turn(custom.strip())
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Lion City 1819", page_icon="🦁", layout="wide")
    init_state()

    st.title("🦁 Lion City 1819")
    st.caption("A historical survival simulation · Sir Stamford Raffles & the "
               "founding of Singapore")

    render_metrics()
    st.divider()

    if st.session_state.game_over:
        render_game_over()
    else:
        render_play_area()
        render_chronicle()


if __name__ == "__main__":
    main()
