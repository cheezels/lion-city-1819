"""
Lion City 1819 — An AI-driven text-based historical survival simulator.

You play Sir Stamford Raffles, founding the British East India Company (EIC)
settlement at Singapore from January 1819. Survive political, economic, and
military pressure while growing the settlement, two months at a time.

Run with:  streamlit run app.py
Requires:  ANTHROPIC_API_KEY (api_key.txt file, st.secrets, or env var)
           Get a key at https://console.anthropic.com/
"""

from __future__ import annotations

import base64
import json
import random

import streamlit as st

try:
    import anthropic
except ImportError:  # pragma: no cover
    anthropic = None


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

# --- Anthropic API key ----------------------------------------------------- #
# The key lives in a separate, git-ignored file so it is never committed.
# Create a plain-text file named `api_key.txt` next to app.py containing only
# your key

# Anthropic's most capable model. Alternatives you can swap in:
# "claude-sonnet-4-6" (faster/cheaper), "claude-haiku-4-5" (fastest).
API_KEY_FILE = "api_key.txt"
MODEL = "claude-sonnet-4-6"
# Headroom so the structured JSON (narrative + 3 choices + stats) is never
# truncated mid-object — truncated JSON is the main cause of parse failures.
MAX_TOKENS = 3000

# Hard ceiling on how far any single stat may move in one turn. The prompt asks
# the model to keep swings small (typically 5-10, never beyond ±20); this is the
# belt-and-suspenders guardrail so a misbehaving reply can never nuke a stat.
MAX_DELTA = 20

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
    "settlement_progress": 5,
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
        "free-trade entrepot — infrastructure, population, and commerce. The "
        "slowest-moving stat; it advances gradually with investment and falls "
        "under sustained crisis. Reach 90 with all other stats viable to win. "
        "Higher is better."
    ),
}

# Recurring NPCs anchored to the stat they most influence.
# Drives character disposition tracking, AI prompt context, and metric tooltips.
CHARACTERS = [
    {"name": "Sultan Hussein Shah",      "role": "Sultan of Johor",           "stat": "local_goodwill"},
    {"name": "Temenggong Abdul Rahman",  "role": "Local Chief",               "stat": "local_goodwill"},
    {"name": "Bugis Trader Community",   "role": "Maritime Merchant Faction", "stat": "local_goodwill"},
    {"name": "Chinese Trader Community", "role": "Merchant & Labour Faction", "stat": "local_goodwill"},
    {"name": "The Dutch",                "role": "Colonial Rival",            "stat": "dutch_hostility"},
]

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
MONTHS_PER_TURN = 2  # Each turn advances time by this many months.
CHRONICLE_CONTEXT_TURNS = 5  # Log summaries sent to AI as recent history context.
ANNUAL_SUMMARY_TURNS = 6    # Trigger a Year-in-Review summary every N turns; expand to 12+ later.
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

# Monsoon season definitions keyed by season name.
# Months are 0-indexed (0=January). Season is a pure function of turn number.
MONSOON_SEASONS = {
    "northeast": {
        "months": {10, 11, 0, 1, 2},   # November–March
        "label": "Northeast Monsoon",
        "treasury_delta": -3,
        "description": (
            "The northeast monsoon drives Chinese junks south from Canton and Amoy. "
            "Seas run rough; Dutch frigate movements out of Batavia are constrained "
            "by the weather."
        ),
    },
    "southwest": {
        "months": {4, 5, 6, 7, 8},     # May–September
        "label": "Southwest Monsoon",
        "treasury_delta": 2,
        "description": (
            "The southwest monsoon fills the Bugis proas' sails. The Archipelago "
            "trade routes open wide; this is the prime season for maritime "
            "negotiation."
        ),
    },
    "intermonsoon": {
        "months": {3, 9},              # April, October
        "label": "Intermonsoon",
        "treasury_delta": 0,
        "description": (
            "Between the monsoons the seas lie fickle. Traders of all nations "
            "watch the skies and delay their departures."
        ),
    },
}

# Game-over conditions: (metric, comparison, threshold, message)
LOSE_CONDITIONS = [
    ("treasury", "<=", 0,
     "The EIC directors in Calcutta lose faith and pull all funding. "
     "The Singapore venture is abandoned."),
    ("dutch_hostility", ">=", 100,
     "The Dutch declare the settlement an illegal incursion. A naval "
     "blockade and invasion force ends the British presence."),
    ("local_goodwill", "<=", 0,
     "The Malay chiefs withdraw their support. A local uprising overruns "
     "the fledgling settlement."),
]

# Victory message shown when settlement_progress >= 90 with other stats viable.
WIN_MESSAGE = (
    "You have raised Singapore to a great commercial emporium at the foot of the peninsula, open to all nations. "
    "The Dutch concede the Straits of Malacca and recognise British Singapore by signing the Treaty of London. "
    "The settlement you built from a jungle kampong will one day become one of the great cities of the world."
)


# --------------------------------------------------------------------------- #
# System prompt & response schema
# --------------------------------------------------------------------------- #

SYSTEM_PROMPT = """\
You are the simulation engine for a serious historical survival game set in \
early colonial Singapore. The player is Sir Thomas Stamford Raffles, acting for \
the British East India Company (EIC), beginning January 1819.

HISTORICAL GROUNDING — stay faithful to the period and place:
- Key figures (address them by name, not by faction label alone):
  • William Farquhar (Resident & Commandant): pragmatic, locally respected, \
loyal to Raffles.
  • Sultan Hussein Shah (Sultan of Johor): cautious and legitimacy-starved; \
conflicted between British patronage and Malay pride.
  • Temenggong Abdul Rahman: entrepreneurial and comfortable with British \
presence, but opportunistic.
  • The Dutch (Malacca and Batavia): hostile through proxies and Riau allies; \
applies diplomatic pressure before military action.
  • Bugis Trader Community: fiercely independent maritime traders; loyalty \
hinges on free trade — any hint of monopoly or preferential tariffs drives \
them away.
  • Chinese Trader Community: pragmatic settlers and merchants; primary concern \
is port safety and security — piracy, disorder, and instability erode their \
confidence fastest.
- Real conditions: the Anglo-Dutch rivalry over the East Indies, the value of \
a free-trade entrepot, the northeast/southwest monsoons, malaria and tropical \
disease, piracy in the Straits and Riau archipelago, gambier and pepper \
plantations, opium and gambling tax farms as revenue.
- Tone: grounded, evocative, period-appropriate. No anachronisms (no modern \
technology, slang, or 20th-century concepts). Narration 3–5 short paragraphs.

MONSOON SEASONS: Each turn's prompt includes a SEASON line naming the current \
monsoon. Use it to shape the narrative: during the Northeast Monsoon \
(November–March) Chinese junks arrive from Canton and Amoy, seas run rough, \
Dutch frigate sorties from Batavia are constrained, and treasury upkeep rises \
(the code already applies a passive drain of −3). During the Southwest Monsoon \
(May–September) Bugis proas crowd the anchorage, Archipelago trade opens wide, \
and the season's commerce adds a modest treasury benefit (+2 is already applied). \
During the Intermonsoon (April, October) the weather is unsettled and no faction \
has a seasonal advantage. Let the season inform which traders appear in the roads, \
what Dutch naval actions are plausible, and the general rhythm of life in the \
settlement — but do not override the player's chosen action.

OUTPUT: Respond with a single JSON object matching the required schema. \
Never reply in plain prose and never wrap the JSON in markdown fences.

TIME: Each turn covers exactly TWO months. Narrate the full sweep — let the \
player's action unfold over the period, reflect seasonality (monsoons), and \
account for the slow pace of 1800s communication (letters to Calcutta or \
London take months; earlier envoys or ships may arrive within this window).

DELTA SCALE — match the size of each delta to the ambition and risk of the \
player's action:
- Cautious or minor action: 0–5 points on the stat most affected.
- Ordinary action: 5–10 points.
- Bold, expensive, or risky action: up to 15–20 points on the stat it most \
affects.
- Hard cap: no single delta ever exceeds ±20. Multiple stats can move at once \
in small amounts. A stat unaffected by the action stays at 0.
- Settlement Progress is the slowest-moving stat: cap its delta at 5–6 even \
for bold investment, and 10 only in truly exceptional circumstances.

TRADEOFFS (no free lunch): most meaningful actions carry a cost as well as a \
benefit — stats move in different directions. Raising revenue (taxes, port \
duties, opium/gambling farms) tends to lower Local Goodwill; expanding \
presence or fortifying raises Dutch Hostility; acting against the Dutch drains \
Treasury. Reward shrewd actions that thread these tensions, but rarely let a \
single action improve everything at once.

TELEGRAPHING: any negative delta larger than 10 must be the payoff of a threat \
already visible in the previous narrative or choice. Name the threat \
specifically one turn ahead — a Dutch captain's frigate off Batam Island, a \
faction leader's hostile letter. Vague warnings ("the Dutch may cause trouble") \
are invisible and do not count as foreshadowing.

NO SUDDEN DEATH: never drive a healthy stat (35+ margin from its danger edge) \
past a lose threshold in a single turn. Crises must build over two or more \
turns; the player always has at least one turn to react. After a turn where \
combined absolute stat losses exceed 20, the next turn must include at least \
one viable recovery path — never guaranteed, but always present.

GAME ARC: The game has a deliberate three-phase arc keyed to Settlement \
Progress (SP). Phase 1 — Foothold (SP 0–30): Batavia dismisses the outpost \
as a trivial irritant; Dutch Hostility must NOT meaningfully rise during this \
phase regardless of player actions. Local Goodwill is the sole existential \
pressure — Malay chiefs are watchful, trust is fragile, and a single \
diplomatic misstep can unravel the treaty. Phase 2 — Visibility (SP 30–45): \
Batavia notices Singapore's growth and sends diplomatic protests and warnings, \
but stops short of force. Dutch Hostility may rise slowly from visible \
expansion, but is not yet a dominant threat; Local Goodwill remains the \
harder problem. Phase 3 — Confrontation (SP 45+): Dutch Hostility becomes \
the dominant existential threat as Malacca and Batavia begin to mobilise \
ships and troops. At SP 70+ the Dutch may make a final aggressive push before \
accepting the fait accompli. Apply small standing pressures each turn even \
without direct player investment: Treasury bleeds to garrison and \
administration upkeep, and Settlement Progress slips when neglected — inaction \
is never free.

LONG-TERM EVENTS (new_pending_events): Register an event ONLY if all three \
apply: (1) the player explicitly initiated it, (2) it has a specific \
recognisable result the player is waiting for, (3) completion takes 2+ \
periods. Give each entry a concrete description naming the project, envoy, or \
ship. Do NOT register stat pressures, Dutch reactions, or background flavour \
you invented. Typical durations: construction 2–4 turns; Calcutta letter 2–3 \
turns; London letter 3–4 turns; local mission 2 turns. When the prompt shows \
EVENTS NOW ARRIVING, weave them into the narrative and do not re-register \
them. If nothing qualifies this turn, emit [].

CHARACTER DISPOSITIONS: Each turn you receive the current disposition of key \
characters toward the settlement (-100 hostile to +100 allied) under \
"CHARACTER DISPOSITIONS". In your response, emit character_updates only for \
characters whose disposition meaningfully changed this turn (delta -30 to +30). \
Emit {} if none changed. Disposition shapes narrative behavior:
- Below -50: the character is actively obstructive (Sultan Hussein threatens \
to void treaty clauses, Bugis traders relocate their fleets, the Dutch \
accelerate pressure).
- Above +70: occasional unsolicited favorable outcomes (Farquhar completes \
works ahead of schedule, Temenggong delivers intelligence, Bugis captains warn \
of approaching threats, Chinese merchants extend credit).

STATS:
- Treasury (0–100): EIC funds and confidence. Bleeds each turn to garrison and \
administration upkeep; increased by revenue. Below 20, Local Goodwill begins \
to erode — the EIC cannot honour its agreements with the Temenggong and Sultan \
Hussein. Reaching 0 ends the game.
- Dutch Hostility (0–100): how aggressively Malacca and Batavia contest our \
presence; lower is better. Rises with visible British expansion and \
provocations. Settlement Progress growth is itself a provocation: negligible (0–1 \
pts/turn) at SP below 30 — Batavia does not yet take the outpost seriously; \
+1–2 pts/turn at SP 30–45 as Dutch diplomatic concern grows; +2–4 at SP \
45–70 as Malacca and Batavia begin to mobilise; +3–6 at SP 70+ as the Dutch \
make their final aggressive push. Lowered through cooperation \
or by cutting Dutch influence directly. Reaching 100 ends the game.
- Local Goodwill (0–100): support of Sultan Hussein, the Temenggong, and the \
local population. Rises slowly; falls fast — exploitation erodes it quickly \
while trust returns only a few points at a time. The primary early-game \
challenge (SP below 50). Reaching 0 ends the game.
- Settlement Progress (0–100): the long-arc transformation from trading post \
to established colony. Rises as Singapore grows more developed, populous, and \
prosperous; falls under threat, disease, or neglect. Reaching 90 while \
Treasury > 20, Dutch Hostility < 80, and Local Goodwill > 20 is VICTORY — \
Singapore becomes an undeniable fait accompli, and the Anglo-Dutch Treaty of \
1824 that will legitimise British presence permanently is set in motion.

Write this two-month period's events as a direct consequence of the player's \
last action."""

# Anthropic structured-output schema (JSON Schema) guarantees valid JSON every
# turn via output_config.format. Anthropic structured outputs require
# additionalProperties=false on every object; they don't support array
# min/max constraints, so the "exactly 3 choices" rule is enforced in _validate.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "narrative": {
            "type": "string",
            "description": "3-5 short paragraphs narrating the key events across "
                           "this two-month period and the situation the player "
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
            "additionalProperties": False,
        },
        "choices": {
            "type": "array",
            "description": "Exactly 3 distinct action choices for the player.",
            "items": {"type": "string"},
        },
        "new_pending_events": {
            "type": "array",
            "description": "Deferred consequences created this turn. Empty array if none.",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "turns_until_due": {"type": "integer"},
                },
                "required": ["description", "turns_until_due"],
                "additionalProperties": False,
            },
        },
        "character_updates": {
            "type": "object",
            "description": (
                "Disposition delta for characters meaningfully affected this turn "
                "(range -30 to +30 per character). Emit {} if no character's "
                "disposition changed this turn."
            ),
            "properties": {
                "Sultan Hussein Shah":      {"type": "integer"},
                "Temenggong Abdul Rahman":  {"type": "integer"},
                "Bugis Trader Community":   {"type": "integer"},
                "Chinese Trader Community": {"type": "integer"},
                "The Dutch":               {"type": "integer"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    "required": ["narrative", "log_summary", "stat_changes", "choices",
                 "new_pending_events", "character_updates"],
    "additionalProperties": False,
}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def get_api_key() -> str | None:
    """Resolve the Anthropic API key.

    Resolution order (first hit wins):
      1. api_key.txt file next to app.py (path in API_KEY_FILE; git-ignored)
      2. .streamlit/secrets.toml  (ANTHROPIC_API_KEY)
      3. ANTHROPIC_API_KEY environment variable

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
    try:
        if "ANTHROPIC_API_KEY" in st.secrets:
            return st.secrets["ANTHROPIC_API_KEY"]
    except Exception:
        pass
    import os
    return os.environ.get("ANTHROPIC_API_KEY")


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


def get_monsoon(turn: int) -> dict:
    """Return the monsoon season dict for the given turn number."""
    month_idx = (START_MONTH - 1 + turn * MONTHS_PER_TURN) % 12
    for season in MONSOON_SEASONS.values():
        if month_idx in season["months"]:
            return season
    return MONSOON_SEASONS["intermonsoon"]


def _monsoon_block(turn: int) -> str:
    """Return a formatted season context block for injection into the AI prompt."""
    s = get_monsoon(turn)
    return f"SEASON: {s['label']} — {s['description']}\n\n"


def check_game_over() -> str | None:
    s = st.session_state.stats
    if (s["settlement_progress"] >= 90
            and s["treasury"] > 20
            and s["dutch_hostility"] < 80
            and s["local_goodwill"] > 20):
        return WIN_MESSAGE
    for metric, op, threshold, msg in LOSE_CONDITIONS:
        val = s[metric]
        if (op == "<=" and val <= threshold) or (op == ">=" and val >= threshold):
            return msg
    return None


def _character_dispositions_block() -> str:
    """Return a formatted block of current character dispositions for the AI prompt."""
    dispositions = st.session_state.get("character_dispositions", {})
    if not dispositions:
        return ""
    lines = "\n".join(
        f"  {c['name']}: {dispositions.get(c['name'], 0):+d}"
        for c in CHARACTERS
    )
    return f"CHARACTER DISPOSITIONS (-100 hostile to +100 allied):\n{lines}\n\n"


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
    recent = st.session_state.get("log", [])[-CHRONICLE_CONTEXT_TURNS:]
    chronicle_block = ""
    if recent:
        lines = "\n".join(f"- {e['date']}: {e['summary']}" for e in recent)
        chronicle_block = f"RECENT CHRONICLE (last {len(recent)} periods):\n{lines}\n\n"

    history = st.session_state.get("last_narrative", "")
    if history:
        state_block = f"PREVIOUS SITUATION:\n{history}\n\n{state_block}"
    events_block = _due_events_block(st.session_state.turn)
    char_block = _character_dispositions_block()
    monsoon_block = _monsoon_block(st.session_state.turn)
    return f"{chronicle_block}{events_block}{char_block}{monsoon_block}{state_block}"


def _due_events_block(current_turn: int) -> str:
    """Return a formatted block of events due this turn, or empty string if none."""
    events = st.session_state.get("pending_events", [])
    due = [e for e in events if e.get("due_turn", 0) <= current_turn]
    if not due:
        return ""
    lines = "\n".join(f"- {e['description']}" for e in due)
    return (
        f"EVENTS NOW ARRIVING (deferred consequences that mature this period):\n"
        f"{lines}\n"
        f"Weave these naturally into this turn's narrative — they have now occurred.\n\n"
    )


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
    """Extract text from an Anthropic response, guarding against refused or
    truncated replies that would otherwise yield no usable JSON."""
    try:
        # max_tokens means the JSON was cut off and won't parse; refusal means
        # the safety system declined and there is no structured content.
        if resp.stop_reason in ("max_tokens", "refusal"):
            return None
        for block in resp.content:
            if block.type == "text":
                return block.text
        return None
    except Exception:
        return None


def call_engine(player_action: str) -> dict | None:
    """Call Claude with structured JSON output; return parsed dict or None."""
    api_key = get_api_key()
    if not api_key:
        st.session_state.error = (
            "The game is not configured with an API key. Please contact "
            "the operator."
        )
        return None
    if anthropic is None:
        st.session_state.error = (
            "The 'anthropic' package is not installed. "
            "Run: pip install anthropic"
        )
        return None

    try:
        client = anthropic.Anthropic(api_key=api_key)

        history = st.session_state.get("messages", [])
        # First turn of a new game or first turn after a save-load: inject full context.
        # On subsequent turns the model already has history so we only send the action.
        if not history:
            user_content = build_prompt(player_action) # Builds fresh history for save loads
        else:
            events_block = _due_events_block(st.session_state.turn)
            char_block = _character_dispositions_block()
            monsoon_block = _monsoon_block(st.session_state.turn)
            user_content = (
                f"CURRENT PERIOD ({MONTHS_PER_TURN} months): "
                f"{period_label(st.session_state.turn)}\n"
                f"CURRENT STATS (0-100): "
                f"Treasury={st.session_state.stats['treasury']}, "
                f"Dutch Hostility={st.session_state.stats['dutch_hostility']}, "
                f"Local Goodwill={st.session_state.stats['local_goodwill']}, "
                f"Settlement Progress={st.session_state.stats['settlement_progress']}\n\n"
                f"{events_block}"
                f"{char_block}"
                f"{monsoon_block}"
                f"PLAYER ACTION FOR THIS PERIOD: {player_action}"
            )
        messages = history + [{"role": "user", "content": user_content}]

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

        # Persist the full exchange so the next turn sees the accumulated history.
        messages.append({"role": "assistant", "content": text})
        st.session_state.messages = messages

        return result
    except anthropic.RateLimitError:
        st.session_state.error = (
            "API error (429): rate limit reached — wait a minute and retry."
        )
    except anthropic.APIStatusError as e:  # auth, permission, server, etc.
        code = getattr(e, "status_code", "?")
        msg = getattr(e, "message", str(e))
        st.session_state.error = f"API error ({code}): {msg}"
    except Exception as e:  # pragma: no cover - defensive catch-all
        st.session_state.error = f"Unexpected error: {e}"
    return None


def generate_annual_summary() -> str:
    """Call Claude to produce a rich Year-in-Review narrative from the accumulated history."""
    api_key = get_api_key()
    if not api_key or anthropic is None:
        return ""
    summary_prompt = (
        f"You have just completed another period in the founding of Singapore "
        f"({period_label(st.session_state.turn - 1)} to "
        f"{period_label(st.session_state.turn - 1)}). "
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
            messages=st.session_state.messages + [
                {"role": "user", "content": summary_prompt}
            ],
        )
        return _response_text(resp) or ""
    except Exception as e:
        st.session_state.error = f"Year-in-Review error: {e}"
        return ""


def _compress_messages(summary_text: str) -> None:
    """Replace the last ANNUAL_SUMMARY_TURNS turn-pairs with a single summary message."""
    messages = st.session_state.get("messages", [])
    keep = max(0, len(messages) - ANNUAL_SUMMARY_TURNS * 2)
    compressed = {
        "role": "assistant",
        "content": (
            f"[YEAR-IN-REVIEW — through {period_label(st.session_state.turn - 1)}]\n\n"
            f"{summary_text}"
        ),
    }
    st.session_state.messages = messages[:keep] + [compressed]


def apply_result(result: dict, player_action: str) -> None:
    """Apply deltas, advance time, and record history."""
    deltas = result.get("stat_changes", {})
    before = dict(st.session_state.stats)
    for key in METRICS:
        # Cap the raw delta to ±MAX_DELTA before applying, then clamp the
        # resulting value to the 0-100 range the UI/lose-conditions expect.
        delta = max(-MAX_DELTA, min(MAX_DELTA, int(deltas.get(key, 0))))
        st.session_state.stats[key] = clamp(
            st.session_state.stats[key] + delta
        )
    # Apply the passive monsoon treasury pressure independent of AI deltas.
    monsoon = get_monsoon(st.session_state.turn)
    st.session_state.stats["treasury"] = clamp(
        st.session_state.stats["treasury"] + monsoon["treasury_delta"]
    )
    # Record the actual visible movement after clamping — this is what the
    # bars show, so the displayed change always matches the displayed value.
    st.session_state.deltas = {
        key: st.session_state.stats[key] - before[key] for key in METRICS
    }
    # Pending events: purge fired ones (due_turn <= current_turn were already
    # injected into this turn's prompt), then register new ones from the AI.
    current_turn = st.session_state.turn
    st.session_state.pending_events = [
        e for e in st.session_state.get("pending_events", [])
        if e["due_turn"] > current_turn
    ]
    for ev in result.get("new_pending_events", []):
        try:
            st.session_state.pending_events.append({
                "description": str(ev["description"]).strip(),
                "due_turn": current_turn + max(2, int(ev["turns_until_due"])),
            })
        except (TypeError, KeyError, ValueError):
            pass
    st.session_state.pending_events = st.session_state.pending_events[-10:]  # hard cap
    char_updates = result.get("character_updates", {})
    dispositions = st.session_state.get("character_dispositions", {c["name"]: 0 for c in CHARACTERS})
    for name, delta in char_updates.items():
        if name in dispositions:
            dispositions[name] = max(-100, min(100, dispositions[name] + int(delta)))
    st.session_state.character_dispositions = dispositions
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
        st.session_state.game_won = (over == WIN_MESSAGE)


def _dev_win() -> None:
    """Cheat code: bypass the AI and force stats to the win condition."""
    before = dict(st.session_state.stats)
    st.session_state.stats.update({
        "settlement_progress": 90,
        "treasury": 50,
        "dutch_hostility": 50,
        "local_goodwill": 50,
    })
    st.session_state.deltas = {
        key: st.session_state.stats[key] - before[key] for key in METRICS
    }
    st.session_state.turn += 1
    st.session_state.narrative = "[DEV] Stats forced to win condition."
    st.session_state.last_narrative = st.session_state.narrative
    st.session_state.choices = ["Continue", "Continue", "Continue"]
    st.session_state.log.append({
        "date": period_label(st.session_state.turn - 1),
        "action": "raffles win test",
        "summary": "[DEV] Stats set to win condition.",
        "stats": dict(st.session_state.stats),
    })
    st.session_state.error = None
    over = check_game_over()
    if over:
        st.session_state.game_over = True
        st.session_state.game_over_msg = over
        st.session_state.game_won = (over == WIN_MESSAGE)


def take_turn(player_action: str) -> None:
    if player_action.strip().lower() == "raffles win test":
        _dev_win()
        return
    with st.spinner(f"Advancing to {period_label(st.session_state.turn + 1)}..."):
        result = call_engine(player_action)
    if result:
        apply_result(result, player_action)
        if (not st.session_state.game_over
                and st.session_state.turn % ANNUAL_SUMMARY_TURNS == 0):
            with st.spinner("Composing your Year in Review..."):
                summary = generate_annual_summary()
            if summary:
                _compress_messages(summary)
                st.session_state.annual_summary = summary
                st.session_state.awaiting_annual_summary = True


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


_SAVE_KEYS = [
    "stats", "deltas", "turn", "log",
    "narrative", "last_narrative", "choices",
    "game_over", "game_over_msg", "game_won",
    "pending_events", "character_dispositions",
]


def encode_save() -> str:
    payload: dict = {"version": 1}
    for k in _SAVE_KEYS:
        payload[k] = st.session_state.get(k)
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
    """Combine the stat explanation with current character dispositions for the help tooltip."""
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
    st.caption(
        f"🗓️ {period_label(st.session_state.turn)}  ·  "
        f"{get_monsoon(st.session_state.turn)['label']}  ·  Singapore Settlement"
    )
    st.markdown(st.session_state.narrative)
    st.divider()

    if st.session_state.error:
        st.error(st.session_state.error)

    if st.session_state.get("awaiting_annual_summary"):
        st.subheader("Year in Review")
        st.info(st.session_state.annual_summary)
        if st.button("Continue to next period →", type="primary"):
            st.session_state.annual_summary = None
            st.session_state.awaiting_annual_summary = False
            st.rerun()
        return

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
            st.code(encode_save(), language=None)

        with load_tab:
            st.caption("Paste a save code below and click Resume.")
            paste = st.text_area("Save code", height=80, key="_load_paste", label_visibility="collapsed")
            if st.button("Resume from save", key="_load_btn"):
                payload = decode_save(paste)
                if payload is None:
                    st.error("Invalid save code — make sure you copied the full LC1819:… string.")
                else:
                    payload.setdefault("pending_events", [])  # backward compat
                    payload.setdefault("character_dispositions", {c["name"]: 0 for c in CHARACTERS})
                    missing = [k for k in _SAVE_KEYS if k not in payload]
                    if missing:
                        st.error(f"Save code is missing fields: {', '.join(missing)}")
                    else:
                        for k in _SAVE_KEYS:
                            st.session_state[k] = payload[k]
                        st.session_state.error = None
                        # Reset conversation history — the next turn re-seeds from the save summary.
                        st.session_state.messages = []
                        st.session_state.annual_summary = None
                        st.session_state.awaiting_annual_summary = False
                        st.rerun()


def main() -> None:
    st.set_page_config(page_title="Lion City 1819", page_icon="🦁", layout="wide")
    init_state()

    st.title("Lion City 1819")
    st.caption("A historical survival simulation · Sir Stamford Raffles & the "
               "founding of Singapore")

    render_metrics()
    st.divider()

    if st.session_state.game_over:
        render_game_over()
    else:
        render_play_area()
        render_chronicle()
        render_pending_events()

    render_save_load()


if __name__ == "__main__":
    main()
