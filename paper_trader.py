"""
Options Paper Trader - engine (laptop, GUI sobat vaparaa).
Real order NAHI - fakt paper.

Install:  pip install requests pandas numpy
Run:      python paper_trader.py        (terminal version)
          python paper_trader_gui_pro.py (GUI version)
"""

import os
import sys
import json
import time
import ast
import operator as opr
import urllib.parse
from datetime import datetime, timedelta, timezone, date

import numpy as np
import pandas as pd
import requests

# =====================================================================
# CONFIG - GUI vaparat asal tar ithe kahihi badlaychi garaj nahi
# =====================================================================

UNDERLYING = "NIFTY 50"            # "NIFTY 50" or "BANK NIFTY"
SIGNAL_TF = "5min"                 # 1min, 3min, 5min, 15min
PRESET = "EMA 9/21 Crossover"
LONG_EXPR = ""
SHORT_EXPR = ""
ONLY_NEW = True
ONE_TRADE_PER_DAY = True

STRUCTURE = "Directional: ATM-1 CE / ATM+1 PE"
SPREAD_W = 2
EXPIRY_MODE = "CW"                 # CW, NW, CM, NM, AUTO
MIN_DTE = 3
LOTS = 1
CHARGES_PER_LEG_PER_LOT = 20.0

SL_RS = 1500.0                     # total position, gross ₹
TGT_RS = 3000.0
TRAIL_ON = True
TRAIL_START_RS = 1000.0
TRAIL_GAP_RS = 500.0

CARRY = False
ENTRY_FROM = "09:20"
LAST_ENTRY = "14:45"
EOD_TIME = "15:15"
POLL_SEC = 15

# TAG: ek sathi 2 strategy chalvaaychya asalyas PT_TAG environment variable set kara.
# Rikam asel tar file naave juni sarkhich rahatat (paper_state.json, paper_trades_laptop.csv).
_TAG = os.environ.get("PT_TAG", "").strip()
_SUFFIX = f"_{_TAG}" if _TAG else ""

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, f"paper_state{_SUFFIX}.json")
TRADES_FILE = os.path.join(BASE_DIR, f"paper_trades_laptop{_SUFFIX}.csv")

API = "https://api.upstox.com/v2"
UNDERLYINGS = {
    "NIFTY 50": {"key": "NSE_INDEX|Nifty 50", "step": 50},
    "BANK NIFTY": {"key": "NSE_INDEX|Nifty Bank", "step": 100},
}

HDR = {}
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    return datetime.now(IST)


def enc(k):
    return urllib.parse.quote(k, safe="")


def api(url, timeout=15):
    try:
        r = requests.get(url, headers=HDR, timeout=timeout)
        if r.status_code != 200:
            return None
        return r.json().get("data")
    except Exception:
        return None


# =====================================================================
# Presets (Chartink-style)
# =====================================================================

PRESETS = {
    "CUSTOM (blank)": ("", ""),
    "VWAP + 9EMA + ST": (
        "close > vwap() and close > ema(close,9) and st_dir(7,3) == 1",
        "close < vwap() and close < ema(close,9) and st_dir(7,3) == -1"),
    "Supertrend Flip": ("crossover(st_dir(7,3), 0)", "crossunder(st_dir(7,3), 0)"),
    "EMA 9/21 Crossover": (
        "crossover(ema(close,9), ema(close,21))",
        "crossunder(ema(close,9), ema(close,21))"),
    "MACD + 9EMA": (
        "crossover(macd_line(), macd_sig()) and close > ema(close,9)",
        "crossunder(macd_line(), macd_sig()) and close < ema(close,9)"),
    "RSI 50 Cross + VWAP": (
        "crossover(rsi(14), 50) and close > vwap()",
        "crossunder(rsi(14), 50) and close < vwap()"),
    "BB Squeeze Breakout": (
        "close > bb_up(20,2) and shift(squeeze(20),1) == 1",
        "close < bb_lo(20,2) and shift(squeeze(20),1) == 1"),
    "Pivot Breakout": ("crossover(close, pivot_r1())", "crossunder(close, pivot_s1())"),
    "ORB 15min Breakout": ("crossover(close, orb_h())", "crossunder(close, orb_l())"),
    "Donchian 20 Breakout": (
        "crossover(close, donchian_hi(20))", "crossunder(close, donchian_lo(20))"),
    "ADX + DI": (
        "adx(14) > 25 and plus_di(14) > minus_di(14)",
        "adx(14) > 25 and minus_di(14) > plus_di(14)"),
    "Stochastic Cross": (
        "crossover(stoch_k(14), stoch_d(14)) and stoch_k(14) < 30",
        "crossunder(stoch_k(14), stoch_d(14)) and stoch_k(14) > 70"),
    "Ichimoku TK Cross": ("crossover(tenkan(9), kijun(26))", "crossunder(tenkan(9), kijun(26))"),
    "PSAR Flip": ("crossover(close, psar())", "crossunder(close, psar())"),
    "CCI 100 Cross": ("crossover(cci(20), 100)", "crossunder(cci(20), -100)"),
    "Williams %R": ("crossover(willr(14), -80)", "crossunder(willr(14), -20)"),
    "MFI 20/80": ("crossover(mfi(14), 20)", "crossunder(mfi(14), 80)"),
    "OBV vs EMA": ("crossover(obv(), ema(obv(), 20))", "crossunder(obv(), ema(obv(), 20))"),
    "ROC Zero Cross": ("crossover(roc(10), 0)", "crossunder(roc(10), 0)"),
    "Keltner Breakout": ("crossover(close, kc_up(20,1.5))", "crossunder(close, kc_lo(20,1.5))"),
    "Heikin Ashi + EMA": (
        "ha_close() > ema(close,9) and crossover(ha_close(), ema(close,9))",
        "ha_close() < ema(close,9) and crossunder(ha_close(), ema(close,9))"),
    "Prev Day High Breakout": ("crossover(close, prev_high())", "crossunder(close, prev_low())"),
}


# =====================================================================
# Indicator engine + safe formula evaluator
# =====================================================================

class FormulaError(Exception):
    pass


BIN_OPS = {ast.Add: opr.add, ast.Sub: opr.sub, ast.Mult: opr.mul, ast.Div: opr.truediv, ast.Mod: opr.mod}
CMP_OPS = {ast.Gt: opr.gt, ast.Lt: opr.lt, ast.GtE: opr.ge, ast.LtE: opr.le,
           ast.Eq: opr.eq, ast.NotEq: opr.ne}


class Engine:
    def __init__(self, df):
        self.df = df.reset_index(drop=True)
        self.idx = self.df.index
        self.o = self.df["open"].astype(float)
        self.h = self.df["high"].astype(float)
        self.l = self.df["low"].astype(float)
        self.c = self.df["close"].astype(float)
        self.v = self.df["volume"].astype(float).fillna(0)
        self.dates = self.df["timestamp"].dt.date
        self.hm = self.df["timestamp"].dt.strftime("%H:%M")
        self.vars = {"open": self.o, "high": self.h, "low": self.l, "close": self.c, "volume": self.v}
        self._memo = {}

    def memo(self, key, fn):
        if key not in self._memo:
            self._memo[key] = fn()
        return self._memo[key]

    def S(self, x):
        if isinstance(x, pd.Series):
            return x
        return pd.Series(float(x), index=self.idx)

    def _tr(self):
        pc = self.c.shift(1)
        return pd.concat([self.h - self.l, (self.h - pc).abs(), (self.l - pc).abs()], axis=1).max(axis=1)

    def _daily(self):
        def calc():
            g = pd.DataFrame({"d": self.dates, "h": self.h, "l": self.l, "c": self.c}) \
                .groupby("d").agg(h=("h", "max"), l=("l", "min"), c=("c", "last"))
            pp = (g["h"].shift(1) + g["l"].shift(1) + g["c"].shift(1)) / 3
            pv = pd.DataFrame(index=g.index)
            pv["pp"] = pp
            pv["r1"] = 2 * pp - g["l"].shift(1)
            pv["s1"] = 2 * pp - g["h"].shift(1)
            pv["ph"] = g["h"].shift(1)
            pv["pl"] = g["l"].shift(1)
            pv["pc"] = g["c"].shift(1)
            return pv
        return self.memo(("daily",), calc)

    def _map_day(self, col):
        pv = self._daily()[col]
        return pd.Series(self.dates.map(pv).values, index=self.idx).astype(float)

    def _orb(self, kind):
        def calc():
            mask = (self.hm >= "09:15") & (self.hm < "09:30")
            src = self.h if kind == "h" else self.l
            g = src[mask].groupby(self.dates[mask]).max() if kind == "h" else \
                src[mask].groupby(self.dates[mask]).min()
            s = pd.Series(self.dates.map(g).values, index=self.idx).astype(float)
            return s.where(self.hm >= "09:30")
        return self.memo(("orb", kind), calc)

    def _dmi(self, n):
        n = int(n)

        def calc():
            up = self.h.diff()
            dn = -self.l.diff()
            pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=self.idx)
            mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=self.idx)
            atr = self.f_atr(n)
            pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / atr
            mdi = 100 * mdm.ewm(alpha=1 / n, adjust=False).mean() / atr
            dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
            adx = dx.ewm(alpha=1 / n, adjust=False).mean()
            return pd.DataFrame({"pdi": pdi, "mdi": mdi, "adx": adx})
        return self.memo(("dmi", n), calc)

    def _st(self, n, m):
        n, m = int(n), float(m)

        def calc():
            atr = self.f_atr(n).values
            hl2 = ((self.h + self.l) / 2).values
            ub = hl2 + m * atr
            lb = hl2 - m * atr
            c = self.c.values
            k = len(c)
            fub = ub.copy()
            flb = lb.copy()
            d = np.ones(k)
            st = np.zeros(k)
            for i in range(1, k):
                fub[i] = ub[i] if (ub[i] < fub[i - 1] or c[i - 1] > fub[i - 1]) else fub[i - 1]
                flb[i] = lb[i] if (lb[i] > flb[i - 1] or c[i - 1] < flb[i - 1]) else flb[i - 1]
                if c[i] > fub[i - 1]:
                    d[i] = 1
                elif c[i] < flb[i - 1]:
                    d[i] = -1
                else:
                    d[i] = d[i - 1]
                st[i] = flb[i] if d[i] == 1 else fub[i]
            return pd.DataFrame({"dir": d, "line": st}, index=self.idx)
        return self.memo(("st", n, m), calc)

    # ---------- trend ----------
    def f_sma(self, x, n):
        return self.S(x).rolling(int(n)).mean()

    def f_ema(self, x, n):
        return self.S(x).ewm(span=int(n), adjust=False).mean()

    def f_wma(self, x, n):
        n = int(n)
        w = np.arange(1, n + 1, dtype=float)
        return self.S(x).rolling(n).apply(lambda a: np.dot(a, w) / w.sum(), raw=True)

    def f_std(self, x, n):
        return self.S(x).rolling(int(n)).std()

    def f_vwap(self):
        def calc():
            tp = (self.h + self.l + self.c) / 3
            cum_v = self.v.groupby(self.dates).cumsum()
            cum_tpv = (tp * self.v).groupby(self.dates).cumsum()
            cum_tp = tp.groupby(self.dates).cumsum()
            cnt = tp.groupby(self.dates).cumcount() + 1
            return pd.Series(np.where(cum_v > 0, cum_tpv / cum_v.replace(0, np.nan), cum_tp / cnt),
                             index=self.idx)
        return self.memo(("vwap",), calc)

    def f_st_dir(self, n=7, m=3):
        return self._st(n, m)["dir"]

    def f_st_line(self, n=7, m=3):
        return self._st(n, m)["line"]

    def f_psar(self, af=0.02, mx=0.2):
        af0, mxv = float(af), float(mx)

        def calc():
            h, l = self.h.values, self.l.values
            k = len(h)
            out = np.zeros(k)
            up = True
            ep = h[0]
            a = af0
            out[0] = l[0]
            for i in range(1, k):
                prev = out[i - 1]
                new = prev + a * (ep - prev)
                if up:
                    new = min(new, l[i - 1], l[i - 2] if i >= 2 else l[i - 1])
                    if l[i] < new:
                        up, new, ep, a = False, ep, l[i], af0
                    elif h[i] > ep:
                        ep, a = h[i], min(a + af0, mxv)
                else:
                    new = max(new, h[i - 1], h[i - 2] if i >= 2 else h[i - 1])
                    if h[i] > new:
                        up, new, ep, a = True, ep, h[i], af0
                    elif l[i] < ep:
                        ep, a = l[i], min(a + af0, mxv)
                out[i] = new
            return pd.Series(out, index=self.idx)
        return self.memo(("psar", af0, mxv), calc)

    def f_tenkan(self, n=9):
        return (self.f_highest(self.h, n) + self.f_lowest(self.l, n)) / 2

    def f_kijun(self, n=26):
        return (self.f_highest(self.h, n) + self.f_lowest(self.l, n)) / 2

    def f_ha_close(self):
        return (self.o + self.h + self.l + self.c) / 4

    # ---------- momentum ----------
    def f_rsi(self, n=14):
        n = int(n)

        def calc():
            d = self.c.diff()
            up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
            dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
            return 100 - 100 / (1 + up / dn)
        return self.memo(("rsi", n), calc)

    def f_macd_line(self, f=12, s=26):
        return self.f_ema(self.c, f) - self.f_ema(self.c, s)

    def f_macd_sig(self, f=12, s=26, sg=9):
        return self.f_ema(self.f_macd_line(f, s), sg)

    def f_macd_hist(self, f=12, s=26, sg=9):
        return self.f_macd_line(f, s) - self.f_macd_sig(f, s, sg)

    def f_stoch_k(self, n=14):
        hh = self.f_highest(self.h, n)
        ll = self.f_lowest(self.l, n)
        return 100 * (self.c - ll) / (hh - ll).replace(0, np.nan)

    def f_stoch_d(self, n=14):
        return self.f_stoch_k(n).rolling(3).mean()

    def f_willr(self, n=14):
        hh = self.f_highest(self.h, n)
        ll = self.f_lowest(self.l, n)
        return -100 * (hh - self.c) / (hh - ll).replace(0, np.nan)

    def f_cci(self, n=20):
        n = int(n)
        tp = (self.h + self.l + self.c) / 3
        sma = tp.rolling(n).mean()
        md = tp.rolling(n).apply(lambda a: np.mean(np.abs(a - a.mean())), raw=True)
        return (tp - sma) / (0.015 * md.replace(0, np.nan))

    def f_roc(self, n=10):
        return self.c.pct_change(int(n)) * 100

    def f_mfi(self, n=14):
        n = int(n)
        tp = (self.h + self.l + self.c) / 3
        mf = tp * self.v
        up = mf.where(tp > tp.shift(1), 0.0)
        dn = mf.where(tp < tp.shift(1), 0.0)
        ratio = up.rolling(n).sum() / dn.rolling(n).sum().replace(0, np.nan)
        return (100 - 100 / (1 + ratio)).fillna(50)

    def f_adx(self, n=14):
        return self._dmi(n)["adx"]

    def f_plus_di(self, n=14):
        return self._dmi(n)["pdi"]

    def f_minus_di(self, n=14):
        return self._dmi(n)["mdi"]

    # ---------- volatility ----------
    def f_atr(self, n=14):
        n = int(n)
        return self.memo(("atr", n), lambda: self._tr().ewm(alpha=1 / n, adjust=False).mean())

    def f_bb_mid(self, n=20):
        return self.f_sma(self.c, n)

    def f_bb_up(self, n=20, k=2):
        return self.f_sma(self.c, n) + float(k) * self.c.rolling(int(n)).std()

    def f_bb_lo(self, n=20, k=2):
        return self.f_sma(self.c, n) - float(k) * self.c.rolling(int(n)).std()

    def f_bb_width(self, n=20, k=2):
        mid = self.f_sma(self.c, n)
        return (self.f_bb_up(n, k) - self.f_bb_lo(n, k)) / mid * 100

    def f_kc_up(self, n=20, m=1.5):
        return self.f_ema(self.c, n) + float(m) * self.f_atr(n)

    def f_kc_lo(self, n=20, m=1.5):
        return self.f_ema(self.c, n) - float(m) * self.f_atr(n)

    def f_squeeze(self, n=20, k=2, m=1.5):
        return ((self.f_bb_up(n, k) < self.f_kc_up(n, m)) &
                (self.f_bb_lo(n, k) > self.f_kc_lo(n, m))).astype(float)

    def f_donchian_hi(self, n=20):
        return self.f_highest(self.h, n)

    def f_donchian_lo(self, n=20):
        return self.f_lowest(self.l, n)

    # ---------- volume ----------
    def f_obv(self):
        return self.memo(("obv",), lambda: (np.sign(self.c.diff()).fillna(0) * self.v).cumsum())

    # ---------- structure ----------
    def f_pivot_pp(self):
        return self._map_day("pp")

    def f_pivot_r1(self):
        return self._map_day("r1")

    def f_pivot_s1(self):
        return self._map_day("s1")

    def f_prev_high(self):
        return self._map_day("ph")

    def f_prev_low(self):
        return self._map_day("pl")

    def f_prev_close(self):
        return self._map_day("pc")

    def f_orb_h(self):
        return self._orb("h")

    def f_orb_l(self):
        return self._orb("l")

    # ---------- generic helpers ----------
    def f_highest(self, x, n):
        return self.S(x).rolling(int(n)).max()

    def f_lowest(self, x, n):
        return self.S(x).rolling(int(n)).min()

    def f_shift(self, x, n=1):
        return self.S(x).shift(int(n))

    def f_abs(self, x):
        return self.S(x).abs()

    def f_max(self, a, b):
        return np.maximum(self.S(a), self.S(b))

    def f_min(self, a, b):
        return np.minimum(self.S(a), self.S(b))

    def f_crossover(self, a, b):
        a, b = self.S(a), self.S(b)
        return ((a > b) & (a.shift(1) <= b.shift(1))).astype(bool)

    def f_crossunder(self, a, b):
        a, b = self.S(a), self.S(b)
        return ((a < b) & (a.shift(1) >= b.shift(1))).astype(bool)

    # ---------- formula evaluation ----------
    def _bool(self, v):
        s = v if isinstance(v, pd.Series) else pd.Series(bool(v), index=self.idx)
        return s.fillna(False).astype(bool)

    def _ev(self, node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
                and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            nm = node.id.lower()
            if nm in self.vars:
                return self.vars[nm]
            raise FormulaError("Variable nahi: " + node.id)
        if isinstance(node, ast.BinOp):
            fn = BIN_OPS.get(type(node.op))
            if fn is None:
                raise FormulaError("Operator allowed nahi")
            return fn(self._ev(node.left), self._ev(node.right))
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return ~self._bool(self._ev(node.operand))
            v = self._ev(node.operand)
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return +v
            raise FormulaError("Unary operator allowed nahi")
        if isinstance(node, ast.Compare):
            left = self._ev(node.left)
            res = None
            for opn, comp in zip(node.ops, node.comparators):
                fn = CMP_OPS.get(type(opn))
                if fn is None:
                    raise FormulaError("Comparison allowed nahi")
                right = self._ev(comp)
                cur = self._bool(fn(left, right))
                res = cur if res is None else (res & cur)
                left = right
            return res
        if isinstance(node, ast.BoolOp):
            vals = [self._bool(self._ev(v)) for v in node.values]
            out = vals[0]
            for v in vals[1:]:
                out = (out & v) if isinstance(node.op, ast.And) else (out | v)
            return out
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise FormulaError("Function name chukicha")
            fn = getattr(self, "f_" + node.func.id.lower(), None)
            if fn is None:
                raise FormulaError("Function nahi: " + node.func.id)
            args = [self._ev(a) for a in node.args]
            return fn(*args)
        raise FormulaError("Syntax allowed nahi: " + type(node).__name__)

    def run(self, expr):
        expr = (expr or "").strip()
        if not expr:
            return pd.Series(False, index=self.idx)
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError as e:
            raise FormulaError("Syntax error: " + str(e.msg))
        return self._bool(self._ev(tree.body))


def build_signals(df, long_expr, short_expr, only_new):
    eng = Engine(df)
    lg = eng.run(long_expr).values
    sh = eng.run(short_expr).values
    if only_new:
        lg = lg & ~np.r_[False, lg[:-1]]
        sh = sh & ~np.r_[False, sh[:-1]]
    return lg, sh


# =====================================================================
# Option structures
# =====================================================================

def t_directional(d, w):
    return [("BUY", "CE", -1, "main")] if d == "BUY" else [("BUY", "PE", 1, "main")]


def t_synthetic(d, w):
    if d == "BUY":
        return [("BUY", "CE", 0, "main"), ("SELL", "PE", 0, "main")]
    return [("BUY", "PE", 0, "main"), ("SELL", "CE", 0, "main")]


def t_hedged(d, w):
    if d == "BUY":
        return [("BUY", "CE", -1, "main"), ("BUY", "PE", -1 - w, "main")]
    return [("BUY", "PE", 1, "main"), ("BUY", "CE", 1 + w, "main")]


def t_debit_spread(d, w):
    if d == "BUY":
        return [("BUY", "CE", 0, "main"), ("SELL", "CE", w, "main")]
    return [("BUY", "PE", 0, "main"), ("SELL", "PE", -w, "main")]


def t_credit_spread(d, w):
    if d == "BUY":
        return [("SELL", "PE", -1, "main"), ("BUY", "PE", -1 - w, "main")]
    return [("SELL", "CE", 1, "main"), ("BUY", "CE", 1 + w, "main")]


def t_straddle(d, w):
    s = "BUY" if d == "BUY" else "SELL"
    return [(s, "CE", 0, "main"), (s, "PE", 0, "main")]


def t_strangle(d, w):
    s = "BUY" if d == "BUY" else "SELL"
    return [(s, "CE", w, "main"), (s, "PE", -w, "main")]


def t_iron_condor(d, w):
    return [("SELL", "CE", 1, "main"), ("BUY", "CE", 1 + w, "main"),
            ("SELL", "PE", -1, "main"), ("BUY", "PE", -1 - w, "main")]


def t_calendar(d, w):
    if d == "BUY":
        return [("BUY", "CE", 0, "far"), ("SELL", "CE", 0, "main")]
    return [("BUY", "PE", 0, "far"), ("SELL", "PE", 0, "main")]


def t_diagonal(d, w):
    if d == "BUY":
        return [("BUY", "CE", 0, "far"), ("SELL", "CE", w, "main")]
    return [("BUY", "PE", 0, "far"), ("SELL", "PE", -w, "main")]


TEMPLATES = {
    "Directional: ATM-1 CE / ATM+1 PE": t_directional,
    "Synthetic Long / Short (ATM)": t_synthetic,
    "Hedged Long (CE/PE + OTM hedge)": t_hedged,
    "Debit Vertical Spread": t_debit_spread,
    "Credit Vertical Spread": t_credit_spread,
    "Straddle": t_straddle,
    "Strangle": t_strangle,
    "Iron Condor (signal ignore)": t_iron_condor,
    "Calendar Spread": t_calendar,
    "Diagonal Spread": t_diagonal,
}


# =====================================================================
# Expiry selection
# =====================================================================

def monthly_list(expiries):
    last = {}
    for e in expiries:
        d = date.fromisoformat(e)
        k = (d.year, d.month)
        if k not in last or e > last[k]:
            last[k] = e
    return sorted(last.values())


def resolve_expiries(exps, monthly, ent_iso, mode, min_dte):
    series = monthly if mode in ("CM", "NM") else exps
    cands = [e for e in series if e >= ent_iso]
    if not cands:
        return None, None
    if mode == "AUTO":
        d0 = date.fromisoformat(ent_iso)
        idx = next((i for i, e in enumerate(cands)
                    if (date.fromisoformat(e) - d0).days >= min_dte), len(cands) - 1)
    elif mode in ("NW", "NM"):
        idx = 1
    else:
        idx = 0
    main = cands[idx] if idx < len(cands) else None
    far = cands[idx + 1] if idx + 1 < len(cands) else None
    return main, far


# =====================================================================
# Live data helpers (cached)
# =====================================================================

_HIST = {"day": None, "df": None}
_EXP = {"t": 0.0, "v": []}
_CMAP = {}


def candles_to_df(candles):
    cols = ["timestamp", "open", "high", "low", "close", "volume"]
    if not candles:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(candles, columns=["timestamp", "open", "high", "low", "close", "volume", "oi"])
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.tz_localize(None)   # IST wall-clock
    df = df.sort_values("timestamp").drop_duplicates("timestamp").reset_index(drop=True)
    return df[cols]


def fetch_underlying(key):
    """Aaj cha intraday 1-min + pachhile 7 divas history (indicator warm-up sathi)."""
    today = now_ist().date()
    if _HIST["day"] != today:
        frm, to = today - timedelta(days=7), today - timedelta(days=1)
        d = api(f"{API}/historical-candle/{enc(key)}/1minute/{to}/{frm}")
        _HIST["df"] = candles_to_df((d or {}).get("candles", []))
        _HIST["day"] = today
    d = api(f"{API}/historical-candle/intraday/{enc(key)}/1minute")
    intra = candles_to_df((d or {}).get("candles", []))
    hist = _HIST["df"]
    if len(hist):
        hist = hist[hist["timestamp"].dt.date < today]
    und = pd.concat([hist, intra], ignore_index=True)
    und = und.sort_values("timestamp").drop_duplicates("timestamp", keep="last").reset_index(drop=True)
    hm = und["timestamp"].dt.strftime("%H:%M")
    return und[(hm >= "09:15") & (hm <= "15:30")].reset_index(drop=True)


def resample_df(und, tf):
    if tf == "1min":
        return und.reset_index(drop=True)
    d = und.set_index("timestamp")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    return d.resample(tf).agg(agg).dropna(subset=["open"]).reset_index()


def get_expiries(key):
    if not _EXP["v"] or time.time() - _EXP["t"] > 3600:
        d = api(f"{API}/option/contract?instrument_key={enc(key)}") or []
        exps = sorted({c.get("expiry") for c in d if c.get("expiry")})
        _EXP.update(t=time.time(), v=exps)
    return _EXP["v"]


def contract_map(key, exp):
    if exp not in _CMAP:
        d = api(f"{API}/option/contract?instrument_key={enc(key)}&expiry_date={exp}") or []
        m = {}
        for c in d:
            try:
                k = (c.get("instrument_type"), round(float(c.get("strike_price", 0)), 2))
            except Exception:
                continue
            m[k] = {"ikey": c["instrument_key"], "lot": int(c.get("lot_size") or 1)}
        _CMAP[exp] = m
    return _CMAP[exp]


def fetch_ltp(keys):
    """Upstox LTP. Return dict: instrument_key -> last_price."""
    out = {}
    keys = list(set(k for k in keys if k))
    for i in range(0, len(keys), 50):
        joined = ",".join(enc(k) for k in keys[i:i + 50])
        d = api(f"{API}/market-quote/ltp?instrument_key={joined}") or {}
        for _, v in d.items():
            tk = v.get("instrument_token")
            if tk and v.get("last_price") is not None:
                out[tk] = float(v["last_price"])
    return out


# =====================================================================
# Position logic
# =====================================================================

def open_position(direction, spot, key, step, now):
    expiries = get_expiries(key)
    if not expiries:
        return None, "Expiry list milali nahi"
    main, far = resolve_expiries(expiries, monthly_list(expiries), now.date().isoformat(),
                                 EXPIRY_MODE, MIN_DTE)
    if main is None:
        return None, "Expiry sapdli nahi"
    atm = round(spot / step) * step
    legs = []
    for side, typ, off, tag in TEMPLATES[STRUCTURE](direction, SPREAD_W):
        exp = main if tag == "main" else far
        if exp is None:
            return None, "Far expiry nahi"
        strike = atm + off * step
        ct = contract_map(key, exp).get((typ, round(float(strike), 2)))
        if ct is None:
            return None, f"Contract nahi: {typ} {strike}"
        legs.append({"side": side, "type": typ, "strike": float(strike), "exp": exp,
                     "ikey": ct["ikey"], "lot": ct["lot"], "qty": LOTS * ct["lot"]})

    ltps = fetch_ltp([L["ikey"] for L in legs])
    if any(L["ikey"] not in ltps for L in legs):
        return None, "Leg LTP milala nahi"
    for L in legs:
        L["entry"] = ltps[L["ikey"]]

    return {
        "id": now.strftime("%H%M%S%f"),
        "day": now.strftime("%Y-%m-%d"),
        "signal": direction,
        "structure": STRUCTURE,
        "entry_time": str(now),
        "legs": legs,
        "stop": -SL_RS,
        "tgt": TGT_RS,
        "peak": -1e18,
        "mfe": 0.0,
        "mae": 0.0,
        "trailed": False,
        "ltp_pnl": 0.0,
    }, ""


def pos_pnl(pos, ltps):
    """Gross P&L (charges vajaa nahi), current LTP var."""
    total = 0.0
    for L in pos["legs"]:
        px = ltps.get(L["ikey"])
        if px is None:
            return None
        sign = 1.0 if L["side"] == "BUY" else -1.0
        total += (px - L["entry"]) * sign * L["qty"]
    return total


def manage(pos, ltps, hm, stale):
    """
    Return (reason, exit_pnl).
    - SL / Target cha exit LEVEL var hoto (current LTP var nahi), mhanun booked = open P&L cha consistent.
    - exit_pnl = gross P&L (charges close_position madhe vajaa hotat).
    """
    pnl = pos_pnl(pos, ltps)
    if pnl is None:
        return None, None
    pos["ltp_pnl"] = round(pnl, 2)
    pos["mfe"] = max(pos["mfe"], pnl)
    pos["mae"] = min(pos["mae"], pnl)

    reason = None
    exit_pnl = pnl
    if pnl <= pos["stop"]:
        reason = "Trail SL" if pos["trailed"] else "SL Hit"
        exit_pnl = pos["stop"]
    elif pnl >= pos["tgt"]:
        reason = "Target Hit"
        exit_pnl = pos["tgt"]
    else:
        pos["peak"] = max(pos["peak"], pnl)
        if TRAIL_ON and pos["peak"] >= TRAIL_START_RS:
            ns = pos["peak"] - TRAIL_GAP_RS
            if ns > pos["stop"]:
                pos["stop"] = ns
                pos["trailed"] = True
        if not CARRY and hm >= EOD_TIME:
            reason = "EOD Square-Off"
        elif stale:
            reason = "Stale (EOD miss)"
    return reason, exit_pnl


def close_position(state, pos, gross, reason, now):
    charges = CHARGES_PER_LEG_PER_LOT * len(pos["legs"]) * LOTS
    net = gross - charges
    desc = " | ".join(f"{L['side']} {L['strike']:.0f}{L['type']}" for L in pos["legs"])
    row = {
        "entry_time": pos["entry_time"], "exit_time": str(now),
        "structure": pos["structure"], "signal": pos["signal"],
        "legs": desc, "expiry": pos["legs"][0]["exp"],
        "mfe_rs": round(pos["mfe"], 2), "mae_rs": round(pos["mae"], 2),
        "gross_rs": round(gross, 2), "charges_rs": round(charges, 2),
        "net_rs": round(net, 2), "reason": reason,
    }
    write_header = not os.path.exists(TRADES_FILE)
    pd.DataFrame([row]).to_csv(TRADES_FILE, mode="a", header=write_header, index=False)

    state["positions"] = [p for p in state["positions"] if p["id"] != pos["id"]]
    state["day_net"] = round(state.get("day_net", 0.0) + net, 2)
    state["day_trades"] = state.get("day_trades", 0) + 1
    if ONE_TRADE_PER_DAY:
        state["day_done"] = True
    print(f"[EXIT ] {reason} | gross ₹{gross:+.2f} | net ₹{net:+.2f} | {desc}")


# =====================================================================
# State save / load
# =====================================================================

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"positions": [], "day": None, "day_done": False, "last_bar": None,
            "day_net": 0.0, "day_trades": 0}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, default=str)
    os.replace(tmp, STATE_FILE)


def print_status(state, note=""):
    now = now_ist()
    print(f"\n[{now:%H:%M:%S}] {note}")
    for p in state["positions"]:
        print(f"   OPEN {p['signal']} | {p['structure']} | PnL ₹{p['ltp_pnl']:+.2f} | "
              f"MFE ₹{p['mfe']:+.2f} | MAE ₹{p['mae']:+.2f} | SL ₹{p['stop']:+.2f} | TGT ₹{p['tgt']:+.2f}")
    print(f"   Aaj: trades {state.get('day_trades', 0)} | net ₹{state.get('day_net', 0.0):+.2f}")


# =====================================================================
# One tick
# =====================================================================

def tick(state):
    now = now_ist()
    hm = now.strftime("%H:%M")
    today = now.strftime("%Y-%m-%d")
    if state.get("day") != today:
        state.update(day=today, day_done=False, last_bar=None, day_net=0.0, day_trades=0)

    key = UNDERLYINGS[UNDERLYING]["key"]
    step = UNDERLYINGS[UNDERLYING]["step"]

    # 1) Open positions manage (LTP based)
    if state["positions"]:
        ltps = fetch_ltp([L["ikey"] for p in state["positions"] for L in p["legs"]])
        for pos in list(state["positions"]):
            stale = (not CARRY) and pos["day"] != today
            reason, exit_pnl = manage(pos, ltps, hm, stale)
            if reason and exit_pnl is not None:
                close_position(state, pos, exit_pnl, reason, now)

    market = "09:15" <= hm <= "15:30"
    if not market:
        print_status(state, "Market band madhe nahi")
        return

    # 2) Signal (closed bar var)
    und = fetch_underlying(key)
    if len(und) < 40:
        print_status(state, "Data kami aahe")
        return
    df = resample_df(und, SIGNAL_TF)
    if len(df) < 40:
        print_status(state, "Resample nantar data kami")
        return

    bar_ts = str(df["timestamp"].iat[-2])
    if bar_ts == state.get("last_bar"):
        print_status(state, "Navin closed bar nahi")
        return
    state["last_bar"] = bar_ts

    long_e, short_e = PRESETS[PRESET]
    if LONG_EXPR.strip() or SHORT_EXPR.strip():
        long_e, short_e = LONG_EXPR, SHORT_EXPR
    try:
        lg, sh = build_signals(df, long_e, short_e, ONLY_NEW)
    except FormulaError as e:
        print_status(state, f"Formula error: {e}")
        return

    direction = "BUY" if lg[-2] else ("SELL" if sh[-2] else None)
    if direction is None:
        print_status(state, f"Signal nahi (bar {bar_ts})")
        return

    print(f"\n*** SIGNAL {direction} @ bar {bar_ts} ***")
    if not (ENTRY_FROM <= hm <= LAST_ENTRY):
        print_status(state, "Signal aala pan entry window baher")
        return
    if state["positions"]:
        print_status(state, "Aadhich position open aahe, navin entry nahi")
        return
    if ONE_TRADE_PER_DAY and state.get("day_done"):
        print_status(state, "Aaj ekda trade zala, ONE_TRADE_PER_DAY ON")
        return

    spot = float(df["close"].iat[-1])
    pos, why = open_position(direction, spot, key, step, now)
    if pos is None:
        print_status(state, "Entry fail: " + why)
        return
    state["positions"].append(pos)
    desc = " | ".join(f"{L['side']} {L['strike']:.0f}{L['type']} @ {L['entry']:.2f}" for L in pos["legs"])
    print(f"[ENTRY] {STRUCTURE} | {desc}")
    print_status(state, "Entry zali")


# =====================================================================
# Terminal main loop (GUI vaparat asal tar ha vaparla jat nahi)
# =====================================================================

def main():
    global HDR
    tok = os.environ.get("UPSTOX_TOKEN", "").strip()
    if not tok:
        tok = input("Upstox Access Token paste kara: ").strip()
    if not tok:
        sys.exit("Token nahi, band.")
    HDR = {"Authorization": "Bearer " + tok, "Accept": "application/json"}

    state = load_state()
    print("Paper trader chalu. Band karnyasathi Ctrl+C.")
    print(f"Structure: {STRUCTURE} | TF: {SIGNAL_TF} | Preset: {PRESET} | Poll: {POLL_SEC}s")
    print(f"Trades CSV: {TRADES_FILE}")
    try:
        while True:
            try:
                tick(state)
            except Exception as e:
                print("Error (loop chalu rahil):", e)
            save_state(state)
            time.sleep(POLL_SEC)
    except KeyboardInterrupt:
        save_state(state)
        print("\nBand kela. State save zala.")


if __name__ == "__main__":
    main()
