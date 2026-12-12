# Options Backtest (Streamlit)

Paper-trader sarkhi logic vaparun options strategies chi backtest. Indicators, Chartink-style formula,
multi-timeframe (`tf("5min", ...)`), option selling structures, time-based entries, PDF report.

## Files

| File | Kaam |
|---|---|
| `app.py` | Streamlit UI |
| `backtest_core.py` | Backtest engine (UI-free) |
| `paper_trader.py` | Indicators, formula engine, presets, structures, expiry logic |
| `pdf_report.py` | PDF report builder (reportlab) |
| `requirements.txt` | Python dependencies |
| `.streamlit/config.toml` | Dark theme |
| `.gitignore` | Secrets ani local files GitHub var jat nahit |

## Local madhe chalvaa

```
pip install -r requirements.txt
streamlit run app.py
```

Token sathi `.streamlit/secrets.toml` file banva (ha file GitHub var jat nahi):

```
UPSTOX_TOKEN = "tumcha_token_ithe"
```

## GitHub var upload

1. GitHub var nava repository banva (udaharan `options-backtest`), **Public** kiva **Private**.
2. Repository ughada, **Add file → Upload files**, ya folder madhle sagle files drag-drop kara.
   (`.streamlit/` folder pan upload kara. `secrets.toml` upload karu naka.)
3. **Commit changes** daba.

## Streamlit Cloud var deploy

1. https://share.streamlit.io var GitHub ne login kara.
2. **New app** → repository nivda → Branch `main` → Main file path `app.py`.
3. **Advanced settings → Secrets** madhe:
   ```
   UPSTOX_TOKEN = "tumcha_token_ithe"
   ```
4. **Deploy** daba.

## Lakshat theva

- Upstox token roj expire hoto. Roj nava token sidebar madhe takaa kiva Secrets madhe update kara.
- Streamlit Cloud var backtest chalel. Live paper trading (24x7 loop) ithe chalat nahi; te laptop kiva VPS var ch chalvaa.
- Badi date range (udaharan 1 varsha) + jast structures = vel jasta lagto.
