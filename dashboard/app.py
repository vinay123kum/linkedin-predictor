import sys
import os
sys.path.insert(0, '.')

import csv
import sqlite3
import subprocess
from datetime import date, timedelta
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

DB_PATH = os.environ.get('LINKEDIN_DB') or os.path.join(os.path.dirname(__file__), 'linkedin.db')
STATIC_DIR = os.path.join(os.path.dirname(__file__), 'static')
FORECAST_CSV = os.path.join(
    os.path.dirname(__file__), '..', 'data', 'forecast.csv'
)

app = FastAPI(title="LinkedIn Predictor Dashboard")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

INMAIL_FORMATS = {"MESSAGE_AD", "SPONSORED_INMAIL", "SPONSORED_INMAILS"}


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/overview")
def overview():
    conn = get_conn()
    today = date.today()

    def period_stats(days, offset=0):
        end = (today - timedelta(days=offset)).isoformat()
        start = (today - timedelta(days=offset + days - 1)).isoformat()
        row = conn.execute(
            "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads FROM campaign_daily WHERE date BETWEEN ? AND ?",
            (start, end)
        ).fetchone()
        spend = row["spend"]
        leads = row["leads"]
        cpl = round(spend / leads, 2) if leads > 0 else 0
        return spend, leads, cpl

    spend_7d, leads_7d, cpl_7d = period_stats(7)
    spend_14d, leads_14d, cpl_14d = period_stats(14)

    active = conn.execute("SELECT COUNT(*) as c FROM campaigns WHERE status='ACTIVE'").fetchone()["c"]
    last_sync = conn.execute("SELECT synced_at FROM sync_log ORDER BY id DESC LIMIT 1").fetchone()
    last_sync_str = last_sync["synced_at"] if last_sync else "Never"

    conn.close()
    return {
        "spend_7d": round(spend_7d, 2),
        "leads_7d": leads_7d,
        "cpl_7d": cpl_7d,
        "spend_14d": round(spend_14d, 2),
        "leads_14d": leads_14d,
        "cpl_14d": cpl_14d,
        "active_campaigns": active,
        "last_sync": last_sync_str
    }


@app.get("/api/campaigns")
def campaigns():
    conn = get_conn()
    today = date.today()

    def campaign_period(campaign_id, days, offset=0):
        end = (today - timedelta(days=offset)).isoformat()
        start = (today - timedelta(days=offset + days - 1)).isoformat()
        row = conn.execute(
            "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads, "
            "COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens "
            "FROM campaign_daily WHERE campaign_id=? AND date BETWEEN ? AND ?",
            (campaign_id, start, end)
        ).fetchone()
        return row

    rows = conn.execute("SELECT * FROM campaigns ORDER BY created_ms DESC").fetchall()
    result = []
    for c in rows:
        cid = c["id"]
        r7 = campaign_period(cid, 7)
        r_prior = campaign_period(cid, 7, offset=7)

        spend_7d = r7["spend"]
        leads_7d = r7["leads"]
        sends_7d = r7["sends"]
        opens_7d = r7["opens"]
        cpl_7d = round(spend_7d / leads_7d, 2) if leads_7d > 0 else 0

        spend_p7d = r_prior["spend"]
        leads_p7d = r_prior["leads"]
        cpl_p7d = round(spend_p7d / leads_p7d, 2) if leads_p7d > 0 else 0

        or_7d = round(opens_7d / sends_7d * 100, 1) if sends_7d > 0 else 0

        if cpl_p7d > 0 and cpl_7d > 0:
            if cpl_7d < cpl_p7d * 0.85:
                trend_label = "improving"
            elif cpl_7d > cpl_p7d * 1.25:
                trend_label = "declining"
            else:
                trend_label = "stable"
        else:
            trend_label = "stable"

        cpl_trend_pct = round((cpl_7d - cpl_p7d) / cpl_p7d * 100, 1) if cpl_p7d > 0 else 0

        result.append({
            "id": cid,
            "name": c["name"],
            "status": c["status"],
            "format": c["format"],
            "spend_7d": round(spend_7d, 2),
            "leads_7d": leads_7d,
            "cpl_7d": cpl_7d,
            "spend_p7d": round(spend_p7d, 2),
            "leads_p7d": leads_p7d,
            "cpl_p7d": cpl_p7d,
            "cpl_trend_pct": cpl_trend_pct,
            "sends_7d": sends_7d,
            "opens_7d": opens_7d,
            "or_7d": or_7d,
            "trend_label": trend_label
        })

    conn.close()
    return result


@app.get("/api/creatives")
def creatives():
    conn = get_conn()
    today = date.today()
    end_7d = today.isoformat()
    start_7d = (today - timedelta(days=6)).isoformat()

    rows = conn.execute("""
        SELECT cr.id, cr.campaign_id, cr.content_urn,
               c.name as campaign_name, c.format as campaign_format
        FROM creatives cr
        LEFT JOIN campaigns c ON c.id = cr.campaign_id
    """).fetchall()

    result = []
    for cr in rows:
        cid = cr["id"]
        is_inmail = cr["campaign_format"] in INMAIL_FORMATS if cr["campaign_format"] else False

        lifetime = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens, "
            "COALESCE(SUM(leads),0) as leads, COALESCE(SUM(spend),0) as spend, "
            "COALESCE(SUM(impressions),0) as imps FROM creative_daily WHERE creative_id=?",
            (cid,)
        ).fetchone()

        period_7d = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens, "
            "COALESCE(SUM(impressions),0) as imps FROM creative_daily "
            "WHERE creative_id=? AND date BETWEEN ? AND ?",
            (cid, start_7d, end_7d)
        ).fetchone()

        sends_lifetime = lifetime["sends"]
        opens_lifetime = lifetime["opens"]
        leads_lifetime = lifetime["leads"]
        spend_lifetime = lifetime["spend"]
        imps_lifetime = lifetime["imps"]
        sends_7d = period_7d["sends"]
        opens_7d = period_7d["opens"]
        imps_7d = period_7d["imps"]

        or_lifetime = round(opens_lifetime / sends_lifetime * 100, 1) if sends_lifetime > 0 else 0
        or_7d = round(opens_7d / sends_7d * 100, 1) if sends_7d > 0 else 0
        cpl_lifetime = round(spend_lifetime / leads_lifetime, 2) if leads_lifetime > 0 else 0

        if is_inmail:
            fatigue_score = min(100, int(sends_lifetime / 200))
        else:
            fatigue_score = min(100, int(imps_lifetime / 1000))

        if fatigue_score >= 90:
            fatigue_label = "Urgent"
        elif fatigue_score >= 70:
            fatigue_label = "Refresh Soon"
        elif fatigue_score >= 40:
            fatigue_label = "Monitor"
        else:
            fatigue_label = "Fresh"

        result.append({
            "id": cid,
            "campaign_id": cr["campaign_id"],
            "campaign_name": cr["campaign_name"] or "",
            "content_urn": cr["content_urn"],
            "sends_lifetime": sends_lifetime,
            "sends_7d": sends_7d,
            "opens_lifetime": opens_lifetime,
            "or_lifetime": or_lifetime,
            "or_7d": or_7d,
            "leads_lifetime": leads_lifetime,
            "spend_lifetime": round(spend_lifetime, 2),
            "cpl_lifetime": cpl_lifetime,
            "imps_lifetime": imps_lifetime,
            "imps_7d": imps_7d,
            "fatigue_score": fatigue_score,
            "fatigue_label": fatigue_label,
            "is_inmail": is_inmail
        })

    conn.close()
    return result


@app.get("/api/predictions")
def predictions():
    conn = get_conn()
    today = date.today()
    alerts = []

    # 1. InMail saturation ETA
    inmail_campaigns = conn.execute(
        "SELECT id FROM campaigns WHERE format IN ('MESSAGE_AD','SPONSORED_INMAIL')"
    ).fetchall()
    inmail_ids = {r["id"] for r in inmail_campaigns}

    creative_rows = conn.execute("SELECT id, campaign_id FROM creatives").fetchall()
    for cr in creative_rows:
        cid = cr["id"]
        camp_id = cr["campaign_id"]
        if camp_id not in inmail_ids:
            continue

        lifetime_sends = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as s FROM creative_daily WHERE creative_id=?", (cid,)
        ).fetchone()["s"]

        start_7d = (today - timedelta(days=6)).isoformat()
        sends_7d = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as s FROM creative_daily WHERE creative_id=? AND date >= ?",
            (cid, start_7d)
        ).fetchone()["s"]

        avg_spd = sends_7d / 7.0 if sends_7d > 0 else 0
        if avg_spd > 0:
            days_to_sat = (20000 - lifetime_sends) / avg_spd
            if days_to_sat < 14:
                camp = conn.execute("SELECT name FROM campaigns WHERE id=?", (camp_id,)).fetchone()
                camp_name = camp["name"] if camp else camp_id
                alerts.append({
                    "type": "saturation",
                    "severity": "critical",
                    "message": f"Creative {cid} in '{camp_name}' will saturate in ~{max(0, int(days_to_sat))} days ({int(lifetime_sends):,} of 20,000 sends used)",
                    "campaign_id": camp_id
                })

    # 2. CPL trend alerts
    camp_rows = conn.execute("SELECT id, name FROM campaigns WHERE status='ACTIVE'").fetchall()
    for c in camp_rows:
        cid = c["id"]
        end_7d = today.isoformat()
        start_7d = (today - timedelta(days=6)).isoformat()
        end_p7d = (today - timedelta(days=7)).isoformat()
        start_p7d = (today - timedelta(days=13)).isoformat()

        r7 = conn.execute(
            "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads "
            "FROM campaign_daily WHERE campaign_id=? AND date BETWEEN ? AND ?",
            (cid, start_7d, end_7d)
        ).fetchone()
        rp = conn.execute(
            "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads "
            "FROM campaign_daily WHERE campaign_id=? AND date BETWEEN ? AND ?",
            (cid, start_p7d, end_p7d)
        ).fetchone()

        cpl_7d = r7["spend"] / r7["leads"] if r7["leads"] > 0 else 0
        cpl_p7d = rp["spend"] / rp["leads"] if rp["leads"] > 0 else 0

        if cpl_p7d > 0 and cpl_7d > cpl_p7d * 1.25:
            pct = round((cpl_7d - cpl_p7d) / cpl_p7d * 100)
            alerts.append({
                "type": "cpl_rise",
                "severity": "warning",
                "message": f"Campaign '{c['name']}': CPL rose {pct}% vs prior 7 days (${cpl_7d:.2f} vs ${cpl_p7d:.2f})",
                "campaign_id": cid
            })

    # 3. OR decay for InMail creatives
    for cr in creative_rows:
        cid = cr["id"]
        camp_id = cr["campaign_id"]
        if camp_id not in inmail_ids:
            continue

        lifetime = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens "
            "FROM creative_daily WHERE creative_id=?",
            (cid,)
        ).fetchone()

        start_7d = (today - timedelta(days=6)).isoformat()
        period_7d = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens "
            "FROM creative_daily WHERE creative_id=? AND date >= ?",
            (cid, start_7d)
        ).fetchone()

        or_lifetime = lifetime["opens"] / lifetime["sends"] * 100 if lifetime["sends"] > 0 else 0
        or_7d = period_7d["opens"] / period_7d["sends"] * 100 if period_7d["sends"] > 0 else 0

        if or_lifetime > 0 and (or_lifetime - or_7d) > 8:
            camp = conn.execute("SELECT name FROM campaigns WHERE id=?", (camp_id,)).fetchone()
            camp_name = camp["name"] if camp else camp_id
            alerts.append({
                "type": "or_decay",
                "severity": "warning",
                "message": f"Creative {cid} in '{camp_name}': OR dropped {round(or_lifetime - or_7d, 1)} ppts (lifetime {or_lifetime:.1f}% vs 7d {or_7d:.1f}%)",
                "campaign_id": camp_id
            })

    # 4. Zero-lead creatives burning spend
    for cr in creative_rows:
        cid = cr["id"]
        row = conn.execute(
            "SELECT COALESCE(SUM(sends),0) as sends, COALESCE(SUM(leads),0) as leads, "
            "COALESCE(SUM(spend),0) as spend FROM creative_daily WHERE creative_id=?",
            (cid,)
        ).fetchone()
        if row["sends"] > 1500 and row["leads"] == 0:
            camp = conn.execute("SELECT name FROM campaigns WHERE id=?", (cr["campaign_id"],)).fetchone()
            camp_name = camp["name"] if camp else cr["campaign_id"]
            alerts.append({
                "type": "zero_leads",
                "severity": "critical",
                "message": f"Creative {cid} in '{camp_name}': {int(row['sends']):,} sends, ${row['spend']:.2f} spent — zero leads. Consider pausing.",
                "campaign_id": cr["campaign_id"]
            })

    # 5. Active campaigns with no delivery
    start_7d = (today - timedelta(days=6)).isoformat()
    for c in conn.execute("SELECT id, name FROM campaigns WHERE status='ACTIVE'").fetchall():
        spend_7d = conn.execute(
            "SELECT COALESCE(SUM(spend),0) as s FROM campaign_daily WHERE campaign_id=? AND date >= ?",
            (c["id"], start_7d)
        ).fetchone()["s"]
        if spend_7d == 0:
            alerts.append({
                "type": "no_delivery",
                "severity": "info",
                "message": f"Campaign '{c['name']}' is ACTIVE but had $0 spend in the last 7 days — check delivery settings.",
                "campaign_id": c["id"]
            })

    conn.close()
    return alerts


def _load_model_forecast():
    """Map campaign_id -> ML model forecast row from data/forecast.csv (if present)."""
    out = {}
    if not os.path.exists(FORECAST_CSV):
        return out
    try:
        with open(FORECAST_CSV, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out[str(row["campaign_id"])] = row
    except Exception:
        pass
    return out


@app.get("/api/forecast")
def forecast():
    """Next-7-day forecast per active campaign.

    Headline numbers use the naive persistence baseline (next-7d == last-7d),
    computed live from the DB — this is the validated best predictor for this
    account. The LightGBM model's numbers are attached as 'model_*' for
    reference only (they currently underperform the baseline).
    """
    conn = get_conn()
    today = date.today()
    model_fc = _load_model_forecast()

    def period(campaign_id, days, offset=0):
        end = (today - timedelta(days=offset)).isoformat()
        start = (today - timedelta(days=offset + days - 1)).isoformat()
        return conn.execute(
            "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads, "
            "COALESCE(SUM(impressions),0) as impressions, COALESCE(SUM(clicks),0) as clicks, "
            "COALESCE(SUM(sends),0) as sends, COALESCE(SUM(opens),0) as opens, "
            "COUNT(DISTINCT CASE WHEN spend>0 THEN date END) as active_days "
            "FROM campaign_daily WHERE campaign_id=? AND date BETWEEN ? AND ?",
            (campaign_id, start, end)
        ).fetchone()

    rows = conn.execute("SELECT id, name, format FROM campaigns WHERE status='ACTIVE'").fetchall()
    result = []
    for c in rows:
        cid = c["id"]
        r7 = period(cid, 7)
        rp = period(cid, 7, offset=7)
        spend_7d, leads_7d, active_days = r7["spend"], r7["leads"], r7["active_days"]
        if spend_7d <= 0:
            continue

        leads_p7d = rp["leads"]
        cpl_7d = round(spend_7d / leads_7d, 2) if leads_7d > 0 else None

        # Efficiency metrics over last 7d (projected forward via persistence).
        imps, clk = r7["impressions"], r7["clicks"]
        sends, opens = r7["sends"], r7["opens"]
        ctr = round(clk / imps * 100, 2) if imps > 0 else None
        cpc = round(spend_7d / clk, 2) if clk > 0 else None
        cpm = round(spend_7d / imps * 1000, 2) if imps > 0 else None
        cvr = round(leads_7d / clk * 100, 2) if clk > 0 else None   # lead conv. rate from clicks
        open_rate = round(min(opens / sends * 100, 100.0), 1) if sends > 0 else None

        # Naive persistence forecast: next 7d ~= last 7d.
        f_leads = leads_7d
        f_spend = round(spend_7d, 2)
        f_cpl = cpl_7d

        # Trend vs prior 7d (lead volume).
        if leads_p7d > 0:
            lead_delta_pct = round((leads_7d - leads_p7d) / leads_p7d * 100)
        else:
            lead_delta_pct = None

        # Confidence from how consistently it delivered over the last 14 days.
        days_14 = period(cid, 14)["active_days"]
        confidence = "high" if days_14 >= 10 else "medium" if days_14 >= 5 else "low"

        # Simple recommendation.
        if leads_7d == 0:
            rec, rec_kind = "Pause — burning spend, no leads", "danger"
        elif lead_delta_pct is not None and cpl_7d and leads_p7d > 0 and \
                lead_delta_pct >= 20 and (rp["leads"] and cpl_7d <= (rp["spend"] / rp["leads"]) * 1.1):
            rec, rec_kind = "Scale — efficient growth", "good"
        elif leads_p7d > 0 and leads_7d > 0 and cpl_7d and (rp["spend"] / rp["leads"]) > 0 and \
                cpl_7d > (rp["spend"] / rp["leads"]) * 1.25:
            rec, rec_kind = "Optimize — CPL climbing", "warn"
        else:
            rec, rec_kind = "Hold — steady", "neutral"

        m = model_fc.get(str(cid), {})

        def _f(v):
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        result.append({
            "id": cid,
            "name": c["name"],
            "format": c["format"],
            "spend_7d": round(spend_7d, 2),
            "leads_7d": leads_7d,
            "cpl_7d": cpl_7d,
            "forecast_leads_next_7d": f_leads,
            "forecast_spend_next_7d": f_spend,
            "forecast_cpl_next_7d": f_cpl,
            "ctr": ctr,
            "cpc": cpc,
            "cpm": cpm,
            "cvr": cvr,
            "open_rate": open_rate,
            "lead_delta_pct": lead_delta_pct,
            "confidence": confidence,
            "recommendation": rec,
            "rec_kind": rec_kind,
            "model_conv_next_7d": _f(m.get("model_conv_next_7d")),
            "model_cpl_next_7d": _f(m.get("model_cpl_next_7d")),
        })

    conn.close()
    result.sort(key=lambda x: x["forecast_leads_next_7d"], reverse=True)
    return result


@app.get("/api/creative_forecast")
def creative_forecast():
    """Forward-looking creative fatigue: current fatigue, projected fatigue in 7
    days (at current velocity), and ETA until each creative hits saturation.

    Saturation caps mirror the fatigue scoring: InMail = 20,000 sends,
    Sponsored Content = 100,000 impressions (score 100 = saturated).
    """
    conn = get_conn()
    today = date.today()
    start_7d = (today - timedelta(days=6)).isoformat()

    life = conn.execute(
        "SELECT cr.id, c.name camp, COALESCE(SUM(cd.sends),0) sends, "
        "COALESCE(SUM(cd.impressions),0) imps, COALESCE(SUM(cd.leads),0) leads "
        "FROM creatives cr JOIN campaigns c ON c.id = cr.campaign_id "
        "JOIN creative_daily cd ON cd.creative_id = cr.id GROUP BY cr.id"
    ).fetchall()
    recent = {r["id"]: r for r in conn.execute(
        "SELECT cr.id, COALESCE(SUM(cd.sends),0) sends, COALESCE(SUM(cd.impressions),0) imps "
        "FROM creatives cr JOIN creative_daily cd ON cd.creative_id = cr.id "
        "WHERE cd.date >= ? GROUP BY cr.id", (start_7d,)
    ).fetchall()}

    def label(score):
        return ("Urgent" if score >= 90 else "Refresh Soon" if score >= 70
                else "Monitor" if score >= 40 else "Fresh")

    out = []
    for r in life:
        is_inmail = r["sends"] > 0
        cap = 20000 if is_inmail else 100000
        life_vol = r["sends"] if is_inmail else r["imps"]
        rec = recent.get(r["id"])
        vol_7d = (rec["sends"] if is_inmail else rec["imps"]) if rec else 0
        if vol_7d <= 0:                       # only forecast live creatives
            continue
        velocity = vol_7d / 7.0
        fatigue_now = min(100, round(life_vol * 100 / cap))
        fatigue_7d = min(100, round((life_vol + vol_7d) * 100 / cap))
        eta_sat = round((cap - life_vol) / velocity) if velocity > 0 and life_vol < cap else 0

        if fatigue_7d >= 90 or eta_sat <= 7:
            action, kind = "Refresh now — saturating", "danger"
        elif fatigue_7d >= 70 or eta_sat <= 14:
            action, kind = "Queue replacement", "warn"
        elif fatigue_7d >= 40:
            action, kind = "Monitor", "neutral"
        else:
            action, kind = "Healthy", "good"

        out.append({
            "creative_id": r["id"],
            "campaign_name": r["camp"],
            "is_inmail": is_inmail,
            "unit": "sends" if is_inmail else "imps",
            "vol_lifetime": life_vol,
            "vol_7d": vol_7d,
            "per_day": round(velocity),
            "leads": r["leads"],
            "fatigue_now": fatigue_now,
            "fatigue_7d": fatigue_7d,
            "label_now": label(fatigue_now),
            "label_7d": label(fatigue_7d),
            "eta_saturation_days": eta_sat,
            "action": action,
            "action_kind": kind,
        })

    conn.close()
    out.sort(key=lambda x: (-x["fatigue_7d"], x["eta_saturation_days"] or 9999))
    return out


@app.get("/api/account_trend")
def account_trend(days: int = 30):
    """Account-wide daily spend / leads / CPL for the trend chart."""
    conn = get_conn()
    today = date.today()
    dates = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]
    spend, leads, cpl = [], [], []
    for d in dates:
        row = conn.execute(
            "SELECT COALESCE(SUM(spend),0) s, COALESCE(SUM(leads),0) l "
            "FROM campaign_daily WHERE date=?", (d,)
        ).fetchone()
        s, l = row["s"], row["l"]
        spend.append(round(s, 2))
        leads.append(l)
        cpl.append(round(s / l, 2) if l > 0 else None)
    conn.close()
    return {"dates": dates, "spend": spend, "leads": leads, "cpl": cpl}


@app.get("/api/breakdown")
def breakdown():
    """Last-7d spend / leads / CPL split by campaign format (type)."""
    conn = get_conn()
    today = date.today()
    start = (today - timedelta(days=6)).isoformat()
    end = today.isoformat()
    rows = conn.execute(
        "SELECT c.format as fmt, COALESCE(SUM(cd.spend),0) spend, "
        "COALESCE(SUM(cd.leads),0) leads "
        "FROM campaign_daily cd JOIN campaigns c ON c.id = cd.campaign_id "
        "WHERE cd.date BETWEEN ? AND ? GROUP BY c.format",
        (start, end)
    ).fetchall()
    total = sum(r["spend"] for r in rows) or 1
    out = []
    for r in rows:
        if r["spend"] <= 0:
            continue
        out.append({
            "format": r["fmt"] or "Other",
            "spend": round(r["spend"], 2),
            "leads": r["leads"],
            "cpl": round(r["spend"] / r["leads"], 2) if r["leads"] > 0 else None,
            "pct_spend": round(r["spend"] / total * 100, 1),
        })
    out.sort(key=lambda x: x["spend"], reverse=True)
    conn.close()
    return out


@app.get("/api/daily")
def daily(days: int = 14):
    conn = get_conn()
    today = date.today()
    dates = [(today - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]

    camp_rows = conn.execute("SELECT id, name FROM campaigns WHERE status='ACTIVE'").fetchall()
    campaigns_data = []
    for c in camp_rows:
        daily_spend = []
        daily_cpl = []
        for d in dates:
            row = conn.execute(
                "SELECT COALESCE(SUM(spend),0) as spend, COALESCE(SUM(leads),0) as leads "
                "FROM campaign_daily WHERE campaign_id=? AND date=?",
                (c["id"], d)
            ).fetchone()
            sp = row["spend"]
            ld = row["leads"]
            daily_spend.append(round(sp, 2))
            daily_cpl.append(round(sp / ld, 2) if ld > 0 else 0)

        if sum(daily_spend) > 0:
            campaigns_data.append({
                "name": c["name"],
                "daily_spend": daily_spend,
                "daily_cpl": daily_cpl
            })

    conn.close()
    return {"dates": dates, "campaigns": campaigns_data}


@app.post("/api/sync")
def sync_now():
    python = "python"
    sync_script = os.path.join(os.path.dirname(__file__), "sync.py")
    try:
        result = subprocess.run(
            [python, sync_script],
            capture_output=True, text=True, timeout=120,
            cwd="."
        )
        if result.returncode == 0:
            return {"status": "ok", "message": result.stdout[-500:] if result.stdout else "Sync complete"}
        else:
            return {"status": "error", "message": result.stderr[-500:] if result.stderr else "Unknown error"}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": "Sync timed out after 120s"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
