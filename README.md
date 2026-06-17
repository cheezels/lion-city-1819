# 🦁 Lion City 1819

An AI-driven, text-based historical survival simulator. You play **Sir Stamford
Raffles**, founding the British East India Company settlement at **Singapore**
from January 1819. Each decision advances time by **two months**. Survive the
Dutch, keep the EIC's funding, hold the goodwill of the Malay chiefs — and grow
the settlement.

Inspired by *History Simulator: Chongzhen*.

## Metrics (all bounded 0–100)

| Metric | Lose / win condition |
|---|---|
| Treasury (EIC Funds) | hits **0** → funding pulled |
| Dutch Hostility | hits **100** → blockade / invasion |
| Local Goodwill (Malay Chiefs) | hits **0** → local uprising |
| Settlement Progress | reach **90** (with treasury > 20, hostility < 80, goodwill > 20) → **win** |

## Setup

Get an Anthropic API key at
[console.anthropic.com](https://console.anthropic.com/), then:

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."   # or set it in .streamlit/secrets.toml / api_key.txt
streamlit run app.py
```

If you hit a 429, that's a rate limit — the SDK retries with backoff, so just
wait a moment. Swap the model (default `claude-sonnet-4-6`) via the `MODEL`
constant in `app.py`.

## How it works

- **Engine:** Anthropic's Claude (`claude-sonnet-4-6`) using native **structured
  JSON output** (`output_config.format` with a JSON schema), guaranteeing valid
  data every turn (narrative, 3 choices, stat deltas, log summary).
- **State:** held in `st.session_state` — stats, turn counter, narrative, choices,
  an event chronicle, NPC dispositions, and a deferred pending-events queue.
- **Characters:** five recurring NPCs (Sultan Hussein, Temenggong, Bugis traders,
  Chinese traders, the Dutch) each with a tracked disposition score (-100 to +100).
- **Turns:** click an AI-generated choice *or* type a free-form order. Stat
  deltas are clamped to 0–100; lose conditions are checked after each turn.
- **Save / Load:** the full game state serialises to a base64 string you can copy
  and paste back to resume later.
