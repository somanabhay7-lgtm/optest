"""
Options Backtest - Streamlit app.
Run locally:  streamlit run app.py
"""

import os
import tempfile
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

import paper_trader as pt
import backtest_core as bc
from pdf_report import build_report

st.set_page_config(page_title="Options Backtest", page_icon="📈", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 1.4rem; padding-bottom: 2rem;}
div[data-testid="stMetric"] {
    background: #172238; border: 1px solid #263552; border-radius: 12px; padding: 14px 16px;
}
div[data-testid="stMetricLabel"] p {color: #8b98b0; font-size: 0.8rem; text-transform: uppercase;}
div[data-testid="stMetricValue"] {font-weight: 700;}
</style>
""", unsafe_allow_html=True)

EXPIRY_LABELS = {
    "Current Weekly": "CW",
    "Next Weekly": "NW",
    "Current Monthly": "CM",
    "Next Monthly": "NM",
    "AUTO (Min DTE pahila weekly)": "AUTO",
}
DEFAULT_PRESET = "EMA 9/21 Crossover"


# =====================================================================
# Helpers
# =====================================================================

def token_default():
    try:
        return st.secrets.get("UPSTOX_TOKEN", "")
    except Exception:
        return os.environ.get("UPSTOX_TOKEN", "")


def color_num(v):
    try:
        v = float(v)
    except Exception:
        return ""
    if v > 0:
        return "color: #22c55e; font-weight: 600"
    if v < 0:
        return "color: #ef4444; font-weight: 600"
    return ""


def init_state():
    ss = st.session_state
    if "preset" not in ss:
        ss.preset = DEFAULT_PRESET
    if "long_txt" not in ss:
        lo, sh = bc.ALL_PRESETS[ss.preset]
        ss.long_txt, ss.short_txt = lo, sh
    ss.setdefault("results", None)
    ss.setdefault("cfg", None)
    ss.setdefault("pdf", None)


def on_preset_change():
    lo, sh = bc.ALL_PRESETS[st.session_state.preset]
    st.session_state.long_txt = lo
    st.session_state.short_txt = sh


def make_pdf(cfg, results):
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        build_report(path, cfg, results)
        with open(path, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# =====================================================================
# Sidebar: settings
# =====================================================================

def sidebar():
    with st.sidebar:
        st.header("⚙️ Settings")
        tok = st.text_input("Upstox Access Token", value=token_default(), type="password",
                            help="Roj nava token. GitHub var kadhi theu naka.")

        st.subheader("1. Data")
        und = st.selectbox("Index", list(pt.UNDERLYINGS.keys()))
        c1, c2 = st.columns(2)
        d_from = c1.date_input("From", value=date.today() - timedelta(days=30))
        d_to = c2.date_input("To", value=date.today() - timedelta(days=1))
        tf = st.selectbox("Base timeframe", ["1min", "3min", "5min", "15min"], index=0)

        st.subheader("2. Entry signal")
        mode = st.radio("Signal mode", ["Formula (indicator)", "Time (indicator nahi)"])
        cfg = {
            "underlying": und, "from": d_from, "to": d_to, "tf": tf,
            "signal_mode": "FORMULA", "long": "", "short": "", "only_new": True,
            "trade_on": "Both", "time_entry": "09:20", "time_dir": "SELL",
        }
        if mode.startswith("Formula"):
            st.selectbox("Strategy preset", list(bc.ALL_PRESETS.keys()), key="preset",
                         on_change=on_preset_change)
            cfg["long"] = st.text_area("LONG (BUY) formula", key="long_txt", height=90)
            cfg["short"] = st.text_area("SHORT (SELL) formula", key="short_txt", height=90)
            cfg["only_new"] = st.checkbox("Fakt navin signal", value=pt.ONLY_NEW)
            cfg["trade_on"] = st.selectbox("Trade on", ["Both", "BUY signal", "SELL signal"])
        else:
            cfg["signal_mode"] = "TIME"
            cfg["time_entry"] = st.text_input("Entry time (HH:MM)", value="09:20")
            cfg["time_dir"] = st.selectbox("Direction", ["SELL", "BUY"])
            st.caption("Indicator vaparla jat nahi. Thhik vela la entry, direction chya pramane structure.")
        cfg["one_day"] = st.checkbox("Ek divasat ekach trade", value=pt.ONE_TRADE_PER_DAY)

        st.subheader("3. Structure")
        structs = st.multiselect("Structures (ekapeksha jast = compare)", list(bc.ALL_TEMPLATES),
                                 default=[list(bc.ALL_TEMPLATES)[0]])
        for s in structs[:1]:
            st.caption(bc.STRUCTURE_HELP.get(s, ""))
        cfg["spread_w"] = st.number_input("Spread width w (strikes)", value=pt.SPREAD_W, min_value=1, step=1)
        exp_label = st.selectbox("Expiry", list(EXPIRY_LABELS.keys()),
                                 index=list(EXPIRY_LABELS.values()).index(pt.EXPIRY_MODE))
        cfg["exp_mode"] = EXPIRY_LABELS[exp_label]
        cfg["min_dte"] = st.number_input("Min DTE (AUTO)", value=pt.MIN_DTE, min_value=0, step=1)
        cfg["lots"] = st.number_input("Lots", value=pt.LOTS, min_value=1, step=1)
        cfg["charges"] = st.number_input("Charges / leg / lot ₹", value=float(pt.CHARGES_PER_LEG_PER_LOT), step=5.0)

        st.subheader("4. Risk (₹, total position)")
        cfg["sl"] = st.number_input("Stop Loss ₹", value=float(pt.SL_RS), step=100.0)
        cfg["tgt"] = st.number_input("Target ₹", value=float(pt.TGT_RS), step=100.0)
        cfg["trail_on"] = st.checkbox("Trail SL chalu", value=pt.TRAIL_ON)
        cfg["trail_start"] = st.number_input("Trail Start ₹", value=float(pt.TRAIL_START_RS), step=100.0)
        cfg["trail_gap"] = st.number_input("Trail Gap ₹", value=float(pt.TRAIL_GAP_RS), step=50.0)
        cfg["carry"] = st.checkbox("Carry Forward (multi-day)", value=pt.CARRY)
        cfg["eod"] = st.text_input("EOD time (HH:MM)", value=pt.EOD_TIME)
        cfg["last_entry"] = st.text_input("Last entry (HH:MM)", value=pt.LAST_ENTRY)
        cfg["entry_from"] = "09:20"

        run = st.button("▶  RUN BACKTEST", type="primary", use_container_width=True)
    return tok, cfg, structs, run


# =====================================================================
# Run
# =====================================================================

def run_backtest(tok, cfg, structs):
    if not tok:
        st.error("Access Token taka (sidebar madhe).")
        return
    if not structs:
        st.error("Kimaan ek structure nivda.")
        return
    if cfg["signal_mode"] == "FORMULA" and not (cfg["long"].strip() or cfg["short"].strip()):
        st.error("LONG kiva SHORT formula bhara.")
        return
    if cfg["from"] > cfg["to"]:
        st.error("From, To peksha motha nasava.")
        return
    if cfg["signal_mode"] == "TIME":
        try:
            datetime.strptime(cfg["time_entry"].strip(), "%H:%M")
        except ValueError:
            st.error("Entry time HH:MM format madhe taka (udaharan 09:20).")
            return

    st.session_state.pdf = None
    with st.status("Backtest chalu aahe...", expanded=True) as status:
        try:
            ctx = bc.prepare(tok, cfg, log=st.write)
            results = {}
            for s in structs:
                stat = {"signals": int(ctx["lg"].sum() + ctx["sh"].sum())}
                st.write(f"▶ {s}")
                tdf = bc.run_structure(tok, ctx, s, cfg, stat)
                results[s] = (tdf, stat)
                st.write(f"   trades: {len(tdf)}")
            status.update(label="Backtest zala ✅", state="complete", expanded=False)
            st.session_state.results = results
            st.session_state.cfg = cfg
        except Exception as e:
            status.update(label="Error", state="error", expanded=True)
            st.error(str(e))


# =====================================================================
# Results
# =====================================================================

def show_results(results, cfg):
    names = list(results.keys())
    st.subheader("Summary / Compare")

    rows = []
    for n in names:
        tdf, _ = results[n]
        s = bc.summarize(tdf)
        rows.append({
            "Structure": n, "Trades": s["Trades"], "Win %": s.get("Win %"),
            "Net ₹": s.get("Net"), "PF": s.get("PF"), "Max DD ₹": s.get("Max DD"),
            "Avg ₹": s.get("Avg"), "Best ₹": s.get("Best"), "Worst ₹": s.get("Worst"),
        })
    cmp_df = pd.DataFrame(rows)
    styled = (cmp_df.style
              .format({"Win %": "{:.1f}%", "Net ₹": "{:+,.2f}", "PF": "{:.2f}", "Max DD ₹": "{:,.2f}",
                       "Avg ₹": "{:+,.2f}", "Best ₹": "{:+,.2f}", "Worst ₹": "{:+,.2f}"}, na_rep="-")
              .map(color_num, subset=["Net ₹", "Avg ₹", "Best ₹", "Worst ₹"]))
    st.dataframe(styled, use_container_width=True, hide_index=True)

    pick = st.selectbox("Detail structure", names)
    tdf, stat = results[pick]
    s = bc.summarize(tdf)

    if s["Trades"] == 0:
        st.warning("Ya setting madhe trade zali nahi.")
    else:
        m = st.columns(6)
        m[0].metric("Trades", s["Trades"])
        m[1].metric("Win %", f"{s['Win %']:.1f}%")
        m[2].metric("Net", f"₹{s['Net']:+,.0f}")
        m[3].metric("Profit Factor", "∞" if s["PF"] is None else f"{s['PF']:.2f}")
        m[4].metric("Max DD", f"₹{s['Max DD']:,.0f}")
        m[5].metric("Avg / Trade", f"₹{s['Avg']:+,.0f}")
    st.caption(f"Signals: {stat.get('signals', 0)} | Expiry-miss: {stat.get('no_expiry', 0)} | "
               f"Contract-miss: {stat.get('no_contract', 0)} | Candle-miss: {stat.get('no_candles', 0)}")

    tab_eq, tab_tr, tab_rs = st.tabs(["📈 Equity Curve", "📋 Trade List", "🧾 Exit Reasons"])

    with tab_eq:
        series = {n: results[n][0]["net"].cumsum().reset_index(drop=True)
                  for n in names if len(results[n][0])}
        if series:
            st.line_chart(pd.concat(series, axis=1))
            st.caption("X-axis = trade number, Y-axis = cumulative net ₹ (charges vajaa).")
        else:
            st.info("Chart sathi trade nahi.")

    with tab_tr:
        if len(tdf):
            tstyled = tdf.style.format({"mfe": "{:+,.2f}", "mae": "{:+,.2f}", "gross": "{:+,.2f}",
                                        "charges": "{:,.2f}", "net": "{:+,.2f}"}) \
                .map(color_num, subset=["gross", "net", "mfe", "mae"])
            st.dataframe(tstyled, use_container_width=True, hide_index=True)
        else:
            st.info("Trade nahi.")

    with tab_rs:
        if len(tdf):
            rs = tdf.groupby("reason")["net"].agg(count="size", net="sum").reset_index()
            st.dataframe(rs.style.format({"net": "{:+,.2f}"}).map(color_num, subset=["net"]),
                         use_container_width=True, hide_index=True)
        else:
            st.info("Data nahi.")

    st.divider()
    d1, d2, _ = st.columns([1, 1, 3])
    with d1:
        st.download_button("⬇ Trades CSV", tdf.to_csv(index=False).encode("utf-8"),
                           file_name=f"{pick[:30].replace(' ', '_')}_trades.csv", mime="text/csv",
                           use_container_width=True)
    with d2:
        if st.button("📄 PDF report banva", use_container_width=True):
            with st.spinner("PDF banat aahe..."):
                st.session_state.pdf = make_pdf(cfg, results)
        if st.session_state.pdf:
            st.download_button("⬇ PDF download", st.session_state.pdf, file_name="backtest_report.pdf",
                               mime="application/pdf", use_container_width=True)


# =====================================================================
# Main
# =====================================================================

def main():
    init_state()
    st.title("📈 Options Backtest")
    st.caption("Paper-trader logic  •  Upstox historical data  •  Multi-timeframe formula  •  "
               "Option selling structures")

    tok, cfg, structs, run = sidebar()
    if run:
        run_backtest(tok, cfg, structs)

    if st.session_state.results:
        show_results(st.session_state.results, st.session_state.cfg)
    else:
        st.info("Left sidebar madhe settings bharun **▶ RUN BACKTEST** daba.")


main()
