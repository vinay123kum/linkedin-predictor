"""
LinkedIn Predictor — Data Sync
Pulls campaigns, creatives, and daily analytics from LinkedIn API into SQLite.
Run this directly or trigger via the dashboard's Sync Now button.
"""
import json
import os
import sqlite3
from datetime import date, timedelta

import requests

from config import (
    ACCOUNT_ID, ACCOUNT_URN, API_BASE, API_VERSION
)
from linkedin_oauth import load_token

DB_PATH = os.path.join(os.path.dirname(__file__), "dashboard", "linkedin.db")

enc = lambda u: u.replace(":", "%3A")


# ── Headers ───────────────────────────────────────────────────────────────────

def get_headers():
    token = load_token()
    return {
        "Authorization": f"Bearer {token}",
        "LinkedIn-Version": API_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }


# ── Database ──────────────────────────────────────────────────────────────────

def init_db(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS campaigns (
            id TEXT PRIMARY KEY,
            name TEXT,
            status TEXT,
            format TEXT,
            created_ms INTEGER,
            updated_ms INTEGER
        );
        CREATE TABLE IF NOT EXISTS campaign_daily (
            campaign_id TEXT,
            date TEXT,
            spend REAL,
            leads INTEGER,
            impressions INTEGER,
            sends INTEGER,
            opens INTEGER,
            action_clicks INTEGER,
            clicks INTEGER,
            PRIMARY KEY (campaign_id, date)
        );
        CREATE TABLE IF NOT EXISTS creatives (
            id TEXT PRIMARY KEY,
            campaign_id TEXT,
            status TEXT,
            content_urn TEXT
        );
        CREATE TABLE IF NOT EXISTS creative_daily (
            creative_id TEXT,
            date TEXT,
            spend REAL,
            leads INTEGER,
            impressions INTEGER,
            sends INTEGER,
            opens INTEGER,
            clicks INTEGER,
            PRIMARY KEY (creative_id, date)
        );
        CREATE TABLE IF NOT EXISTS sync_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            synced_at TEXT
        );
    """)
    # Backward-compat migrations
    for col, typ in [("clicks", "INTEGER"), ("action_clicks", "INTEGER")]:
        try:
            conn.execute(f"ALTER TABLE campaign_daily ADD COLUMN {col} {typ} DEFAULT 0")
        except Exception:
            pass
    conn.commit()


# ── Campaigns ─────────────────────────────────────────────────────────────────

def fetch_campaigns(headers):
    rows, start = [], 0
    while True:
        r = requests.get(
            f"{API_BASE}/adAccounts/{ACCOUNT_ID}/adCampaigns?q=search&count=100&start={start}",
            headers=headers, timeout=60,
        )
        r.raise_for_status()
        body = r.json()
        elems = body.get("elements", [])
        rows.extend(elems)
        if not any(l.get("rel") == "next" for l in body.get("paging", {}).get("links") or []):
            break
        start += len(elems) or 100
    return rows


def store_campaigns(conn, rows):
    for c in rows:
        stamps = c.get("changeAuditStamps", {})
        conn.execute(
            "INSERT OR REPLACE INTO campaigns VALUES (?,?,?,?,?,?)",
            (
                str(c["id"]),
                c.get("name"),
                c.get("status"),
                c.get("format"),
                stamps.get("created", {}).get("time"),
                stamps.get("lastModified", {}).get("time"),
            ),
        )
    conn.commit()
    print(f"  Stored {len(rows)} campaigns")


# ── Campaign Analytics ────────────────────────────────────────────────────────

def fetch_campaign_analytics(headers, start_date, end_date):
    s, e = start_date, end_date
    url = (
        f"{API_BASE}/adAnalytics?q=analytics&pivot=CAMPAIGN&timeGranularity=DAILY"
        f"&dateRange=(start:(year:{s.year},month:{s.month},day:{s.day}),"
        f"end:(year:{e.year},month:{e.month},day:{e.day}))"
        f"&fields=pivotValues,dateRange,costInUsd,externalWebsiteConversions,"
        f"oneClickLeads,impressions,clicks,sends,opens,actionClicks"
        f"&accounts=List({enc(ACCOUNT_URN)})"
        f"&count=1000"
    )
    r = requests.get(url, headers=headers, timeout=120)
    r.raise_for_status()
    return r.json().get("elements", [])


def store_campaign_analytics(conn, elements):
    count = 0
    for e in elements:
        pv = e.get("pivotValues", [])
        dr = e.get("dateRange", {})
        if not pv or not dr.get("start"):
            continue
        cid = str(pv[0].split(":")[-1])
        s = dr["start"]
        dt = f"{s['year']}-{s['month']:02d}-{s['day']:02d}"
        conn.execute(
            "INSERT OR REPLACE INTO campaign_daily VALUES (?,?,?,?,?,?,?,?,?)",
            (
                cid, dt,
                float(e.get("costInUsd") or 0),
                int(e.get("oneClickLeads") or 0) + int(e.get("externalWebsiteConversions") or 0),
                int(e.get("impressions") or 0),
                int(e.get("sends") or 0),
                int(e.get("opens") or 0),
                int(e.get("actionClicks") or 0),
                int(e.get("clicks") or 0),
            ),
        )
        count += 1
    conn.commit()
    print(f"  Stored {count} campaign daily rows")


# ── Creatives ─────────────────────────────────────────────────────────────────

def fetch_creatives(headers, campaign_ids):
    all_creatives = []
    for cid in campaign_ids:
        camp_urn = f"urn:li:sponsoredCampaign:{cid}"
        url = (
            f"{API_BASE}/adAccounts/{ACCOUNT_ID}/creatives"
            f"?q=criteria&campaigns=List({enc(camp_urn)})&count=50"
        )
        r = requests.get(url, headers=headers, timeout=30)
        if r.status_code != 200:
            continue
        all_creatives.extend(r.json().get("elements", []))
    return all_creatives


def store_creatives(conn, rows):
    for cr in rows:
        urn = cr.get("id", "")
        cid_str = urn.split(":")[-1] if urn else None
        if not cid_str:
            continue
        camp_urn = cr.get("campaign", "")
        camp_id = str(camp_urn.split(":")[-1]) if camp_urn else None
        conn.execute(
            "INSERT OR REPLACE INTO creatives VALUES (?,?,?,?)",
            (cid_str, camp_id, cr.get("status"), cr.get("content")),
        )
    conn.commit()
    print(f"  Stored {len(rows)} creatives")


# ── Creative Analytics ────────────────────────────────────────────────────────

def fetch_creative_analytics(headers, start_date, end_date):
    s, e = start_date, end_date
    url = (
        f"{API_BASE}/adAnalytics?q=analytics&pivot=CREATIVE&timeGranularity=DAILY"
        f"&dateRange=(start:(year:{s.year},month:{s.month},day:{s.day}),"
        f"end:(year:{e.year},month:{e.month},day:{e.day}))"
        f"&fields=pivotValues,dateRange,costInUsd,oneClickLeads,impressions,clicks,sends,opens"
        f"&accounts=List({enc(ACCOUNT_URN)})"
        f"&count=1000"
    )
    r = requests.get(url, headers=headers, timeout=120)
    r.raise_for_status()
    return r.json().get("elements", [])


def store_creative_analytics(conn, elements):
    count = 0
    for e in elements:
        pv = e.get("pivotValues", [])
        dr = e.get("dateRange", {})
        if not pv or not dr.get("start"):
            continue
        cid = str(pv[0].split(":")[-1])
        s = dr["start"]
        dt = f"{s['year']}-{s['month']:02d}-{s['day']:02d}"
        conn.execute(
            "INSERT OR REPLACE INTO creative_daily VALUES (?,?,?,?,?,?,?,?)",
            (
                cid, dt,
                float(e.get("costInUsd") or 0),
                int(e.get("oneClickLeads") or 0),
                int(e.get("impressions") or 0),
                int(e.get("sends") or 0),
                int(e.get("opens") or 0),
                int(e.get("clicks") or 0),
            ),
        )
        count += 1
    conn.commit()
    print(f"  Stored {count} creative daily rows")


# ── Main ──────────────────────────────────────────────────────────────────────

def run_sync(days_back=30):
    from datetime import datetime
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)
    headers = get_headers()

    print("Fetching campaigns...")
    campaigns = fetch_campaigns(headers)
    store_campaigns(conn, campaigns)

    end   = date.today()
    start = end - timedelta(days=days_back)
    print(f"Fetching campaign analytics {start} to {end}...")
    camp_analytics = fetch_campaign_analytics(headers, start, end)
    store_campaign_analytics(conn, camp_analytics)

    print("Fetching creatives...")
    camp_ids = [c["id"] for c in campaigns if c.get("status") in ("ACTIVE", "PAUSED")]
    creatives = fetch_creatives(headers, camp_ids)
    store_creatives(conn, creatives)

    print("Fetching creative analytics...")
    cr_analytics = fetch_creative_analytics(headers, start, end)
    store_creative_analytics(conn, cr_analytics)

    conn.execute("INSERT INTO sync_log (synced_at) VALUES (?)", (datetime.now().isoformat(),))
    conn.commit()
    conn.close()
    print("Sync complete.")


if __name__ == "__main__":
    run_sync()
