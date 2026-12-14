"""
Backtest engine - UI-free (Streamlit ani reeusable).
Paper trader (paper_trader.py) sarkhach indicators, formula, structures, expiry,
SL / Target / Trail, charges.
"""

import ast
import urllib.parse
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests

import paper_trader as pt

_CACHE = {}


# =====================================================================
# 1. Presets (old + multi-timeframe)
# =====================================================================

MY_PRESETS = {
    "ORB 15m + 5m close confirm": (
        'crossover(tf("5min", close), orb_h())',
        'crossunder(tf("5min", close), orb_l())'),
    "ORB 15m + 5m close + VWAP": (
        'crossover(tf("5min", close), orb_h()) and close > vwap()',
        'crossunder(tf("5min", close), orb_l()) and close < vwap()'),
    "15m EMA trend + 1m EMA pullback": (
        'tf("15min", ema(close,9)) > tf("15min", ema(close,21)) and crossover(close, ema(close,9))',
        'tf("15min", ema(close,9)) < tf("15min", ema(close,21)) and crossunder(close, ema(close,9))'),
}
ALL_PRESETS = {**pt.PRESETS, **MY_PRESETS}


# =====================================================================
# 2. Structures (old + option selling)
#    builder(direction, w) -> [(side, type, offset_in_steps, tag)]
# =====================================================================

def t_naked_short_ce(d, w):
    return [("SELL", "CE", w, "main")]


def t_naked_short_pe(d, w):
    return [("SELL", "PE", -w, "main")]


def t_naked_long_ce(d, w):
    return [("BUY", "CE", 0, "main")]


def t_naked_long_pe(d, w):
    return [("BUY", "PE", 0, "main")]


def t_short_straddle(d, w):
    return [("SELL", "CE", 0, "main"), ("SELL", "PE", 0, "main")]


def t_short_strangle(d, w):
    return [("SELL", "CE", w, "main"), ("SELL", "PE", -w, "main")]


def t_hedged_short_strangle(d, w):
    return [("SELL", "CE", w, "main"), ("BUY", "CE", 2 * w, "main"),
            ("SELL", "PE", -w, "main"), ("BUY", "PE", -2 * w, "main")]


def t_iron_butterfly(d, w):
    return [("SELL", "CE", 0, "main"), ("SELL", "PE", 0, "main"),
            ("BUY", "CE", w, "main"), ("BUY", "PE", -w, "main")]


NEW_TEMPLATES = {
    "Naked Short CE (ATM+w)": t_naked_short_ce,
    "Naked Short PE (ATM-w)": t_naked_short_pe,
    "Naked Long CE (ATM)": t_naked_long_ce,
    "Naked Long PE (ATM)": t_naked_long_pe,
    "Short Straddle (ATM)": t_short_straddle,
    "Short Strangle (ATM +/- w)": t_short_strangle,
    "Hedged Short Strangle (short +/-w, hedge +/-2w)": t_hedged_short_strangle,
    "Iron Butterfly (short ATM, hedge +/-w)": t_iron_butterfly,
}
ALL_TEMPLATES = {**pt.TEMPLATES, **NEW_TEMPLATES}

STRUCTURE_HELP = {
    "Directional: ATM-1 CE / ATM+1 PE": "BUY la ATM-1 CE, SELL la ATM+1 PE buy. Sadha.",
    "Synthetic Long / Short (ATM)": "CE buy + PE sell (same strike). Bullish synthetic.",
    "Hedged Long (CE/PE + OTM hedge)": "Directional + ulta side cha OTM hedge.",
    "Debit Vertical Spread": "Ek option buy + OTM sell. Kami kharch.",
    "Credit Vertical Spread": "Ek option sell + OTM buy (hedge). Premium milto.",
    "Straddle": "Same strike CE + PE dono.",
    "Strangle": "OTM CE + OTM PE dono.",
    "Iron Condor (signal ignore)": "4 legs short volatility. Signal cha vichar nahi.",
    "Calendar Spread": "Far expiry buy + near expiry sell.",
    "Diagonal Spread": "Far expiry buy + near expiry OTM sell.",
    "Naked Short CE (ATM+w)": "Sirf CE sell. Unlimited risk: SL lavaa.",
    "Naked Short PE (ATM-w)": "Sirf PE sell. SL lavaa.",
    "Naked Long CE (ATM)": "ATM CE buy. Directional.",
    "Naked Long PE (ATM)": "ATM PE buy. Directional.",
    "Short Straddle (ATM)": "ATM CE + PE sell. Shant bazarat premium, mothha risk.",
    "Short Strangle (ATM +/- w)": "OTM CE + PE sell. Swast range.",
    "Hedged Short Strangle (short +/-w, hedge +/-2w)": "Strangle + wings buy. Max loss mayarit.",
    "Iron Butterfly (short ATM, hedge +/-w)": "ATM straddle sell + wings buy.",
}

FORMULA_HELP = """Variables : open, high, low, close, volume
Trend     : sma(x,n) ema(x,n) wma(x,n) vwap() st_dir(n,m) st_line(n,m) psar() tenkan(n) kijun(n)
Momentum  : rsi(n) macd_line() macd_sig() macd_hist() stoch_k(n) stoch_d(n) cci(n) willr(n)
            roc(n) mfi(n) adx(n) plus_di(n) minus_di(n)
Volatility: atr(n) bb_up(n,k) bb_mid(n) bb_lo(n,k) bb_width(n,k) kc_up(n,m) kc_lo(n,m)
            squeeze(n) donchian_hi(n) donchian_lo(n)
Volume    : obv()
Structure : pivot_pp() pivot_r1() pivot_s1() orb_h() orb_l() prev_high() prev_low() prev_close() ha_close()
Helpers   : highest(x,n) lowest(x,n) std(x,n) shift(x,n) crossover(a,b) crossunder(a,b) abs(x) max(a,b) min(a,b)
MULTI-TF  : tf("5min", <expr>)  -> expr 5-min candle var; complete zalelya candle chi value
            udaharan: crossover(tf("5min", close), orb_h())
            udaharan: tf("15min", ema(close,9)) > tf("15min", ema(close,21))
Operators : > < >= <= == != + - * / and or not
"""


# =====================================================================
# 3. Multi-timeframe formula engine
# =====================================================================

def base_step_of(df):
    if len(df) < 2:
        return pd.Timedelta(minutes=1)
    d = df["timestamp"].diff().dropna()
    return d.median() if len(d) else pd.Timedelta(minutes=1)


class MTFEngine(pt.Engine):
    """pt.Engine + tf("<timeframe>", <expr>) support (complete HTF candle, no lookahead)."""

    def __init__(self, df):
        super().__init__(df)
        self.base_step = base_step_of(self.df)
        self._mtf_cache = {}

    def _ev(self, node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id.lower() == "tf":
            return self._mtf(node)
        return super()._ev(node)

    def _mtf(self, node):
        if len(node.args) != 2:
            raise pt.FormulaError('tf() la 2 arguments pahijet: tf("5min", close)')
        t0 = node.args[0]
        if not (isinstance(t0, ast.Constant) and isinstance(t0.value, str)):
            raise pt.FormulaError('tf() chi pahili value string pahije, udaharan tf("5min", close)')
        tfname = t0.value.strip()
        try:
            delta = pd.Timedelta(tfname)
        except Exception:
            raise pt.FormulaError("Timeframe chukicha: " + tfname)
        if delta < self.base_step:
            raise pt.FormulaError(f"tf({tfname}) base timeframe peksha motha pahije")

        key = (tfname, ast.dump(node.args[1]))
        if key not in self._mtf_cache:
            sub_df = pt.resample_df(self.df, tfname).reset_index(drop=True)
            sub = MTFEngine(sub_df)
            val = sub._ev(node.args[1])
            s = val if isinstance(val, pd.Series) else pd.Series(float(val), index=sub.idx)
            L = pd.DataFrame({"k": (self.df["timestamp"] + self.base_step).values,
                              "i": np.arange(len(self.df))}).sort_values("k")
            R = pd.DataFrame({"k": (sub_df["timestamp"] + delta).values,
                              "v": s.values}).sort_values("k")
            M = pd.merge_asof(L, R, on="k", direction="backward").sort_values("i")
            self._mtf_cache[key] = pd.Series(M["v"].values, index=self.idx)
        return self._mtf_cache[key]


def build_signals_mtf(df, long_e, short_e, only_new):
    eng = MTFEngine(df)
    lg = eng.run(long_e).values
    sh = eng.run(short_e).values
    if only_new:
        lg = lg & ~np.r_[False, lg[:-1]]
        sh = sh & ~np.r_[False, sh[:-1]]
    return lg, sh


def time_signals(df, t_str, direction):
    """Indicator nahi. Bar jo T la sampto, tyachya pudhchya bar la entry (T var)."""
    base = base_step_of(df)
    end_hm = (df["timestamp"] + base).dt.strftime("%H:%M")
    hit = (end_hm == t_str).values
    n = len(df)
    lg = hit if direction == "BUY" else np.zeros(n, dtype=bool)
    sh = hit if direction == "SELL" else np.zeros(n, dtype=bool)
    return lg, sh


# =====================================================================
# 4. Upstox historical data
# =====================================================================

def _enc(k):
    return urllib.parse.quote(k, safe="")


def _get_diag(url, tok):
    """(status, data, error_text). Status 0 = network error."""
    try:
        r = requests.get(url, headers={"Authorization": "Bearer " + tok, "Accept": "application/json"},
                         timeout=30)
        if r.status_code != 200:
            return r.status_code, None, r.text[:160]
        return 200, r.json().get("data"), ""
    except Exception as e:
        return 0, None, str(e)[:160]


def _get(url, tok):
    return _get_diag(url, tok)[1]


def _chunks(start, end, step=25):
    cur = start
    while cur <= end:
        nxt = min(cur + timedelta(days=step), end)
        yield cur, nxt
        cur = nxt + timedelta(days=1)


def fetch_und(tok, key, d0, d1):
    frames = []
    for a, b in _chunks(d0, d1):
        d = _get(f"{pt.API}/historical-candle/{_enc(key)}/1minute/{b.isoformat()}/{a.isoformat()}", tok)
        if d and d.get("candles"):
            frames.append(pt.candles_to_df(d["candles"]))
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    hm = df["timestamp"].dt.strftime("%H:%M")
    return df[(hm >= "09:15") & (hm <= "15:30")].reset_index(drop=True)


def fetch_expiries(tok, key):
    """(expiries, notes). Empty result cache nahi."""
    k = ("exp", key)
    if k in _CACHE and _CACHE[k]:
        return _CACHE[k], []
    s, notes = set(), []
    st1, d1, e1 = _get_diag(f"{pt.API}/expired-instruments/expiries?instrument_key={_enc(key)}", tok)
    if d1:
        s.update(d1)
    else:
        notes.append(f"expired/expiries status {st1} {e1}".strip())
    st2, d2, e2 = _get_diag(f"{pt.API}/option/contract?instrument_key={_enc(key)}", tok)
    if d2:
        s.update(c.get("expiry") for c in d2 if c.get("expiry"))
    else:
        notes.append(f"option/contract status {st2} {e2}".strip())
    out = sorted(e for e in s if e)
    if out:
        _CACHE[k] = out
    return out, notes


def fetch_cmap(tok, key, exp):
    k = ("cmap", key, exp)
    if k in _CACHE:
        return _CACHE[k]
    d = _get(f"{pt.API}/expired-instruments/option/contract?instrument_key={_enc(key)}&expiry_date={exp}", tok)
    if not d:
        d = _get(f"{pt.API}/option/contract?instrument_key={_enc(key)}&expiry_date={exp}", tok)
    m = {}
    for c in d or []:
        try:
            kk = (c.get("instrument_type"), round(float(c.get("strike_price", 0)), 2))
        except Exception:
            continue
        m[kk] = {"ikey": c["instrument_key"], "lot": int(c.get("lot_size") or 1)}
    if m:
        _CACHE[k] = m
    return m


def fetch_opt(tok, ikey, d0, d1):
    k = ("opt", ikey, d0, d1)
    if k in _CACHE:
        return _CACHE[k]
    frames = []
    for a, b in _chunks(d0, d1):
        d = _get(f"{pt.API}/expired-instruments/historical-candle/{_enc(ikey)}/1minute/"
                 f"{b.isoformat()}/{a.isoformat()}", tok)
        if not d or not d.get("candles"):
            d = _get(f"{pt.API}/historical-candle/{_enc(ikey)}/1minute/{b.isoformat()}/{a.isoformat()}", tok)
        if d and d.get("candles"):
            frames.append(pt.candles_to_df(d["candles"]))
    if frames:
        df = pd.concat(frames).sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    else:
        df = pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    _CACHE[k] = df
    return df


def align(frames, start_ts, carry):
    cap = min(f["timestamp"].max() for f in frames)
    all_ts = sorted(set().union(*[set(f["timestamp"]) for f in frames]))
    parts = []
    for j, f in enumerate(frames):
        s = f.drop_duplicates("timestamp").set_index("timestamp")[["open", "high", "low", "close"]]
        s = s.reindex(all_ts).ffill()
        s.columns = [c + str(j) for c in s.columns]
        parts.append(s)
    al = pd.concat(parts, axis=1)
    al = al[(al.index >= start_ts) & (al.index <= cap)].dropna()
    if al.empty or (al.index[0] - start_ts) > pd.Timedelta(minutes=3):
        return None
    if not carry:
        al = al[al.index.date == start_ts.date()]
    return al if len(al) else None


# =====================================================================
# 5. Context (signals + expiries)
# =====================================================================

def prepare(tok, cfg, log=lambda m: None):
    info = pt.UNDERLYINGS[cfg["underlying"]]
    log("Index 1-min data download...")
    und = fetch_und(tok, info["key"], cfg["from"], cfg["to"])
    if und.empty:
        raise RuntimeError("Underlying data milala nahi. Token, internet ani date range tapasa.")
    df = pt.resample_df(und, cfg["tf"]).reset_index(drop=True)
    if cfg["signal_mode"] == "TIME":
        lg, sh = time_signals(df, cfg["time_entry"], cfg["time_dir"])
    else:
        lg, sh = build_signals_mtf(df, cfg["long"], cfg["short"], cfg["only_new"])
    log(f"Signals: LONG {int(lg.sum())} | SHORT {int(sh.sum())} | Bars {len(df)}")

    exps, notes = fetch_expiries(tok, info["key"])
    if not exps:
        raise RuntimeError("Expiry list milali nahi.\n" + "\n".join(notes) +
                           "\nKaran: token expire aahe ka, internet block aahe ka. Token parat nava takun try kara.")
    return {"df": df, "lg": lg, "sh": sh, "expiries": exps,
            "monthly": pt.monthly_list(exps), "key": info["key"], "step": info["step"]}


# =====================================================================
# 6. Simulation (paper trader sarkhi logic)
# =====================================================================

def run_structure(tok, ctx, structure, cfg, stat):
    df, lg, sh = ctx["df"], ctx["lg"], ctx["sh"]
    builder = ALL_TEMPLATES[structure]
    step, key = ctx["step"], ctx["key"]
    yesterday = date.today() - timedelta(days=1)
    time_mode = cfg["signal_mode"] == "TIME"

    trades = []
    busy_until = None
    traded_days = set()
    n = len(df)
    start_i = 0 if time_mode else 30

    for i in range(start_i, n - 1):
        if not (lg[i] or sh[i]):
            continue
        direction = "BUY" if lg[i] else "SELL"
        if not time_mode and cfg["trade_on"] != "Both":
            want = "BUY" if cfg["trade_on"].startswith("BUY") else "SELL"
            if direction != want:
                continue

        ent_ts = df["timestamp"].iat[i + 1]
        hm = ent_ts.strftime("%H:%M")
        if not time_mode:
            if hm < cfg["entry_from"] or (not cfg["carry"] and hm > cfg["last_entry"]):
                continue
        if busy_until is not None and ent_ts <= busy_until:
            continue
        if cfg["one_day"] and ent_ts.date() in traded_days:
            continue

        ent_iso = ent_ts.date().isoformat()
        main, far = pt.resolve_expiries(ctx["expiries"], ctx["monthly"], ent_iso, cfg["exp_mode"], cfg["min_dte"])
        if main is None:
            stat["no_expiry"] = stat.get("no_expiry", 0) + 1
            continue

        spot = float(df["open"].iat[i + 1]) if time_mode else float(df["close"].iat[i])
        atm = round(spot / step) * step
        legs, ok = [], True
        for side, typ, off, tag in builder(direction, cfg["spread_w"]):
            exp = main if tag == "main" else far
            if exp is None:
                ok = False
                break
            strike = atm + off * step
            ct = fetch_cmap(tok, key, exp).get((typ, round(float(strike), 2)))
            if ct is None:
                ok = False
                break
            legs.append({"side": side, "type": typ, "strike": float(strike), "exp": exp,
                         "ikey": ct["ikey"], "qty": cfg["lots"] * ct["lot"]})
        if not ok:
            stat["no_contract"] = stat.get("no_contract", 0) + 1
            continue

        s_d = ent_ts.date()
        e_d = min(date.fromisoformat(min(L["exp"] for L in legs)), cfg["to"]) if cfg["carry"] else s_d
        e_d = min(e_d, yesterday)
        if e_d < s_d:
            stat["no_candles"] = stat.get("no_candles", 0) + 1
            continue
        frames = []
        for L in legs:
            f = fetch_opt(tok, L["ikey"], s_d, e_d)
            if f.empty:
                ok = False
                break
            frames.append(f)
        if not ok:
            stat["no_candles"] = stat.get("no_candles", 0) + 1
            continue
        al = align(frames, ent_ts, cfg["carry"])
        if al is None:
            stat["no_candles"] = stat.get("no_candles", 0) + 1
            continue

        L_n = len(legs)
        sign = np.array([1.0 if L["side"] == "BUY" else -1.0 for L in legs])
        qty = np.array([L["qty"] for L in legs], dtype=float)
        O = al[[f"open{j}" for j in range(L_n)]].values
        H = al[[f"high{j}" for j in range(L_n)]].values
        Lo = al[[f"low{j}" for j in range(L_n)]].values
        C = al[[f"close{j}" for j in range(L_n)]].values
        entry = O[0]
        if np.any(entry <= 0):
            continue
        mult = sign * qty
        cpnl = ((C - entry) * mult).sum(axis=1)
        worst = ((np.where(sign > 0, Lo, H) - entry) * mult).sum(axis=1)
        best = ((np.where(sign > 0, H, Lo) - entry) * mult).sum(axis=1)

        stop = -cfg["sl"]
        tgt = cfg["tgt"]
        peak = -1e18
        trailed = False
        mfe = mae = 0.0
        times = al.index
        ex_j, ex_pnl, reason = None, None, "Data End"

        for j in range(len(al)):
            mfe = max(mfe, cpnl[j])
            mae = min(mae, cpnl[j])
            if worst[j] <= stop:
                ex_j, ex_pnl = j, stop
                reason = "Trail SL" if trailed else "SL Hit"
                break
            if best[j] >= tgt:
                ex_j, ex_pnl, reason = j, tgt, "Target Hit"
                break
            peak = max(peak, cpnl[j])
            if cfg["trail_on"] and peak >= cfg["trail_start"]:
                ns = peak - cfg["trail_gap"]
                if ns > stop:
                    stop = ns
                    trailed = True
            if not cfg["carry"] and times[j].strftime("%H:%M") >= cfg["eod"]:
                ex_j, ex_pnl, reason = j, cpnl[j], "EOD Square-Off"
                break
        if ex_j is None:
            ex_j, ex_pnl = len(al) - 1, cpnl[-1]

        ex_ts = times[ex_j]
        charges = cfg["charges"] * L_n * cfg["lots"]
        gross = float(ex_pnl)
        net = gross - charges
        desc = " | ".join(f"{L['side']} {L['strike']:.0f}{L['type']}" for L in legs)
        exp_desc = " / ".join(sorted({f"{'far' if L['exp'] != legs[0]['exp'] else 'main'} {L['exp']}" for L in legs}))

        trades.append({
            "entry_time": str(ent_ts), "exit_time": str(ex_ts),
            "signal": direction, "structure": structure,
            "legs": desc, "expiry": exp_desc,
            "mfe": round(mfe, 2), "mae": round(mae, 2),
            "gross": round(gross, 2), "charges": round(charges, 2),
            "net": round(net, 2), "reason": reason,
        })
        busy_until = ex_ts
        traded_days.add(ent_ts.date())

    cols = ["entry_time", "exit_time", "signal", "structure", "legs", "expiry",
            "mfe", "mae", "gross", "charges", "net", "reason"]
    return pd.DataFrame(trades, columns=cols)


# =====================================================================
# 7. Summary
# =====================================================================

def summarize(t):
    if t.empty:
        return {"Trades": 0}
    eq = t["net"].cumsum()
    w = t.loc[t["net"] > 0, "net"]
    l = t.loc[t["net"] <= 0, "net"]
    gl = abs(l.sum())
    return {
        "Trades": len(t),
        "Win %": round(len(w) / len(t) * 100, 1),
        "Net": round(t["net"].sum(), 2),
        "PF": round(w.sum() / gl, 2) if gl else None,
        "Max DD": round(float((eq.cummax().clip(lower=0) - eq).max()), 2),
        "Avg": round(t["net"].mean(), 2),
        "Avg Win": round(w.mean(), 2) if len(w) else 0.0,
        "Avg Loss": round(l.mean(), 2) if len(l) else 0.0,
        "Best": round(t["net"].max(), 2),
        "Worst": round(t["net"].min(), 2),
    }
