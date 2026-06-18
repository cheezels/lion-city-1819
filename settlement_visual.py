"""
settlement_visual.py — AI-generated settlement widget for Lion City 1819.

Layout (800×500 canvas, isometric-style from the northeast):
  Clearing        : trapezoidal (wider at bottom for depth perspective)
                    top y=155, x=230–570  |  bottom y=380, x=105–695
  Singapore River : diagonal NW→SE through the clearing, blue water
                    starts ~(335,155), ends ~(568,378)
  Sea / Marina Bay: y=385–500 (full width)
  Forest          : dark green background, static (no dynamic changes)

  NW riverbank (kampong side): left of river (lower x), x≈270–310
  SE riverbank (godown side):  right of river (higher x), x≈450–560

Architecture:
  Layer 1: SceneState  — pure dataclass derived from game stats
  Layer 2: SVG generation  — Python builds fixed geography; Claude adds settlement
  Layer 3: Caching  — session-state cache keyed on visually-meaningful fields
  Layer 4: Animation  — HTML5 Canvas overlay with JS walker animation
  Layer 5: Integration  — render_settlement_widget() called from app.py main()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

import streamlit as st

try:
    import anthropic as _anthropic
except ImportError:
    _anthropic = None  # type: ignore[assignment]

SCENE_MODEL = "claude-sonnet-4-6"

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
# Layer 2: SVG generation — Python base + Claude settlement elements
# --------------------------------------------------------------------------- #

# River centre path (bezier approximation for settlement element placement):
#   M 335,155  Q 362,210 385,255  Q 412,302 458,340  Q 512,366 568,378
#
# At a given y, river centre x ≈ 335 + (y − 155) × 1.0  (rough linear approx)
# NW bank (left/kampong side): river centre x − 12
# SE bank (right/godown side): river centre x + 12
#
# Fixed coordinate zones on the 800×500 canvas:
#   Clearing top     : y = 155, x = 230–570
#   Clearing bottom  : y = 380, x = 105–695
#   Sea              : y = 385–500
#   NW riverbank     : left of river (kampongs), x ≈ 270–310
#   SE riverbank     : right of river (godowns), x ≈ 448–560

def _kampong_positions(count: int) -> list[tuple[int, int]]:
    """(x, y) centres for kampong clusters along the NW/left riverbank."""
    return [
        (295, 210),
        (270, 240),
        (305, 270),
        (255, 200),
        (280, 310),
        (250, 265),
        (305, 345),
        (235, 310),
        (260, 365),
        (225, 355),
    ][:count]


def _godown_positions(count: int) -> list[tuple[int, int]]:
    """(x, y) top-left corners for godown buildings along the SE/right riverbank."""
    return [
        (448, 255),
        (510, 318),
        (555, 362),
        (455, 228),
        (530, 285),
        (582, 345),
        (465, 375),
        (612, 358),
    ][:count]


def _ship_positions(count: int) -> list[tuple[int, int]]:
    """(cx, cy) anchor positions for ships in the harbour (y=398-460)."""
    return [(180, 420), (370, 445), (555, 418), (715, 448)][:count]


def _boat_positions(activity: RiverActivity) -> list[tuple[int, int]]:
    """(cx, cy) positions for small river boats along the diagonal river."""
    if activity == "quiet":
        return [(395, 255)]
    elif activity == "modest":
        return [(365, 205), (415, 278), (460, 340)]
    else:
        return [(352, 185), (378, 218), (410, 258), (440, 298), (468, 338), (515, 362)]


# --- Python-generated geographic base SVG -----------------------------------

def _build_base_svg(scene: SceneState) -> str:
    """
    Returns the opening <svg> tag plus all fixed geographic elements.
    Does NOT include </svg> — caller appends Claude's elements then closes it.

    Draw order (back to front):
      forest background → canopy depth masses → canopy lighter patches →
      clearing trapezoid → forest edge tree-line →
      river sandy banks → river water → river highlight →
      sea base → sea overlay → shoreline strip → shimmer lines
    """
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500" width="800" height="500">\n'

        # ── FOREST BACKGROUND (entire canvas, drawn first) ────────────────────
        '  <rect x="0" y="0" width="800" height="500" fill="#1E4812"/>\n'
        # Large dark canopy masses for depth (background)
        '  <ellipse cx="100"  cy="95"   rx="210" ry="130" fill="#122C08" opacity="0.80"/>\n'
        '  <ellipse cx="400"  cy="68"   rx="220" ry="110" fill="#122C08" opacity="0.75"/>\n'
        '  <ellipse cx="700"  cy="90"   rx="210" ry="125" fill="#122C08" opacity="0.80"/>\n'
        '  <ellipse cx="55"   cy="300"  rx="100" ry="225" fill="#122C08" opacity="0.70"/>\n'
        '  <ellipse cx="745"  cy="295"  rx="100" ry="225" fill="#122C08" opacity="0.70"/>\n'
        # Lighter sunlit canopy patches
        '  <ellipse cx="195"  cy="128"  rx="135" ry="78"  fill="#2A5A18" opacity="0.50"/>\n'
        '  <ellipse cx="605"  cy="120"  rx="130" ry="75"  fill="#2A5A18" opacity="0.50"/>\n'
        '  <ellipse cx="400"  cy="100"  rx="120" ry="68"  fill="#2A5A18" opacity="0.45"/>\n'
        '\n'

        # ── CLEARING / SETTLEMENT GROUND (trapezoidal, isometric depth) ───────
        # Trapezoid top y=155 x=230–570, bottom y=380 x=105–695
        '  <polygon points="230,155 570,155 695,380 105,380" fill="#C8B87A"/>\n'
        # Slight lighter centre band for visual interest
        '  <polygon points="375,155 415,155 530,380 270,380" fill="#D4C47E" opacity="0.28"/>\n'
        '\n'

        # ── FOREST EDGE — sides only (drawn before river) ─────────────────────
        # Left clearing edge (boundary: 230,155 → 105,380)
        '  <ellipse cx="192"  cy="215"  rx="48"  ry="24"  fill="#122C08" opacity="0.72"/>\n'
        '  <ellipse cx="157"  cy="278"  rx="44"  ry="22"  fill="#122C08" opacity="0.66"/>\n'
        '  <ellipse cx="121"  cy="342"  rx="40"  ry="20"  fill="#122C08" opacity="0.60"/>\n'
        # Right clearing edge (boundary: 570,155 → 695,380)
        '  <ellipse cx="608"  cy="215"  rx="48"  ry="24"  fill="#122C08" opacity="0.72"/>\n'
        '  <ellipse cx="643"  cy="278"  rx="44"  ry="22"  fill="#122C08" opacity="0.66"/>\n'
        '  <ellipse cx="679"  cy="342"  rx="40"  ry="20"  fill="#122C08" opacity="0.60"/>\n'
        '\n'

        # ── SINGAPORE RIVER (diagonal NW→SE through the clearing, blue water) ──
        # Centre: M 335,155  Q 362,210 385,255  Q 412,302 458,340  Q 512,366 568,378
        # Sandy outer banks (closed filled shape, ≈ ±20px perpendicular to river)
        '  <path d="M 322,170 Q 349,225 372,270 Q 399,317 445,355 Q 499,381 555,393\n'
        '           L 581,363\n'
        '           Q 525,351 471,325 Q 425,287 398,240 Q 375,195 348,140\n'
        '           Z"\n'
        '        fill="#B0A060"/>\n'
        # River water body (closed filled shape, ≈ ±12px)
        '  <path d="M 327,164 Q 354,219 377,264 Q 404,311 450,349 Q 504,375 560,387\n'
        '           L 576,369\n'
        '           Q 520,357 466,331 Q 420,293 393,246 Q 370,201 343,146\n'
        '           Z"\n'
        '        fill="#4A80AA"/>\n'
        # River surface highlight (lighter strip, ≈ ±5px)
        '  <path d="M 332,159 Q 359,214 382,259 Q 409,306 455,344 Q 509,370 565,382\n'
        '           L 571,374\n'
        '           Q 515,362 461,336 Q 415,298 388,251 Q 365,206 338,151\n'
        '           Z"\n'
        '        fill="#6AA0C8" opacity="0.50"/>\n'
        '\n'

        # ── FOREST EDGE — top (drawn AFTER river so trees mask the river head) ─
        # Top clearing edge (covers river path starts, making river vanish into forest)
        '  <ellipse cx="185"  cy="157"  rx="60"  ry="30"  fill="#122C08" opacity="0.82"/>\n'
        '  <ellipse cx="325"  cy="150"  rx="52"  ry="26"  fill="#122C08" opacity="0.82"/>\n'
        '  <ellipse cx="455"  cy="150"  rx="52"  ry="26"  fill="#122C08" opacity="0.82"/>\n'
        '  <ellipse cx="615"  cy="157"  rx="60"  ry="30"  fill="#122C08" opacity="0.82"/>\n'
        # River-mouth canopy cover — sits over the river top so it disappears into the forest
        '  <ellipse cx="338"  cy="147"  rx="42"  ry="22"  fill="#1A4510" opacity="0.80"/>\n'
        '\n'

        # ── SEA / MARINA BAY (y=385–500) ──────────────────────────────────────
        '  <rect x="0" y="385" width="800" height="115" fill="#1E4E6A"/>\n'
        '  <rect x="0" y="387" width="800" height="113" fill="#2A6888" opacity="0.75"/>\n'
        # Sandy shoreline strip (transition between clearing and sea)
        '  <polygon points="105,380 695,380 755,392 55,392" fill="#D4C07A" opacity="0.62"/>\n'
        # Sea shimmer lines
        '  <path d="M 18,415 Q 195,410 375,416 Q 555,422 735,413 Q 768,411 795,415"\n'
        '        stroke="#4090AA" stroke-width="1.6" fill="none" opacity="0.40"/>\n'
        '  <path d="M 10,445 Q 188,440 362,446 Q 532,452 708,443 Q 752,441 795,445"\n'
        '        stroke="#3888A0" stroke-width="1.3" fill="none" opacity="0.32"/>\n'
        '  <path d="M 22,475 Q 208,471 392,476 Q 572,481 752,473 Q 773,471 795,474"\n'
        '        stroke="#3280A0" stroke-width="1.1" fill="none" opacity="0.25"/>\n'
    )


# --- Claude prompt: settlement elements only --------------------------------

def _build_svg_prompt(scene: SceneState) -> str:
    kpos = _kampong_positions(scene.kampong_count)
    gpos = _godown_positions(scene.warehouse_count)
    spos = _ship_positions(scene.ships_in_harbour)
    bpos = _boat_positions(scene.river_activity)

    klines = "\n".join(
        f"  Cluster {i+1}: centre ({cx}, {cy})"
        for i, (cx, cy) in enumerate(kpos)
    ) or "  (none — draw nothing for this section)"

    glines = "\n".join(
        f"  Godown {i+1}: top-left ({lx}, {ty})"
        for i, (lx, ty) in enumerate(gpos)
    ) or "  (none — draw nothing for this section)"

    slines = "\n".join(
        f"  Ship {i+1}: centre ({cx}, {cy})"
        for i, (cx, cy) in enumerate(spos)
    ) or "  (none — draw nothing for this section)"

    blines = "\n".join(
        f"  Boat {i+1}: centre ({cx}, {cy})"
        for i, (cx, cy) in enumerate(bpos)
    )

    player_section = ""
    if scene.player_buildings:
        blist = "\n".join(f"  - {b}" for b in scene.player_buildings)
        player_section = f"""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PLAYER-BUILT STRUCTURES (place in the clearing zone y=155-380, away from the river):
{blist}
  For each: rect ~60×35px, fill="#E0C080", with a small cross or tower detail on top.
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"""

    return f"""Generate SVG shapes to add to an aerial map of Singapore, 1819.
Output ONLY raw SVG elements — no <svg> wrapper, no DOCTYPE, no XML comments, no text labels.

EXISTING BASE LAYER (do not redraw these):
  Canvas 800×500. Isometric-style view from the northeast.
  Forest: dark green, surrounds the clearing on all sides.
  Clearing (settlement zone): trapezoidal.
    Top y=155, x=310–490. Bottom y=380, x=195–605.
  Singapore River: diagonal blue channel, NW→SE through the clearing.
    Centre starts ~(335,155), ends ~(568,378).
    At a given y, river centre x ≈ 335 + (y−155) × 1.0
    NW bank (kampong side, left of river): centre x − 12
    SE bank (godown side, right of river): centre x + 12
  Sea: y=385–500 (full width, blue).

USE ONLY these SVG elements: rect, ellipse, line, polygon. No other elements.
Follow each template exactly, substituting only the given coordinate values.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. KAMPONG HUT CLUSTERS — NW riverbank, left of river (x≈270–310):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{klines}

For each cluster at (cx, cy), copy this template substituting [cx] and [cy]:
  <rect x="[cx-22]" y="[cy-8]"  width="13" height="10" fill="#D4A96A"/>
  <polygon points="[cx-22],[cy-8] [cx-9],[cy-8] [cx-15],[cy-14]" fill="#7B3F00"/>
  <rect x="[cx-6]"  y="[cy-12]" width="15" height="11" fill="#D4A96A"/>
  <polygon points="[cx-6],[cy-12] [cx+9],[cy-12] [cx+1],[cy-19]" fill="#7B3F00"/>
  <rect x="[cx+12]" y="[cy-7]"  width="12" height="10" fill="#D4A96A"/>
  <polygon points="[cx+12],[cy-7] [cx+24],[cy-7] [cx+18],[cy-13]" fill="#7B3F00"/>
  <rect x="[cx-2]"  y="[cy+2]"  width="14" height="10" fill="#D4A96A"/>
  <polygon points="[cx-2],[cy+2] [cx+12],[cy+2] [cx+5],[cy-4]" fill="#7B3F00"/>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
2. WAREHOUSE / GODOWN BUILDINGS — SE riverbank, right of river (x≈448–560):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{glines}

For each godown at top-left ([lx], [ty]):
  <rect x="[lx]" y="[ty]" width="44" height="20" fill="#E8D090"/>
  <rect x="[lx]" y="[ty]" width="44" height="8"  fill="#8B4500"/>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
3. SHIPS AT ANCHOR — harbour (y=390-470):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{slines}

For each ship at centre ([cx], [cy]) — same trapezoid hull as river boats:
  <polygon points="[cx-12],[cy-4] [cx+12],[cy-4] [cx+7],[cy+4] [cx-7],[cy+4]" fill="#3A2808"/>
  <polygon points="[cx-9],[cy-4]  [cx+9],[cy-4]  [cx+5],[cy+2] [cx-5],[cy+2]"  fill="#5A4020" opacity="0.7"/>

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
4. RIVER BOATS — on the river (blue water area):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{blines}

For each boat at ([cx], [cy]) — trapezoid hull, wider at top (bow) than bottom (stern):
  <polygon points="[cx-12],[cy-4] [cx+12],[cy-4] [cx+7],[cy+4] [cx-7],[cy+4]" fill="#3A2808"/>
  <polygon points="[cx-9],[cy-4]  [cx+9],[cy-4]  [cx+5],[cy+2] [cx-5],[cy+2]"  fill="#5A4020" opacity="0.7"/>
{player_section}
Output only the SVG elements. No wrappers. No text. No explanations."""


def generate_scene_svg(scene: SceneState, api_key: str) -> str | None:
    if _anthropic is None:
        return None
    try:
        client = _anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=SCENE_MODEL,
            max_tokens=4000,
            messages=[{"role": "user", "content": _build_svg_prompt(scene)}],
        )
        if not response.content:
            return None
        elements = response.content[0].text.strip()

        # Strip any stray markdown fences
        if "```" in elements:
            lines = [ln for ln in elements.split("\n") if not ln.strip().startswith("```")]
            elements = "\n".join(lines).strip()

        # Assemble: Python base + Claude settlement elements + animation hook + close
        base = _build_base_svg(scene)
        return (
            base
            + "\n  <!-- Settlement elements (AI-generated) -->\n  "
            + elements
            + '\n  <g id="townspeople_layer"></g>\n</svg>'
        )
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Layer 3: Caching
# --------------------------------------------------------------------------- #

def _scene_cache_key(scene: SceneState) -> tuple:
    return (
        scene.phase,
        scene.density_bucket,
        scene.fort_visible,
        scene.kampong_count,
        scene.warehouse_count,
        scene.ships_in_harbour,
        scene.river_activity,
        scene.player_buildings,
    )


# --------------------------------------------------------------------------- #
# Layer 4: Animation (HTML5 Canvas overlay)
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


def _render_animated_widget(svg: str, scene: SceneState) -> None:
    n_walkers = scene.townspeople_count

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ margin: 0; padding: 0; background: transparent; overflow: hidden; display: flex; justify-content: center; }}
  #widget {{ position: relative; width: 800px; height: 500px; }}
  #svg-bg {{ position: absolute; top: 0; left: 0; width: 800px; height: 500px; }}
  #svg-bg svg {{ width: 800px; height: 500px; }}
  #anim-canvas {{ position: absolute; top: 0; left: 0; pointer-events: none; }}
  #phase-label {{
    position: absolute; bottom: 8px; left: 10px;
    font-family: Georgia, serif; font-size: 12px;
    color: rgba(255,255,255,0.88);
    background: rgba(0,0,0,0.48);
    padding: 3px 8px; border-radius: 3px;
    pointer-events: none;
  }}
</style>
</head>
<body>
<div id="widget">
  <div id="svg-bg">{svg}</div>
  <canvas id="anim-canvas" width="800" height="500"></canvas>
  <div id="phase-label">Singapore, {_turn_to_year(scene.turn)}</div>
</div>
<script>
(function() {{
  var NUM_WALKERS = {n_walkers};
  var CW = 800, CH = 500;

  // Walkable zones aligned to the isometric trapezoidal clearing layout
  var ZONES = [
    {{ x: 220, y: 192, w: 108, h: 158 }},  // NW riverbank (kampong area)
    {{ x: 455, y: 250, w: 112, h: 120 }},  // SE riverbank (godown area)
    {{ x: 215, y: 358, w: 335, h: 26  }},  // lower clearing near river mouth
    {{ x: 105, y: 398, w: 590, h: 60  }},  // harbour / sea
  ];

  var EARTH_TONES = ['#8B4513','#D2691E','#A0522D','#CD853F','#6B4226','#C4A35A'];

  function randZone() {{
    return ZONES[Math.floor(Math.random() * ZONES.length)];
  }}

  var walkers = [];
  for (var i = 0; i < NUM_WALKERS; i++) {{
    var z = randZone();
    walkers.push({{
      x:  z.x + Math.random() * z.w,
      y:  z.y + Math.random() * z.h,
      vx: (Math.random() - 0.5) * 0.5,
      vy: (Math.random() - 0.5) * 0.35,
      zone: z,
      color: EARTH_TONES[Math.floor(Math.random() * EARTH_TONES.length)],
      size: 2.0 + Math.random() * 1.4,
    }});
  }}

  var canvas = document.getElementById('anim-canvas');
  var ctx = canvas.getContext('2d');

  function step() {{
    ctx.clearRect(0, 0, CW, CH);
    for (var i = 0; i < walkers.length; i++) {{
      var w = walkers[i];
      w.x += w.vx;
      w.y += w.vy;

      if (w.x < w.zone.x || w.x > w.zone.x + w.zone.w) w.vx *= -1;
      if (w.y < w.zone.y || w.y > w.zone.y + w.zone.h) w.vy *= -1;

      if (Math.random() < 0.004) {{
        w.vx = (Math.random() - 0.5) * 0.5;
        w.vy = (Math.random() - 0.5) * 0.35;
      }}

      ctx.beginPath();
      ctx.arc(w.x, w.y, w.size, 0, Math.PI * 2);
      ctx.fillStyle = w.color;
      ctx.fill();
    }}
    requestAnimationFrame(step);
  }}

  requestAnimationFrame(step);
}})();
</script>
</body>
</html>"""

    st.components.v1.html(html, height=525, scrolling=False)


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
# Layer 5: Integration entry point
# --------------------------------------------------------------------------- #

def render_settlement_widget() -> None:
    """Called from app.py main(). Manages cache and delegates to renderer."""
    stats = st.session_state.get("stats", {})
    turn = st.session_state.get("turn", 0)
    player_buildings = st.session_state.get("player_buildings", [])

    scene = scene_state_from_game(stats, turn, player_buildings)
    new_key = _scene_cache_key(scene)
    cached_key = st.session_state.get("scene_svg_key")

    if new_key != cached_key:
        st.session_state.scene_svg = None
        st.session_state.scene_svg_key = None

    svg = st.session_state.get("scene_svg")

    if svg is None:
        api_key = _resolve_api_key()
        if api_key:
            with st.spinner("Sketching the settlement..."):
                svg = generate_scene_svg(scene, api_key)
            if svg:
                st.session_state.scene_svg = svg
                st.session_state.scene_svg_key = new_key

    if svg:
        _render_animated_widget(svg, scene)
    else:
        _render_placeholder(scene)


def _resolve_api_key() -> str | None:
    import os
    try:
        with open("api_key.txt") as f:
            key = f.read().strip()
            if key:
                return key
    except OSError:
        pass
    try:
        key = st.secrets.get("ANTHROPIC_API_KEY", "")
        if key:
            return key
    except Exception:
        pass
    return os.environ.get("ANTHROPIC_API_KEY") or None
