# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**Lion City 1819** — a single-file, AI-driven text survival game. The player is Sir Stamford Raffles founding colonial Singapore (Jan 1819 onward). Each turn advances **four months**; Anthropic's Claude acts as the simulation engine, returning structured JSON (narrative, log summary, stat deltas, 3 choices) every turn.

## Run / develop

```bash
pip install -r requirements.txt
echo "sk-ant-..." > api_key.txt   # or .streamlit/secrets.toml, or export ANTHROPIC_API_KEY
streamlit run app.py
```

Key resolution order (`get_api_key`): `api_key.txt` file (path in the `API_KEY_FILE` constant, `app.py:36`) → `st.secrets` → env var. There is no build step, linter config, or test suite.

The API key lives in `api_key.txt` (plain text, just the key) next to `app.py`. This file is git-ignored via `.gitignore` and must never be committed — there is no key hardcoded in source. If `api_key.txt` is missing, set `ANTHROPIC_API_KEY` in the environment or `.streamlit/secrets.toml` instead.

Swap the LLM via the `MODEL` constant (`app.py:40`); the default is `claude-opus-4-8`. A `429` is a rate limit (the Anthropic SDK already retries with backoff) — wait a moment and retry, not a bug.

## Architecture

Everything lives in `app.py`. The turn loop:

`render_play_area` (choice button / free-form input) → `take_turn` → `call_engine` (Claude `messages.create` with `SYSTEM_PROMPT` + `RESPONSE_SCHEMA` via `output_config.format`) → `_response_text` → `_parse_json` → `_validate` → `apply_result` (clamp deltas to 0–100, record actual post-clamp movement into `st.session_state.deltas`, append to chronicle log, `check_game_over`) → Streamlit reruns → `render_metrics`.

All state is `st.session_state` (no DB/persistence): `stats`, `deltas` (last turn's visible change), `turn`, `log`, `narrative`, `last_narrative` (trimmed, fed back as context), `choices`, `game_over`. A new game is `init_state` after deleting all session keys.

Robustness is layered because LLM output is untrusted: structured-output `RESPONSE_SCHEMA` constrains generation, `_response_text` drops `max_tokens`-truncated and `refusal` replies, `_parse_json` tolerates stray markdown fences, and `_validate` enforces the UI's contract (non-empty narrative, integer delta per metric, exactly 3 choices) or returns `None`.

## The cross-cutting rule: game systems span three layers

A "stat" or game mechanic is **not** one variable — it is threaded through the **UI**, **backend logic**, and the **AI prompt/schema**. Changing or adding a game feature requires keeping all three in sync, or the AI will emit data the backend ignores, or the UI will misrender it. When you touch a game system, audit every site below.

A stat (e.g. `treasury`) is defined across these places — all keyed by the same metric string:

- **UI layer**
  - `METRICS` (`app.py:46`) — display label *and* column order.
  - `METRIC_HIGHER_IS_BETTER` (`app.py:62`) — drives bar color (green=good→red=bad from the player's view) and the `st.metric` delta-arrow polarity. Dutch Hostility is inverted (low is good).
  - `WARN_METRICS` (`app.py:70`) — which stats show a "Critically low / Dangerously high" caption.
  - `render_metrics` reads these; it does not hardcode metric names, so it picks up `METRICS` additions automatically.
- **Backend logic**
  - `STARTING_STATS` (`app.py:53`) — initial value (must include every metric in `METRICS`).
  - `LOSE_CONDITIONS` (`app.py:80`) — `(metric, op, threshold, message)`; checked by `check_game_over`. Note the data uses `"<="` but the README/intent for `dutch_hostility` is "hits 100" — verify direction when editing.
  - `apply_result` / `_validate` iterate `METRICS`, so they generalize without edits.
- **AI prompt + schema** (the engine must *know* about the stat and be *allowed* to return it)
  - `RESPONSE_SCHEMA.stat_changes` (`app.py:228`) — add the key to `properties` **and** `required`, or Claude won't reliably emit it. Anthropic structured outputs require `additionalProperties: false` on every object, so a new key must be declared, not just expected.
  - `SYSTEM_PROMPT` (`app.py:150`) — describes the stat's meaning, 0–100 bounds, lose conditions, and the expected delta magnitude (currently ±40/turn because a turn is four months). The prompt and schema are the contract; an undocumented stat gets ignored or hallucinated.
  - `build_prompt` (`app.py:315`) — sends current stat values to the model each turn; add new stats here so the AI sees them.

Time/labeling: turn length is `MONTHS_PER_TURN` (`app.py:73`); `period_label` derives the human date span and is referenced in both the UI and the prompt — changing turn length means re-checking the prompt's "FOUR months" wording.
