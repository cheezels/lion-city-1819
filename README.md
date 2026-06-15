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

Get a **free** Gemini API key (no card needed) at
[aistudio.google.com/apikey](https://aistudio.google.com/apikey), then:

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="AIza..."   # or set it in .streamlit/secrets.toml / the GEMINI_API_KEY constant
streamlit run app.py
```

The free tier (Flash models) allows roughly 1,500 requests/day and ~10/min —
plenty for solo play. If you hit a 429, just wait a minute. Swap the model via
the `MODEL` constant in `app.py`.

## How it works

- **Engine:** Google Gemini (free-tier Flash) using native **structured JSON
  output** (`response_schema`), guaranteeing valid data every turn (narrative,
  3 choices, stat deltas, log summary).
- **State:** held in `st.session_state` — stats, turn counter, narrative, choices,
  and an event chronicle (shown in an inline "Chronicle" expander).
- **Turns:** click an AI-generated choice *or* type a free-form order. Stat
  deltas are clamped to 0–100; lose conditions are checked after each turn.

Swap the model with the `MODEL` constant at the top of `app.py`.
