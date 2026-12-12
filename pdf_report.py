"""
Backtest PDF report.
Install:  pip install reportlab
Used by:  backtest_gui.py  (PDF Report button)
"""

from datetime import datetime

import pandas as pd
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

NAVY = colors.HexColor("#1f2d3d")
GREEN = colors.HexColor("#1b8a3a")
RED = colors.HexColor("#c62828")
GREY = colors.HexColor("#6b7785")
ZEBRA = colors.HexColor("#f4f6f9")
LINE = colors.HexColor("#d0d7e2")

styles = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=styles["Title"], fontSize=18, textColor=NAVY, spaceAfter=4)
H2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=13, textColor=NAVY, spaceBefore=10, spaceAfter=6)
H3 = ParagraphStyle("H3", parent=styles["Heading3"], fontSize=11, textColor=NAVY, spaceBefore=6, spaceAfter=4)
BODY = ParagraphStyle("BODY", parent=styles["BodyText"], fontSize=9, leading=12)
SMALL = ParagraphStyle("SMALL", parent=BODY, fontSize=7, leading=8.5)
CELL = ParagraphStyle("CELL", parent=BODY, fontSize=8, leading=10)
MUTED = ParagraphStyle("MUTED", parent=BODY, fontSize=8, textColor=GREY)


def clean(s):
    """Helvetica madhe ₹ aani ∞ disat nahit - tyachya jaaga text."""
    return str(s).replace("₹", "Rs ").replace("∞", "inf")


def colored(text, value):
    try:
        v = float(value)
    except Exception:
        return clean(text)
    hexc = "#1b8a3a" if v > 0 else ("#c62828" if v < 0 else "#1f2d3d")
    return f'<font color="{hexc}"><b>{clean(text)}</b></font>'


def metrics(t):
    if t.empty:
        return None
    eq = t["net"].cumsum()
    w = t.loc[t["net"] > 0, "net"]
    l = t.loc[t["net"] <= 0, "net"]
    gl = abs(l.sum())
    return {
        "Trades": len(t),
        "Win %": len(w) / len(t) * 100,
        "Net": t["net"].sum(),
        "PF": (w.sum() / gl) if gl else None,
        "Max DD": float((eq.cummax().clip(lower=0) - eq).max()),
        "Avg": t["net"].mean(),
        "Avg Win": w.mean() if len(w) else 0.0,
        "Avg Loss": l.mean() if len(l) else 0.0,
        "Best": t["net"].max(),
        "Worst": t["net"].min(),
    }


def equity_chart(eq, w=760, h=190):
    d = Drawing(w, h)
    d.add(Rect(0, 0, w, h, fillColor=colors.white, strokeColor=LINE))
    vals = [0.0] + [float(x) for x in eq]
    if len(vals) < 2:
        d.add(String(w / 2, h / 2, "Trade nahi", textAnchor="middle", fillColor=GREY))
        return d
    lo, hi = min(vals), max(vals)
    if hi == lo:
        hi = lo + 1
    pad = 40
    pts = []
    for i, v in enumerate(vals):
        x = pad + i * (w - 2 * pad) / (len(vals) - 1)
        y = pad + (v - lo) * (h - 2 * pad) / (hi - lo)
        pts += [x, y]
    y0 = pad + (0 - lo) * (h - 2 * pad) / (hi - lo)
    d.add(Line(pad, y0, w - pad, y0, strokeColor=colors.grey, strokeDashArray=[3, 3]))
    d.add(PolyLine(pts, strokeColor=NAVY, strokeWidth=1.5))
    d.add(String(pad, h - 12, f"Max Rs {hi:,.0f}", fontSize=7, fillColor=GREY))
    d.add(String(pad, 6, f"Min Rs {lo:,.0f}", fontSize=7, fillColor=GREY))
    final = vals[-1]
    d.add(String(w - pad, h - 12, f"Final net Rs {final:+,.0f}", fontSize=8,
                 textAnchor="end", fillColor=GREEN if final >= 0 else RED))
    return d


def params_table(cfg):
    legs_txt = cfg.get("long", "") or "-"
    rows = [
        ("Index", cfg.get("underlying")),
        ("Period", f"{cfg.get('from')} to {cfg.get('to')}"),
        ("Signal timeframe", cfg.get("tf")),
        ("LONG formula (BUY)", legs_txt),
        ("SHORT formula (SELL)", cfg.get("short") or "-"),
        ("Fakt navin signal", "Yes" if cfg.get("only_new") else "No"),
        ("Ek divasat ekach trade", "Yes" if cfg.get("one_day") else "No"),
        ("Spread width (strikes)", cfg.get("spread_w")),
        ("Expiry mode", cfg.get("exp_mode")),
        ("Min DTE (AUTO)", cfg.get("min_dte")),
        ("Lots", cfg.get("lots")),
        ("Charges / leg / lot", f"Rs {cfg.get('charges', 0):.2f}"),
        ("Stop Loss", f"Rs {cfg.get('sl', 0):,.0f}"),
        ("Target", f"Rs {cfg.get('tgt', 0):,.0f}"),
        ("Trail", "ON" if cfg.get("trail_on") else "OFF"),
        ("Trail Start / Gap", f"Rs {cfg.get('trail_start', 0):,.0f} / Rs {cfg.get('trail_gap', 0):,.0f}"),
        ("Carry Forward", "ON" if cfg.get("carry") else "OFF"),
        ("Entry window", f"{cfg.get('entry_from')} to {cfg.get('last_entry')}"),
        ("EOD square-off", cfg.get("eod")),
    ]
    data = [[Paragraph(f"<b>{k}</b>", CELL), Paragraph(clean(v), CELL)] for k, v in rows]
    t = Table(data, colWidths=[55 * mm, 180 * mm])
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.3, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (0, -1), ZEBRA),
    ]))
    return t


def compare_table(results):
    head = ["Structure", "Trades", "Win %", "Net", "PF", "Max DD", "Avg", "Best", "Worst"]
    data = [[Paragraph(f"<b>{h}</b>", CELL) for h in head]]
    for name, (tdf, _) in results.items():
        m = metrics(tdf)
        if m is None:
            data.append([Paragraph(clean(name), CELL), "0", "-", "-", "-", "-", "-", "-", "-"])
            continue
        pf = "inf" if m["PF"] is None else f"{m['PF']:.2f}"
        data.append([
            Paragraph(clean(name), CELL), str(m["Trades"]), f"{m['Win %']:.1f}%",
            Paragraph(colored(f"{m['Net']:+,.2f}", m["Net"]), CELL), pf,
            f"{m['Max DD']:,.2f}", f"{m['Avg']:+,.2f}", f"{m['Best']:+,.2f}", f"{m['Worst']:+,.2f}",
        ])
    widths = [85 * mm, 16 * mm, 16 * mm, 30 * mm, 14 * mm, 26 * mm, 24 * mm, 24 * mm, 24 * mm]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ebf2")),
        ("GRID", (0, 0), (-1, -1), 0.3, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 1), (-1, -1), "CENTER"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
    ]))
    return t


def metric_grid(m):
    items = [("Trades", str(m["Trades"])), ("Win %", f"{m['Win %']:.1f}%"),
             ("Net", f"{m['Net']:+,.2f}"), ("Profit Factor", "inf" if m["PF"] is None else f"{m['PF']:.2f}"),
             ("Max DD", f"{m['Max DD']:,.2f}"), ("Avg", f"{m['Avg']:+,.2f}"),
             ("Avg Win", f"{m['Avg Win']:+,.2f}"), ("Avg Loss", f"{m['Avg Loss']:+,.2f}")]
    rows = []
    for i in range(0, len(items), 4):
        row = []
        for k, v in items[i:i + 4]:
            color = colored(v, m["Net"]) if k in ("Net", "Avg") else f"<b>{clean(v)}</b>"
            row.append(Paragraph(f"<font color='#6b7785'>{k}</font><br/>{color}", CELL))
        rows.append(row)
    t = Table(rows, colWidths=[62 * mm] * 4)
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.3, LINE),
                           ("INNERGRID", (0, 0), (-1, -1), 0.3, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def trades_table(tdf):
    head = ["Entry", "Exit", "Side", "Legs", "Expiry", "MFE", "MAE", "Gross", "Charges", "Net", "Reason"]
    data = [[Paragraph(f"<b>{h}</b>", SMALL) for h in head]]
    for _, r in tdf.iterrows():
        data.append([
            Paragraph(clean(str(r["entry_time"])[:19]), SMALL),
            Paragraph(clean(str(r["exit_time"])[:19]), SMALL),
            Paragraph(clean(r["signal"]), SMALL),
            Paragraph(clean(r["legs"]), SMALL),
            Paragraph(clean(r["expiry"]), SMALL),
            Paragraph(colored(f"{r['mfe']:+,.2f}", r["mfe"]), SMALL),
            Paragraph(colored(f"{r['mae']:+,.2f}", r["mae"]), SMALL),
            Paragraph(colored(f"{r['gross']:+,.2f}", r["gross"]), SMALL),
            Paragraph(f"{r['charges']:,.2f}", SMALL),
            Paragraph(colored(f"{r['net']:+,.2f}", r["net"]), SMALL),
            Paragraph(clean(r["reason"]), SMALL),
        ])
    widths = [30 * mm, 30 * mm, 12 * mm, 70 * mm, 40 * mm, 17 * mm, 17 * mm, 19 * mm, 17 * mm, 19 * mm, 25 * mm]
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ebf2")),
        ("GRID", (0, 0), (-1, -1), 0.25, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def reason_table(tdf):
    g = tdf.groupby("reason").agg(count=("net", "size"), net=("net", "sum")).reset_index()
    data = [[Paragraph("<b>Exit Reason</b>", CELL), Paragraph("<b>Count</b>", CELL), Paragraph("<b>Net</b>", CELL)]]
    for _, r in g.iterrows():
        data.append([Paragraph(clean(r["reason"]), CELL), str(int(r["count"])),
                     Paragraph(colored(f"{r['net']:+,.2f}", r["net"]), CELL)])
    t = Table(data, colWidths=[60 * mm, 25 * mm, 35 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, LINE),
                           ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6ebf2"))]))
    return t


def _footer(canvas, doc):
    canvas.saveState()
    w, _ = landscape(A4)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    canvas.drawString(12 * mm, 8 * mm, "Options Backtest Report - paper trader logic")
    canvas.drawRightString(w - 12 * mm, 8 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_report(path, cfg, results):
    """
    path    : PDF save hoil ti file
    cfg     : backtest settings dict (backtest_gui.read_cfg() cha output)
    results : {structure_name: (trades_df, stat_dict)}
    """
    doc = SimpleDocTemplate(path, pagesize=landscape(A4),
                            leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=16 * mm,
                            title="Options Backtest Report", author="Paper Trader")
    story = []

    story.append(Paragraph("Options Backtest Report", H1))
    story.append(Paragraph(f"Generated: {datetime.now():%d %b %Y, %H:%M:%S}", MUTED))
    story.append(Spacer(1, 6))

    story.append(Paragraph("1. Parameters", H2))
    story.append(params_table(cfg))

    any_stat = next(iter(results.values()))[1] if results else {}
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"Signals: {any_stat.get('signals', 0)}  |  Structures tested: {len(results)}", MUTED))

    story.append(Paragraph("2. Compare - Sagle Structures", H2))
    story.append(compare_table(results))

    for idx, (name, (tdf, stat)) in enumerate(results.items(), start=1):
        story.append(PageBreak())
        story.append(Paragraph(f"3.{idx} {clean(name)}", H2))
        m = metrics(tdf)
        if m is None:
            story.append(Paragraph("Ya setting madhe trade zali nahi.", BODY))
            story.append(Paragraph(
                f"Expiry nahi: {stat.get('no_expiry', 0)} | Contract nahi: {stat.get('no_contract', 0)} | "
                f"Candle nahi: {stat.get('no_candles', 0)}", MUTED))
            continue

        story.append(metric_grid(m))
        story.append(Spacer(1, 6))
        story.append(equity_chart(tdf["net"].cumsum()))
        story.append(Spacer(1, 6))
        story.append(Paragraph(
            f"Skip counts - Expiry nahi: {stat.get('no_expiry', 0)} | Contract nahi: "
            f"{stat.get('no_contract', 0)} | Candle nahi: {stat.get('no_candles', 0)}", MUTED))
        story.append(Spacer(1, 4))
        story.append(KeepTogether([Paragraph("Exit Reason Breakdown", H3), reason_table(tdf)]))

        story.append(Paragraph("Trade List", H3))
        story.append(trades_table(tdf))

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return path
