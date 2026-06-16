# 🦁 Lion City 1819

An AI-driven, text-based historical survival simulator. You play **Sir Stamford
Raffles**, founding the British East India Company settlement at **Singapore**
from January 1819. Each decision advances time by **one month**. Survive the
Dutch, keep the EIC's funding, hold the goodwill of the Malay chiefs — and grow
the settlement.

Inspired by *History Simulator: Chongzhen*.

## Metrics (all bounded 0–100)

| Metric | Lose condition |
|---|---|
| Treasury (EIC Funds) | hits **0** → funding pulled |
| Dutch Hostility | hits **100** → blockade / invasion |
| Local Goodwill (Malay Chiefs) | hits **0** → local uprising |
| Settlement Progress | survival/growth score (no lose condition) |

## Setup

Get an Anthropic API key at
[console.anthropic.com](https://console.anthropic.com/), then:

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."   # or set it in .streamlit/secrets.toml / api_key.txt
streamlit run app.py
```

If you hit a 429, that's a rate limit — the SDK retries with backoff, so just
wait a moment. Swap the model (default `claude-opus-4-8`) via the `MODEL`
constant in `app.py`.

## How it works

- **Engine:** Anthropic's Claude (`claude-opus-4-8`) using native **structured
  JSON output** (`output_config.format` with a JSON schema), guaranteeing valid
  data every turn (narrative, 3 choices, stat deltas, log summary).
- **State:** held in `st.session_state` — stats, turn counter, narrative, choices,
  and an event chronicle (shown in an inline "Chronicle" expander).
- **Turns:** click an AI-generated choice *or* type a free-form order. Stat
  deltas are clamped to 0–100; lose conditions are checked after each turn.

Swap the model with the `MODEL` constant at the top of `app.py`.
