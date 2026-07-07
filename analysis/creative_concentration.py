"""
Creative Concentration Report
Answers: "Which creatives are carrying the account? Which are dead weight?"
Usage: python analysis/creative_concentration.py --days 30
"""
import argparse
import os
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "dashboard", "linkedin.db")


def run(days):
    end   = date.today().isoformat()
    start = (date.today() - timedelta(days=days)).isoformat()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    rows = conn.execute("""
        SELECT cr.id, c.name camp_name, c.format,
               CAST(SUM(d.spend)       AS REAL)    spend,
               CAST(SUM(d.leads)       AS INTEGER) leads,
               CAST(SUM(d.impressions) AS INTEGER) imps,
               CAST(SUM(d.sends)       AS INTEGER) sends,
               CAST(SUM(d.opens)       AS INTEGER) opens
        FROM creative_daily d
        JOIN creatives cr ON cr.id = d.creative_id
        JOIN campaigns c ON c.id = cr.campaign_id
        WHERE d.date >= ? AND d.date <= ?
        GROUP BY cr.id
        HAVING SUM(d.spend) > 0 OR SUM(d.sends) > 0
        ORDER BY SUM(d.leads) DESC, SUM(d.spend) DESC
    """, (start, end)).fetchall()

    total_leads = sum(r["leads"] for r in rows) or 1
    total_spend = sum(r["spend"] for r in rows) or 1

    print(f"\n{'='*90}")
    print(f"  CREATIVE CONCENTRATION  |  Last {days} days ({start} to {end})")
    print(f"{'='*90}")

    # Working creatives
    working = [r for r in rows if r["leads"] > 0]
    dead    = [r for r in rows if r["leads"] == 0 and (r["spend"] or 0) > 50]

    print(f"\n  WORKING CREATIVES ({len(working)} of {len(rows)} total have leads)\n")
    cum_leads = 0
    print(f"  {'#':<3} {'Creative':<14} {'Campaign':<40} {'Leads':>6} {'%Total':>7} {'Cumul':>7} {'CPL':>7} {'Sends/OR':>12}")
    print(f"  {'-'*90}")
    for i, r in enumerate(working, 1):
        cum_leads += r["leads"]
        cpl   = r["spend"] / r["leads"] if r["leads"] else None
        cpl_s = f"${cpl:.0f}" if cpl else "--"
        sends = r["sends"] or 0
        opens = r["opens"] or 0
        vol_s = f"{sends:,}s {opens/sends*100:.0f}%OR" if sends else f"{r['imps']:,}imps"
        print(f"  {i:<3} {r['id']:<14} {r['camp_name'][:40]:<40} {r['leads']:>6} "
              f"{r['leads']/total_leads*100:>6.0f}% {cum_leads/total_leads*100:>6.0f}% "
              f"{cpl_s:>7} {vol_s:>12}")
        if cum_leads / total_leads >= 0.8 and i < len(working):
            print(f"  {'--- 80% of leads above this line ---':^90}")

    print(f"\n  DEAD WEIGHT — Spend with zero leads ({len(dead)} creatives)\n")
    if dead:
        for r in dead:
            print(f"  Creative {r['id']} | {r['camp_name'][:45]} | ${r['spend']:.0f} spend | "
                  f"{r['sends']:,} sends | 0 leads  ← PAUSE")
    else:
        print("  None — all active creatives are generating leads.")

    print()
    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=30, help="Lookback window in days")
    args = parser.parse_args()
    run(args.days)
