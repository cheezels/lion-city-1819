"""
game_config.py - All constants, prompts, and schema for Lion City 1819.

Adding a new stat? All three layers live here:
  - METRICS, STARTING_STATS, METRIC_HIGHER_IS_BETTER, WARN_METRICS, METRIC_HELP
  - LOSE_CONDITIONS (and WIN_MESSAGE if the win condition changes)
  - RESPONSE_SCHEMA stat_changes.properties + required
  - SYSTEM_PROMPT description of the stat
"""

# Model for game narration. Alternatives: "claude-opus-4-8", "claude-haiku-4-5-20251001".
API_KEY_FILE = "api_key.txt"
MODEL = "claude-sonnet-4-6"
MAX_TOKENS = 3000
MAX_DELTA = 20

# Settlement visual generation.
SCENE_MODEL = "claude-sonnet-4-6"
SCENE_MAX_TOKENS = 8000
SCENE_CONTEXT_MAX_CHARS = 8000
SCENE_SYSTEM_PROMPT = (
    "You are an expert SVG illustrator specialising in historical maps and bird's-eye "
    "settlement views. Your output is always a single, complete, valid SVG document — "
    "no prose, no markdown, just the SVG. You use gradients, layering, and blur filters "
    "to create rich, painterly depth from pure SVG primitives. Every element you draw "
    "contributes to a coherent, atmospheric scene. Do not render a sky — the canvas "
    "is filled by clearing, river, harbour, and settlement structures. "
    "The SETTLEMENT is always the focal subject: open cleared land with buildings, "
    "kampong huts, godowns, wharves, and people must dominate the canvas. "
    "Jungle appears only as a distant fringe at the top edge — never the main subject."
)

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
METRIC_HIGHER_IS_BETTER = {
    "treasury": True,
    "dutch_hostility": False,
    "local_goodwill": True,
    "settlement_progress": True,
}

# Metrics that carry a lose condition and so warrant a danger caption.
WARN_METRICS = {"treasury", "dutch_hostility", "local_goodwill"}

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
CHARACTERS = [
    {"name": "Sultan Hussein Shah",      "role": "Sultan of Johor",           "stat": "local_goodwill"},
    {"name": "Temenggong Abdul Rahman",  "role": "Local Chief",               "stat": "local_goodwill"},
    {"name": "Bugis Trader Community",   "role": "Maritime Merchant Faction", "stat": "local_goodwill"},
    {"name": "Chinese Trader Community", "role": "Merchant & Labour Faction", "stat": "local_goodwill"},
    {"name": "The Dutch",                "role": "Colonial Rival",            "stat": "dutch_hostility"},
]

# Rotating placeholders for the free-form action box.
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
MONTHS_PER_TURN = 2
CHRONICLE_CONTEXT_TURNS = 5
ANNUAL_SUMMARY_TURNS = 6
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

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

WIN_MESSAGE = (
    "You have raised Singapore to a great commercial emporium at the foot of the peninsula, open to all nations. "
    "The Dutch concede the Straits of Malacca and recognise British Singapore by signing the Treaty of London. "
    "The settlement you built from a jungle kampong will one day become one of the great cities of the world."
)


# --------------------------------------------------------------------------- #
# Settlement visual prompt
# --------------------------------------------------------------------------- #

SCENE_SVG_PROMPT_TEMPLATE = """\
CANVAS: 900x600px SVG. Aerial view of Singapore in 1819, looking from the northeast.
Style: semi-realistic historical illustration, muted tropical palette, no text labels.

GEOGRAPHIC SETTING (maintain these throughout; you may evolve them naturally but not drastically):
  - Settlement clearing: THE PRIMARY SUBJECT — a large open zone of pale sandy-tan earth
    occupying the central and lower two-thirds of the canvas, wide at the bottom and tapering
    inland. This is where all buildings, kampongs, wharves, and people sit. It must be visually
    dominant — clearly readable open land, not obscured by trees.
  - Singapore River: a diagonal blue-grey channel cutting NW to SE through the clearing,
    narrowing inland and widening toward the harbour. This is the commercial spine of the
    settlement; kampongs cluster on its north/left bank, godowns and wharves on its south/right bank.
  - Harbour and sea: blue water filling the bottom portion of the canvas (roughly the lower fifth),
    with the river mouth opening into it
  - Tropical jungle and forest: dark green, confined to the upper edges and upper corners of the
    canvas only — a distant fringe of treeline, NOT spreading down into the settlement area.
    Jungle should cover at most the upper quarter of the canvas. Do NOT let jungle intrude into
    the clearing or obscure any buildings.

CURRENT SETTLEMENT STATE — phase: {phase}, progress: {settlement_progress}/100:
{settlement_description}

{scene_counts_block}
{action_context_block}GEOGRAPHIC ANCHORS (keep stable; all settlement elements may evolve freely):
  - The clearing (open land) must dominate the canvas — buildings and structures should be clearly
    visible and numerous, filling the cleared zone
  - Jungle is confined to the upper edge only; it must NOT be the dominant visual element
  - The Singapore River must keep its roughly diagonal NW-to-SE axis through the clearing
  - The sea must remain at the bottom of the canvas
  - All settlement elements stay within the clearing and riverbank zones

OUTPUT: One complete, valid SVG document. No prose. No markdown fences.
  Opening tag: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 600" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
  Closing tag: </svg>
  Allowed elements: rect, ellipse, polygon, path, line, g, defs, linearGradient, radialGradient,
    stop, filter, feGaussianBlur, feComposite, feColorMatrix, clipPath, use.
  No text elements. No XML comments.
  Use gradients liberally — flat solid fills look amateurish. Examples:
    - Sea/harbour: linearGradient from deep blue-grey to lighter near shore
    - Jungle canopy: layered dark greens with radialGradient depth
    - River: linearGradient, darker mid-channel, lighter near banks
  Use feGaussianBlur for: soft drop-shadows under buildings, haze at jungle edge, smoke.
  Layer depth-first: sea/harbour → jungle → clearing → river → structures → foreground detail.\
"""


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

# Anthropic structured-output schema. additionalProperties=false is required on
# every object; "exactly 3 choices" is enforced in _validate (not in schema).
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
