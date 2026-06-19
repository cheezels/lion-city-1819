# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Lion City 1819** — an AI-driven text survival game. The player is Sir Stamford Raffles founding colonial Singapore (Jan 1819 onward). Each turn advances **two months**; Anthropic's Claude acts as the simulation engine, returning structured JSON (narrative, log summary, stat deltas, 3 choices, pending events, character updates) every turn.

## Run / develop

```bash
pip install -r requirements.txt
echo "sk-ant-..." > api_key.txt   # or .streamlit/secrets.toml, or export ANTHROPIC_API_KEY
streamlit run app.py
```

Key resolution order (`resolve_api_key` in `game_utils.py`): `api_key.txt` → `st.secrets` → env var. There is no build step, linter config, or test suite.

The API key lives in `api_key.txt` (plain text, just the key) next to `app.py`. This file is git-ignored via `.gitignore` and must never be committed. If missing, set `ANTHROPIC_API_KEY` in the environment or `.streamlit/secrets.toml` instead.

Swap the LLM via the `MODEL` constant in `game_config.py`; the default is `claude-sonnet-4-6`. A `429` is a rate limit — wait a moment and retry, not a bug.

## Architecture

The codebase is split into domain layers. Dependencies flow strictly downward — no circular imports (the one exception is `game_state.take_turn` lazy-importing `ai_engine` inside the function body to break the cycle).

```
app.py               # ~15 lines — entry point: import ui; ui.main()
game_config.py       # All constants, SYSTEM_PROMPT, RESPONSE_SCHEMA. Zero game imports.
game_utils.py        # resolve_api_key, clamp, period_label. Pure helpers.
game_state.py        # GameState dataclass, take_turn, apply_result, init_state, save/load.
ai_engine.py         # Claude API calls. Receives/returns GameState. Never touches st.session_state.
ui.py                # All render_* functions and main(). Reads session_state; mutations via game_state.
settlement_visual.py # Isometric SVG map widget. Optional import; app degrades gracefully if missing.
```

### Turn loop

```
ui.render_play_area (button click)
  → st.spinner → game_state.take_turn(action)
      → GameState.from_session()
      → ai_engine.call_engine(action, state)   # talks to Claude, returns (result_dict, state)
          state.messages updated, state.error set on failure
      → game_state.apply_result(result, state)  # applies game rules, returns updated state
          clamps deltas, updates pending_events, character_dispositions, turn, log, checks game_over
      → state.to_session()
  → st.rerun() → ui.main() re-renders
```

### GameState dataclass (`game_state.py`)

The single typed view of all mutable game state. `from_session()` reads `st.session_state`; `to_session()` writes it back. Fields: `stats`, `deltas`, `turn`, `log`, `narrative`, `last_narrative`, `choices`, `messages`, `pending_events`, `character_dispositions`, `game_over`, `game_over_msg`, `game_won`, `error`, `annual_summary`, `awaiting_annual_summary`, `scene_svg`, `scene_svg_key`, `player_buildings`.

`game_state.py` and `ui.py` are the only modules that access `st.session_state`.

### ai_engine.py contract

`call_engine(action, state) -> (result_dict | None, state)` — the returned `state` has only `messages` and `error` updated; all game-rule mutations are applied by `apply_result`. The raw `result_dict` contains `stat_changes`, `narrative`, `choices`, `new_pending_events`, `character_updates` exactly as Claude emitted them (after validation).

Robustness is layered: `RESPONSE_SCHEMA` constrains generation, `_response_text` drops truncated/refused replies, `_parse_json` tolerates stray markdown fences, `_validate` enforces the UI contract (non-empty narrative, integer deltas, exactly 3 choices).

## The cross-cutting rule: game systems span three layers

A "stat" or game mechanic is **not** one variable — it is threaded through the **UI**, **backend logic**, and the **AI prompt/schema**. All three layers live in a single file: **`game_config.py`**. Adding or changing a stat only requires editing that one file; every other module iterates `METRICS` generically.

A stat (e.g. `treasury`) must appear in all of these constants in `game_config.py`:

- `METRICS` — display label and column order
- `STARTING_STATS` — initial value
- `METRIC_HIGHER_IS_BETTER` — drives bar color and delta-arrow polarity
- `WARN_METRICS` — which stats show a "Critically low / Dangerously high" caption
- `METRIC_HELP` — tooltip text
- `LOSE_CONDITIONS` — if the stat has a lose condition
- `RESPONSE_SCHEMA.stat_changes.properties` **and** `required` — or Claude won't reliably emit it
- `SYSTEM_PROMPT` — describes the stat's meaning, 0–100 bounds, and expected delta magnitude

`apply_result` and `_validate` iterate `METRICS`, so they generalize automatically. `render_metrics` similarly picks up `METRICS` additions without edits.

Time/labeling: turn length is `MONTHS_PER_TURN` (`game_config.py`); `period_label` in `game_utils.py` derives the human date span used in both the UI and the prompt — changing turn length means re-checking the prompt's "TWO months" wording.

## Additional systems

### Characters & NPC dispositions
`CHARACTERS` (`game_config.py`) defines the five recurring NPCs, each anchored to a stat. Each NPC has a disposition score (-100 hostile → +100 allied) in `GameState.character_dispositions`. The AI returns `character_updates` (delta per NPC, ±30) in `RESPONSE_SCHEMA`; `apply_result` clamps these to -100..+100. `build_metric_help` in `ui.py` appends disposition scores to stat tooltips. `_character_dispositions_block(state)` in `ai_engine.py` formats them for the AI prompt each turn.

### Pending events (deferred consequences)
`GameState.pending_events` holds a queue (capped at 10) of `{description, due_turn}` objects. When `due_turn <= current_turn`, `_due_events_block(state)` in `ai_engine.py` injects them into the prompt as "EVENTS NOW ARRIVING". `apply_result` converts `turns_until_due` to absolute `due_turn` values and purges fired ones.

### Conversation history & Year-in-Review
`ai_engine.call_engine` maintains `GameState.messages` as a full multi-turn history sent to Claude each call. Every `ANNUAL_SUMMARY_TURNS` (6) turns, `generate_annual_summary(state)` asks Claude to write a Year-in-Review narrative, then `compress_messages(state, summary)` replaces the last N turn-pairs with a single compressed summary message to prevent unbounded context growth.

### Save / Load
`encode_save(state)` / `decode_save(text)` in `game_state.py` serialize `_SAVE_KEYS` to a base64 JSON string prefixed `LC1819:`. `restore_from_save(payload)` applies the payload to `st.session_state` and resets `messages` to `[]` so the next turn re-seeds from the save state via `build_prompt`.

### Settlement visual widget
`settlement_visual.py` renders an isometric SVG map of Singapore that evolves with `settlement_progress`. `SceneState` (a frozen dataclass) is derived from game stats each turn and used as a cache key — the SVG is regenerated only when the key changes. The base geography is built in Python by `_build_base_svg()`; Claude adds settlement elements via `generate_scene_svg()` using `claude-sonnet-4-6` (`SCENE_MODEL`). `render_settlement_widget()` is the entry point called from `ui.main()`. It uses `resolve_api_key` from `game_utils.py`.

### Dev cheat
Entering `raffles win test` as a free-form action calls `_dev_win()` in `game_state.py`, which forces stats to the win condition without an API call.
