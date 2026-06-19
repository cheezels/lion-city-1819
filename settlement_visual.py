"""
settlement_visual.py — AI-generated settlement widget for Lion City 1819.

Each turn, Claude receives:
  - The previous turn's complete SVG (visual continuity)
  - Current settlement state description (phase, scale)
  - The player's action and narrative summary from this turn

Claude places and shapes all settlement elements freely based on these inputs.
Geographic drift is controlled through prompt constraints rather than
hard-coded coordinates.

Architecture:
  Layer 1: SceneState  — pure dataclass derived from game stats
  Layer 2: SVG generation  — Claude generates complete SVG each turn
  Layer 3: Rendering  — static HTML widget embedding the SVG
  Layer 4: Integration  — render_settlement_widget() called from ui.py main()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import streamlit as st

try:
    import anthropic as _anthropic
except ImportError:
    _anthropic = None  # type: ignore[assignment]

from game_config import (
    SCENE_CONTEXT_MAX_CHARS,
    SCENE_MAX_TOKENS,
    SCENE_MODEL,
    SCENE_SVG_PROMPT_TEMPLATE,
    SCENE_SYSTEM_PROMPT,
)
from game_utils import resolve_api_key as _resolve_api_key

SettlementPhase = Literal["foothold", "visibility", "confrontation", "established"]
RiverActivity = Literal["quiet", "modest", "busy"]


# --------------------------------------------------------------------------- #
# Layer 1: SceneState
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class SceneState:
    settlement_progress: int
    treasury: int
    local_goodwill: int
    dutch_hostility: int
    turn: int
    phase: SettlementPhase
    density_bucket: int
    river_activity: RiverActivity
    fort_visible: bool
    kampong_count: int
    warehouse_count: int
    ships_in_harbour: int
    townspeople_count: int
    player_buildings: tuple[str, ...] = field(default_factory=tuple)


def scene_state_from_game(
    stats: dict,
    turn: int,
    player_buildings: list[str] | None = None,
) -> SceneState:
    sp = int(stats.get("settlement_progress", 5))
    treasury = int(stats.get("treasury", 60))
    goodwill = int(stats.get("local_goodwill", 50))
    hostility = int(stats.get("dutch_hostility", 30))

    if sp < 30:
        phase: SettlementPhase = "foothold"
    elif sp < 45:
        phase = "visibility"
    elif sp < 70:
        phase = "confrontation"
    else:
        phase = "established"

    if treasury < 30:
        river_activity: RiverActivity = "quiet"
    elif treasury < 65:
        river_activity = "modest"
    else:
        river_activity = "busy"

    return SceneState(
        settlement_progress=sp,
        treasury=treasury,
        local_goodwill=goodwill,
        dutch_hostility=hostility,
        turn=turn,
        phase=phase,
        density_bucket=min(sp // 25, 4),
        river_activity=river_activity,
        fort_visible=sp >= 30,
        kampong_count=min(1 + sp // 8, 10),
        warehouse_count=min(sp // 10, 8),
        ships_in_harbour=min(treasury // 25, 4),
        townspeople_count=min(4 + (sp // 10) * 2, 20),
        player_buildings=tuple(player_buildings or []),
    )


# --------------------------------------------------------------------------- #
# Layer 2: SVG generation
# --------------------------------------------------------------------------- #

_SETTLEMENT_DESCRIPTIONS: dict[str, str] = {
    "foothold": (
        "A tiny outpost — a few Malay kampong huts near the river mouth, "
        "barely a clearing in the jungle. The settlement is just beginning."
    ),
    "visibility": (
        "A small but growing settlement — kampong clusters on the north bank, "
        "a handful of godowns on the south, a modest wharf, some river activity."
    ),
    "confrontation": (
        "A recognisable colonial port — multiple warehouses lining the south bank, "
        "a busy waterfront, established kampong quarters, Fort Canning on the hill."
    ),
    "established": (
        "A thriving entrepôt — dense wharves, crowded kampongs, mixed colonial "
        "and Malay architecture, ships from many nations in the harbour."
    ),
}


def _build_svg_prompt(
    scene: SceneState,
    previous_svg: str = "",
    action_context: str = "",
) -> str:
    settlement_description = _SETTLEMENT_DESCRIPTIONS.get(scene.phase, "")

    if action_context:
        action_context_block = (
            "THIS TURN'S EVENTS:\n"
            + action_context
            + "\n\nYOU MUST visibly incorporate ALL of these events. Make the changes obvious:\n"
            "  - Named construction (hospital, mosque, barracks, court, school, "
            "stockade, godown, fort, lighthouse, temple, warehouse, wharf): draw a "
            "recognisable structure with contextually appropriate shapes and details\n"
            "  - Expansion or investment: new buildings, extended jetties, more boats\n"
            "  - Conflict, fire, or crisis: damaged structures, reduced activity, "
            "smoke, defensive earthworks\n"
            "  - Trade or diplomacy: more vessels, goods on the wharf, "
            "activity near the river mouth\n\n"
        )
    else:
        action_context_block = ""

    fort_text = (
        "yes — draw a recognisable fort structure on the hill"
        if scene.fort_visible
        else "not yet — omit entirely"
    )
    scene_counts_block = (
        f"REQUIRED ELEMENT COUNTS — draw approximately these many of each:\n"
        f"  - Kampong huts (north bank): {scene.kampong_count}\n"
        f"  - Godowns / warehouses (south bank): {scene.warehouse_count}\n"
        f"  - Ships / boats (harbour + river mouth): {scene.ships_in_harbour}\n"
        f"  - Townspeople figures (small): {scene.townspeople_count}\n"
        f"  - Fort Canning on hill: {fort_text}\n"
    )

    scene_text = SCENE_SVG_PROMPT_TEMPLATE.format(
        phase=scene.phase,
        settlement_progress=scene.settlement_progress,
        settlement_description=settlement_description,
        scene_counts_block=scene_counts_block,
        action_context_block=action_context_block,
    )

    # Prepend previous SVG context via concatenation to avoid curly-brace conflicts
    if previous_svg:
        if len(previous_svg) > SCENE_CONTEXT_MAX_CHARS:
            previous_svg = previous_svg[:SCENE_CONTEXT_MAX_CHARS]
        context_block = (
            "PREVIOUS TURN'S SVG (geographic reference only — do NOT copy settlement elements):\n\n"
            + previous_svg
            + "\n\nPreserve ONLY: river axis, sea position, jungle backdrop, canvas proportions. "
            "Settlement elements (buildings, boats, kampongs, wharves, figures) MUST change to "
            "match the required counts and events described below. Add, remove, or visibly modify them.\n\n"
        )
    else:
        context_block = (
            "FIRST RENDER — build the complete scene from scratch "
            "following the specifications below.\n\n"
        )

    return context_block + scene_text


def generate_scene_svg(
    scene: SceneState,
    api_key: str,
    previous_svg: str | None = None,
    action_context: str = "",
) -> str | None:
    if _anthropic is None:
        return None
    try:
        client = _anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=SCENE_MODEL,
            max_tokens=SCENE_MAX_TOKENS,
            system=SCENE_SYSTEM_PROMPT,
            messages=[{
                "role": "user",
                "content": _build_svg_prompt(scene, previous_svg or "", action_context),
            }],
        )
        if not response.content:
            return None
        svg = response.content[0].text.strip()

        # Strip stray markdown fences
        if "```" in svg:
            lines = [ln for ln in svg.split("\n") if not ln.strip().startswith("```")]
            svg = "\n".join(lines).strip()

        if "<svg" not in svg:
            return None

        # Ensure the SVG fits its container rather than cropping
        svg = svg.replace('preserveAspectRatio="xMidYMid slice"', 'preserveAspectRatio="xMidYMid meet"')
        return svg
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Layer 3: Rendering
# --------------------------------------------------------------------------- #

_PHASE_DESCRIPTIONS = {
    "foothold": (
        "A near-empty stretch of Singapore's southern coast. "
        "Dense jungle and mangrove crowd the river's edge; a handful of Malay kampong huts "
        "are the only signs of habitation. The air smells of salt and green decay."
    ),
    "visibility": (
        "The first outlines of a settlement are taking shape along the Singapore River. "
        "Clearings have been cut, a few godowns rise near the south bank, "
        "and Fort Canning hill has been claimed. Word has reached Batavia."
    ),
    "confrontation": (
        "A recognisable colonial port is emerging. Warehouses line the south bank, "
        "kampongs spread along the north, and ships crowd the roads. "
        "The Dutch watch from the horizon."
    ),
    "established": (
        "Singapore has become a bustling entrepôt. The harbour teems with traders "
        "from every quarter — Malay, Chinese, Bugis, European. "
        "The settlement Raffles envisioned is becoming real."
    ),
}


def _render_static_widget(svg: str, scene: SceneState) -> None:
    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  html {{ height: 100%; }}
  body {{ margin: 0; padding: 0; background: #1a1a1a; overflow: hidden; height: 100%; }}
  #widget {{ position: relative; width: 100%; height: 100%; }}
  #phase-label {{
    position: absolute; bottom: 8px; left: 10px;
    font-family: Georgia, serif; font-size: 12px;
    color: rgba(255,255,255,0.88);
    background: rgba(0,0,0,0.48);
    padding: 3px 8px; border-radius: 3px;
  }}
</style>
</head>
<body>
<div id="widget">
  {svg}
  <div id="phase-label">Singapore, {_turn_to_year(scene.turn)}</div>
</div>
</body>
</html>"""

    st.components.v1.html(html, height=800, scrolling=False)

def _turn_to_year(turn: int) -> str:
    year = 1819 + (turn * 2) // 12
    return str(year)


def _render_placeholder(scene: SceneState) -> None:
    desc = _PHASE_DESCRIPTIONS.get(scene.phase, "")
    st.info(
        f"**Settlement View** · *{scene.phase.capitalize()} phase* · "
        f"Settlement Progress {scene.settlement_progress}/100\n\n{desc}",
        icon="🗺️",
    )


# --------------------------------------------------------------------------- #
# Layer 4: Integration entry point
# --------------------------------------------------------------------------- #

def render_settlement_widget() -> None:
    """Called from ui.py main(). Manages cache and delegates to renderer."""
    stats = st.session_state.get("stats", {})
    turn = st.session_state.get("turn", 0)
    player_buildings = st.session_state.get("player_buildings", [])

    scene = scene_state_from_game(stats, turn, player_buildings)
    current_svg = st.session_state.get("scene_svg")
    current_svg_turn = st.session_state.get("scene_svg_turn")

    needs_regen = (current_svg is None) or (current_svg_turn != turn)

    if needs_regen:
        log = st.session_state.get("log", [])
        action_context = ""
        if log:
            entry = log[-1]
            action_context = entry.get("action", "") + "\n" + entry.get("summary", "")

        api_key = _resolve_api_key()
        if api_key:
            with st.spinner("Sketching the settlement..."):
                new_svg = generate_scene_svg(
                    scene, api_key,
                    previous_svg=current_svg,
                    action_context=action_context,
                )
            if new_svg:
                st.session_state.scene_svg = new_svg
                st.session_state.scene_svg_turn = turn
                current_svg = new_svg

    if current_svg:
        _render_static_widget(current_svg, scene)
    else:
        _render_placeholder(scene)
