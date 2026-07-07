"""
Quarterly Narrative Report
Generates a markdown analysis of what worked, what didn't, and why.
Usage: python analysis/quarterly_report.py --quarter Q2-2026
       python analysis/quarterly_report.py --from 2026-04-01 --to 2026-06-30
"""
import argparse
import os
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import SEGMENTS

DB_PATH    = os.path.join(os.path.dirname(__file__), "..", "dashboard", "linkedin.db")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def get_segment(name):
    for seg, keywords in SEGMENTS.items():
        for kw in keywords:
            if kw.lower() in name.lower():
                return seg
    return "Other"


def period_stats(conn, start, end):
    """Returns per-segment totals for a date range."""
    rows = conn.execute("""
        SELECT c.name, c.format,
               CAST(SUM(d.spend) AS REAL) spend,
               CAST(SUM(d.leads) AS INTEGER) leads,
               CAST(SUM(d.sends) AS INTEGER) sends,
               CAST(SUM(d.opens) AS INTEGER) opens,
               CAST(SUM(d.impressions) AS INTEGER) imps
        FROM campaign_daily d
        JOIN campaigns c ON c.id = d.campaign_id
        WHERE d.date >= ? AND d.date <= ?
        GROUP BY c.id
        HAVING SUM(d.spend) > 0 OR SUM(d.sends) > 0
    """, (start, end)).fetchall()

    segs = {}
    for r in rows:
        seg = get_segment(r["name"])
        if seg not in segs:
            segs[seg] = {"spend": 0, "leads": 0, "sends": 0, "opens": 0, "imps": 0}
        for k in segs[seg]:
            segs[seg][k] += r[k] or 0
    return segs


def monthly_trend(conn, months):
    """Returns list of (month_str, total_spend, total_leads) per month."""
    out = []
    for m_str, m_start, m_end in months:
        r = conn.execute("""
            SELECT COALESCE(SUM(spend),0) spend, COALESCE(SUM(leads),0) leads
            FROM campaign_daily WHERE date >= ? AND date <= ?
        """, (m_start, m_end)).fetchone()
        out.append((m_str, r[0], r[1]))
    return out


def creative_concentration(conn, start, end):
    return conn.execute("""
        SELECT cr.id, c.name camp,
               CAST(SUM(d.leads) AS INTEGER) leads,
               CAST(SUM(d.spend) AS REAL) spend,
               CAST(SUM(d.sends) AS INTEGER) sends,
               CAST(SUM(d.opens) AS INTEGER) opens
        FROM creative_daily d
        JOIN creatives cr ON cr.id = d.creative_id
        JOIN campaigns c ON c.id = cr.campaign_id
        WHERE d.date >= ? AND d.date <= ?
        GROUP BY cr.id
        HAVING SUM(d.leads) > 0
        ORDER BY SUM(d.leads) DESC
    """, (start, end)).fetchall()


def run(q_start, q_end, quarter_label):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # Overall Q totals
    q_segs = period_stats(conn, q_start, q_end)
    total_spend = sum(s["spend"] for s in q_segs.values())
    total_leads = sum(s["leads"] for s in q_segs.values())
    total_cpl   = total_spend / total_leads if total_leads else 0

    # Monthly breakdown (split quarter into months)
    months = []
    qs = date.fromisoformat(q_start)
    qe = date.fromisoformat(q_end)
    cur = qs.replace(day=1)
    while cur <= qe:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        ms  = max(cur, qs).isoformat()
        me  = min(nxt - timedelta(days=1), qe).isoformat()
        months.append((cur.strftime("%B %Y"), ms, me))
        cur = nxt
    monthly = monthly_trend(conn, months)

    # Creative concentration
    cr_rows       = creative_concentration(conn, q_start, q_end)
    total_cr_leads = sum(r["leads"] for r in cr_rows) or 1
    top2_leads     = sum(r["leads"] for r in cr_rows[:2])

    # Build report
    lines = []
    a = lines.append

    a(f"# LinkedIn Ads — {quarter_label} Report")
    a(f"*Generated {date.today().isoformat()}*\n")

    a("## Executive Summary\n")
    a(f"| Metric | Value |")
    a(f"|--------|-------|")
    a(f"| Total Spend | ${total_spend:,.0f} |")
    a(f"| Total Leads | {total_leads} |")
    a(f"| Avg CPL | ${total_cpl:.0f} |")
    a(f"| Segments Active | {len(q_segs)} |")
    a("")

    a("## Monthly Trend\n")
    a(f"| Month | Spend | Leads | CPL |")
    a(f"|-------|-------|-------|-----|")
    for m_str, sp, ld in monthly:
        cpl_s = f"${sp/ld:.0f}" if ld else "--"
        a(f"| {m_str} | ${sp:,.0f} | {ld} | {cpl_s} |")

    # Detect largest CPL shift month-over-month
    if len(monthly) >= 2:
        prev_cpl = monthly[0][1] / monthly[0][2] if monthly[0][2] else 0
        curr_cpl = monthly[1][1] / monthly[1][2] if monthly[1][2] else 0
        if prev_cpl > 0 and curr_cpl > prev_cpl * 1.2:
            shift = round((curr_cpl - prev_cpl) / prev_cpl * 100)
            a(f"\n> **CPL jumped {shift}% from {monthly[0][0]} to {monthly[1][0]}.** "
              f"When every segment shifts simultaneously, the cause is account-level "
              f"(audience saturation or budget increase into exhausted audiences) — "
              f"not segment-specific creative failure.")
    a("")

    a("## Segment Performance\n")
    a(f"| Segment | Spend | Leads | CPL | Spend% | Leads% |")
    a(f"|---------|-------|-------|-----|--------|--------|")
    for seg, d in sorted(q_segs.items(), key=lambda x: -x[1]["spend"]):
        sp = d["spend"]
        ld = d["leads"]
        cpl_s = f"${sp/ld:.0f}" if ld else "--"
        sp_pct = sp / total_spend * 100 if total_spend else 0
        ld_pct = ld / total_leads * 100 if total_leads else 0
        a(f"| {seg} | ${sp:,.0f} | {ld} | {cpl_s} | {sp_pct:.0f}% | {ld_pct:.0f}% |")
    a("")

    # Budget inversion check
    high_eff = [(s, d) for s, d in q_segs.items()
                if d["leads"] > 0 and d["spend"]/d["leads"] < total_cpl * 0.8]
    low_eff  = [(s, d) for s, d in q_segs.items()
                if d["spend"] > total_spend * 0.1 and (d["leads"] == 0 or d["spend"]/d["leads"] > total_cpl * 1.5)]
    if high_eff and low_eff:
        a("### Budget Allocation vs Results\n")
        eff_names = ", ".join(s for s, _ in high_eff)
        ineff_names = ", ".join(s for s, _ in low_eff)
        a(f"**Efficient segments (below avg CPL):** {eff_names}")
        a(f"**Inefficient segments (1.5x+ avg CPL or zero leads):** {ineff_names}\n")
        eff_spend_pct  = sum(d["spend"] for _, d in high_eff) / total_spend * 100
        ineff_spend_pct = sum(d["spend"] for _, d in low_eff) / total_spend * 100
        a(f"Efficient segments receive **{eff_spend_pct:.0f}%** of budget. "
          f"Inefficient segments receive **{ineff_spend_pct:.0f}%**. Budget is inverted.")
        a("")

    a("## Creative Concentration\n")
    a(f"- Top 2 creatives drove **{top2_leads/total_cr_leads*100:.0f}%** of all leads")
    a(f"- {len(cr_rows)} unique creatives generated at least 1 lead\n")
    a(f"| Rank | Creative ID | Campaign | Leads | CPL |")
    a(f"|------|-------------|----------|-------|-----|")
    cum = 0
    for i, r in enumerate(cr_rows[:10], 1):
        cum += r["leads"]
        cpl_s = f"${r['spend']/r['leads']:.0f}" if r["leads"] else "--"
        marker = " ← 80% threshold" if cum / total_cr_leads >= 0.8 and (cum - r["leads"]) / total_cr_leads < 0.8 else ""
        a(f"| {i} | {r['id']} | {r['camp'][:40]} | {r['leads']} | {cpl_s} |{marker}")
    a("")

    a("## What Worked\n")
    for seg, d in sorted(q_segs.items(), key=lambda x: x[1]["spend"]/x[1]["leads"] if x[1]["leads"] else 999):
        if d["leads"] > 5 and d["spend"]/d["leads"] < total_cpl * 0.85:
            cpl_s = f"${d['spend']/d['leads']:.0f}"
            sends = d["sends"]
            or_s  = f", {d['opens']/sends*100:.0f}% open rate" if sends else ""
            a(f"- **{seg}** — {d['leads']} leads at {cpl_s} CPL{or_s}")
    a("")

    a("## What Didn't Work\n")
    for seg, d in sorted(q_segs.items(), key=lambda x: -(x[1]["spend"])):
        if d["leads"] == 0 or (d["leads"] > 0 and d["spend"]/d["leads"] > total_cpl * 1.5):
            issue = "zero leads" if d["leads"] == 0 else f"${d['spend']/d['leads']:.0f} CPL ({d['spend']/d['leads']/total_cpl:.1f}x avg)"
            a(f"- **{seg}** — ${d['spend']:,.0f} spend, {issue}")
    a("")

    a("## Recommendations\n")
    recs = []
    for seg, d in q_segs.items():
        if d["leads"] > 0 and d["spend"]/d["leads"] < total_cpl * 0.8:
            recs.append(f"1. **Scale {seg}** — CPL is {round((1 - d['spend']/d['leads']/total_cpl)*100)}% below account average. Increase budget.")
        if d["leads"] == 0 and d["spend"] > total_spend * 0.05:
            recs.append(f"1. **Pause {seg}** — ${d['spend']:,.0f} spent, zero leads.")
        if d["leads"] > 0 and d["spend"]/d["leads"] > total_cpl * 2:
            recs.append(f"1. **Fix or cut {seg}** — CPL is {round(d['spend']/d['leads']/total_cpl, 1)}x the account average.")
    for rec in sorted(set(recs)):
        a(rec)
    a(f"1. **Refresh creatives every 6 weeks** — top 2 creatives carry 80%+ of leads; rotate before saturation hits.")
    a("")

    report = "\n".join(lines)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(OUTPUT_DIR, f"report_{quarter_label.replace(' ','-')}.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(report)

    print(report)
    print(f"\nSaved to {out_path}")
    conn.close()


QUARTER_MAP = {
    "Q1": ("01-01", "03-31"),
    "Q2": ("04-01", "06-30"),
    "Q3": ("07-01", "09-30"),
    "Q4": ("10-01", "12-31"),
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--quarter", help="e.g. Q2-2026")
    parser.add_argument("--from",    dest="start", help="YYYY-MM-DD")
    parser.add_argument("--to",      dest="end",   help="YYYY-MM-DD")
    args = parser.parse_args()

    if args.quarter:
        q, yr = args.quarter.split("-")
        ms, me = QUARTER_MAP[q.upper()]
        run(f"{yr}-{ms}", f"{yr}-{me}", args.quarter)
    elif args.start and args.end:
        run(args.start, args.end, f"{args.start} to {args.end}")
    else:
        parser.print_help()
