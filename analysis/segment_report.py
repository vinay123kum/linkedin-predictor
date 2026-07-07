"""
Segment Report — per-segment performance breakdown.
Usage: python analysis/segment_report.py --from 2026-04-01 --to 2026-06-30
"""
import argparse
import os
import re
import sqlite3
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import SEGMENTS

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "dashboard", "linkedin.db")


def get_segment(name):
    for seg, keywords in SEGMENTS.items():
        for kw in keywords:
            if kw.lower() in name.lower():
                return seg
    return "Other"


def run(start_str, end_str):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT c.name, c.format,
               CAST(SUM(d.spend) AS REAL) spend,
               CAST(SUM(d.leads) AS INTEGER) leads,
               CAST(SUM(d.impressions) AS INTEGER) imps,
               CAST(SUM(d.sends) AS INTEGER) sends,
               CAST(SUM(d.opens) AS INTEGER) opens
        FROM campaign_daily d
        JOIN campaigns c ON c.id = d.campaign_id
        WHERE d.date >= ? AND d.date <= ?
        GROUP BY c.id
        HAVING SUM(d.spend) > 0 OR SUM(d.sends) > 0
    """, (start_str, end_str)).fetchall()

    # Aggregate by segment
    segs = {}
    for r in rows:
        seg = get_segment(r["name"])
        if seg not in segs:
            segs[seg] = {"spend": 0, "leads": 0, "imps": 0, "sends": 0, "opens": 0}
        segs[seg]["spend"]  += r["spend"] or 0
        segs[seg]["leads"]  += r["leads"] or 0
        segs[seg]["imps"]   += r["imps"] or 0
        segs[seg]["sends"]  += r["sends"] or 0
        segs[seg]["opens"]  += r["opens"] or 0

    total_spend = sum(s["spend"] for s in segs.values()) or 1
    total_leads = sum(s["leads"] for s in segs.values())

    print(f"\n{'='*80}")
    print(f"  SEGMENT REPORT  |  {start_str} to {end_str}")
    print(f"{'='*80}")
    print(f"{'Segment':<12} {'Spend':>10} {'Leads':>7} {'CPL':>8} {'Spend%':>8} {'Leads%':>8}  Notes")
    print(f"{'-'*80}")

    for seg, d in sorted(segs.items(), key=lambda x: -x[1]["spend"]):
        spend  = d["spend"]
        leads  = d["leads"]
        sends  = d["sends"]
        opens  = d["opens"]
        cpl    = spend / leads if leads else None
        cpl_s  = f"${cpl:,.0f}" if cpl else "--"
        sp_pct = spend / total_spend * 100
        ld_pct = leads / total_leads * 100 if total_leads else 0
        note   = ""
        if sends:
            or_pct = opens / sends * 100 if sends else 0
            note   = f"InMail {sends:,} sends {or_pct:.0f}%OR"
        else:
            note = f"{d['imps']:,} imps"
        print(f"{seg:<12} ${spend:>9,.0f} {leads:>7} {cpl_s:>8} {sp_pct:>7.0f}% {ld_pct:>7.0f}%  {note}")

    print(f"{'-'*80}")
    print(f"{'TOTAL':<12} ${total_spend:>9,.0f} {total_leads:>7}")
    print()

    # Creative concentration
    cr_rows = conn.execute("""
        SELECT cr.id, c.name camp_name,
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
    """, (start_str, end_str)).fetchall()

    total_cr_leads = sum(r["leads"] for r in cr_rows) or 1
    top2_leads     = sum(r["leads"] for r in cr_rows[:2])
    top5_leads     = sum(r["leads"] for r in cr_rows[:5])

    print(f"{'='*80}")
    print(f"  CREATIVE CONCENTRATION")
    print(f"{'='*80}")
    print(f"  Top 2 creatives: {top2_leads} leads ({top2_leads/total_cr_leads*100:.0f}% of total)")
    print(f"  Top 5 creatives: {top5_leads} leads ({top5_leads/total_cr_leads*100:.0f}% of total)")
    print()
    print(f"{'Rank':<5} {'Creative ID':<14} {'Campaign':<45} {'Leads':>6} {'CPL':>8} {'Sends':>8}")
    print(f"{'-'*80}")
    for i, r in enumerate(cr_rows[:10], 1):
        cpl = r["spend"] / r["leads"] if r["leads"] else None
        cpl_s = f"${cpl:.0f}" if cpl else "--"
        sends_s = f"{r['sends']:,}" if r["sends"] else "--"
        print(f"{i:<5} {r['id']:<14} {r['camp_name'][:45]:<45} {r['leads']:>6} {cpl_s:>8} {sends_s:>8}")
    print()

    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LinkedIn Predictor — Segment Report")
    parser.add_argument("--from", dest="start", default="2026-04-01", help="Start date YYYY-MM-DD")
    parser.add_argument("--to",   dest="end",   default=date.today().isoformat(), help="End date YYYY-MM-DD")
    args = parser.parse_args()
    run(args.start, args.end)
