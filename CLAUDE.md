# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Lion City 1819** — a single-file, AI-driven text survival game. The player is Sir Stamford Raffles founding colonial Singapore (Jan 1819 onward). Each turn advances **two months**; Anthropic's Claude acts as the simulation engine, returning structured JSON (narrative, log summary, stat deltas, 3 choices, pending events, character updates) every turn.

## Run / develop

```bash
pip install -r requirements.txt
echo "sk-ant-..." > api_key.txt   # or .streamlit/secrets.toml, or export ANTHROPIC_API_KEY
streamlit run app.py
```

Key resolution order (`get_api_key`): `api_key.txt` file (path in the `API_KEY_FILE` constant, `app.py:43`) → `st.secrets` → env var. There is no build step, linter config, or test suite.

The API key lives in `api_key.txt` (plain text, just the key) next to `app.py`. This file is git-ignored via `.gitignore` and must never be committed — there is no key hardcoded in source. If `api_key.txt` is missing, set `ANTHROPIC_API_KEY` in the environment or `.streamlit/secrets.toml` instead.

Swap the LLM via the `MODEL` constant (`app.py:44`); the default is `claude-sonnet-4-6`. A `429` is a rate limit — wait a moment and retry, not a bug.

## Architecture

The game is split across two files: `app.py` (all game logic and UI) and `settlement_visual.py` (the AI-generated settlement map widget, imported optionally — app.py degrades gracefully if the import fails). The turn loop:

`render_play_area` (choice button / free-form input) → `take_turn` → `call_engine` (Claude `messages.create` with `SYSTEM_PROMPT` + `RESPONSE_SCHEMA` via `output_config.format`, maintaining conversation history in `st.session_state.messages`) → `_response_text` → `_parse_json` → `_validate` → `apply_result` (clamp deltas to 0–100, record actual post-clamp movement into `st.session_state.deltas`, update character dispositions and pending events, append to chronicle log, `check_game_over`) → Streamlit reruns → `render_metrics`.

All state is `st.session_state` (no DB/persistence): `stats`, `deltas` (last turn's visible change), `turn`, `log`, `narrative`, `last_narrative` (trimmed, fed back as context), `choices`, `messages` (full conversation history for multi-turn context), `pending_events` (deferred consequence queue), `character_dispositions` (NPC relationship scores), `game_over`, `game_over_msg`, `game_won`, `annual_summary`, `awaiting_annual_summary`, `scene_svg` / `scene_svg_key` (cached settlement SVG and its cache key), `player_buildings` (list of player-commissioned structures shown in the visual). A new game is `init_state` after deleting all session keys.

Robustness is layered because LLM output is untrusted: structured-output `RESPONSE_SCHEMA` constrains generation, `_response_text` drops `max_tokens`-truncated and `refusal` replies, `_parse_json` tolerates stray markdown fences, and `_validate` enforces the UI's contract (non-empty narrative, integer delta per metric, exactly 3 choices) or returns `None`.

## The cross-cutting rule: game systems span three layers

A "stat" or game mechanic is **not** one variable — it is threaded through the **UI**, **backend logic**, and the **AI prompt/schema**. Changing or adding a game feature requires keeping all three in sync, or the AI will emit data the backend ignores, or the UI will misrender it. When you touch a game system, audit every site below.

A stat (e.g. `treasury`) is defined across these places — all keyed by the same metric string:

- **UI layer**
  - `METRICS` (`app.py:55`) — display label *and* column order.
  - `METRIC_HIGHER_IS_BETTER` (`app.py:71`) — drives bar color (green=good→red=bad from the player's view) and the `st.metric` delta-arrow polarity. Dutch Hostility is inverted (low is good).
  - `WARN_METRICS` (`app.py:79`) — which stats show a "Critically low / Dangerously high" caption.
  - `METRIC_HELP` (`app.py:82`) — tooltip text shown in the `?` icon; also appends current character disposition scores for stats linked to NPCs.
  - `render_metrics` reads these; it does not hardcode metric names, so it picks up `METRICS` additions automatically.
- **Backend logic**
  - `STARTING_STATS` (`app.py:62`) — initial value (must include every metric in `METRICS`).
  - `MAX_DELTA` (`app.py:52`) — hard cap (±20) applied in `apply_result` before clamping; prevents a misbehaving reply from nuking a stat in one turn.
  - `LOSE_CONDITIONS` (`app.py:155`) — `(metric, op, threshold, message)`; checked by `check_game_over`.
  - `WIN_MESSAGE` / win condition (`app.py:168`) — triggers when `settlement_progress >= 90` with `treasury > 20`, `dutch_hostility < 80`, `local_goodwill > 20`.
  - `apply_result` / `_validate` iterate `METRICS`, so they generalize without edits.
- **AI prompt + schema** (the engine must *know* about the stat and be *allowed* to return it)
  - `RESPONSE_SCHEMA.stat_changes` (`app.py:329`) — add the key to `properties` **and** `required`, or Claude won't reliably emit it. Anthropic structured outputs require `additionalProperties: false` on every object, so a new key must be declared, not just expected.
  - `SYSTEM_PROMPT` (`app.py:179`) — describes the stat's meaning, 0–100 bounds, lose conditions, and the expected delta magnitude (currently ±20/turn because a turn is two months). The prompt and schema are the contract; an undocumented stat gets ignored or hallucinated.
  - `build_prompt` (`app.py:464`) — sends current stat values to the model each turn; add new stats here so the AI sees them.

Time/labeling: turn length is `MONTHS_PER_TURN` (`app.py:146`); `period_label` derives the human date span and is referenced in both the UI and the prompt — changing turn length means re-checking the prompt's "TWO months" wording.

## Additional systems

### Characters & NPC dispositions
`CHARACTERS` (`app.py:112`) defines the five recurring NPCs, each anchored to a stat. Each NPC has a disposition score (-100 hostile → +100 allied) tracked in `st.session_state.character_dispositions`. The AI returns `character_updates` (delta per NPC, range ±30) in `RESPONSE_SCHEMA`; `apply_result` clamps these to -100..+100. `build_metric_help` appends disposition scores to stat tooltips. The `_character_dispositions_block()` helper formats them for the AI prompt each turn.

### Pending events (deferred consequences)
`st.session_state.pending_events` holds a queue (capped at 10) of `{description, due_turn}` objects. When `due_turn <= current_turn`, `_due_events_block()` injects them into the prompt as "EVENTS NOW ARRIVING". The AI registers new deferred consequences in `new_pending_events` (each with a `turns_until_due`); `apply_result` converts those to absolute `due_turn` values and purges fired ones.

### Conversation history & Year-in-Review
`call_engine` maintains `st.session_state.messages` as a full multi-turn history sent to Claude each call. Every `ANNUAL_SUMMARY_TURNS` (6) turns, `generate_annual_summary()` asks Claude to write a Year-in-Review narrative, then `_compress_messages()` replaces the last N turn-pairs with a single compressed summary message to prevent unbounded context growth.

### Save / Load
`encode_save()` / `decode_save()` serialize `_SAVE_KEYS` to a base64 JSON string prefixed `LC1819:`. On load, `st.session_state.messages` is reset to `[]` so the next turn re-seeds from the save state via `build_prompt`.

### Settlement visual widget
`settlement_visual.py` renders an isometric SVG map of Singapore that evolves with `settlement_progress`. `SceneState` (a frozen dataclass) is derived from game stats each turn and used as a cache key — the SVG is regenerated only when the key changes. The base geography (forest, clearing, river, sea) is built in Python by `_build_base_svg()`; Claude adds settlement elements (kampongs, godowns, ships, river boats) via `generate_scene_svg()` using `claude-sonnet-4-6` (`SCENE_MODEL`). The assembled SVG is stored in `st.session_state.scene_svg`. `render_settlement_widget()` is the entry point called from `app.py main()`.

### Dev cheat
Entering `raffles win test` as a free-form action calls `_dev_win()`, which forces stats to the win condition without an API call.
