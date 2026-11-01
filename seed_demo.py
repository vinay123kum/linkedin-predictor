"""Fill dashboard/linkedin.demo.db with fictional campaigns so the dashboard runs without a LinkedIn token.
Start the dashboard with LINKEDIN_DB=dashboard/linkedin.demo.db to view it."""
import os, random, sqlite3, time
from datetime import date, timedelta
import sync

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard", "linkedin.demo.db")
random.seed(9)
CAMPAIGNS = [("Enterprise_Sponsored_US", "SPONSORED_UPDATES", 420, 7, 26000), ("Midmarket_DocumentAds_EMEA", "SPONSORED_UPDATES", 260, 6, 16000),
             ("ABM_TargetAccounts_Video", "SPONSORED_UPDATES", 180, 2.6, 12000), ("Retargeting_DemoPage", "SPONSORED_UPDATES", 120, 4.5, 6000),
             ("CFO_InMail_Benchmark", "MESSAGE_AD", 150, 1.8, 900), ("VP_InMail_Webinar", "MESSAGE_AD", 95, .1, 620)]
con = sqlite3.connect(DB)
sync.init_db(con)
now = int(time.time() * 1000)
for c in ("campaigns", "campaign_daily", "creatives", "creative_daily"):
    con.execute(f"DELETE FROM {c}")
for n, (name, fmt, spend, leads, reach) in enumerate(CAMPAIGNS):
    cid = str(9000 + n)
    con.execute("INSERT INTO campaigns VALUES (?,?,?,?,?,?)", (cid, name, "ACTIVE", fmt, now - 80 * 86400000, now))
    im = fmt == "MESSAGE_AD"
    for k in range(3):
        con.execute("INSERT INTO creatives VALUES (?,?,?,?)", (f"{cid}{k}", cid, "ACTIVE", f"urn:li:demo:{cid}{k}"))
    for i in range(75):
        d = (date.today() - timedelta(days=i + 1)).isoformat()
        drift = 1 + (i / 75 - .3) * .35          # recent days cost more per lead
        sp = spend * random.uniform(.85, 1.15)
        l = max(0, round(leads * drift * random.uniform(.5, 1.5)))
        imp = int(reach * random.uniform(.85, 1.15))
        sends, opens = (imp, int(imp * (.42 + i * .002))) if im else (0, 0)
        clicks = int(opens * .05) if im else int(imp * .007)
        con.execute("INSERT INTO campaign_daily VALUES (?,?,?,?,?,?,?,?,?)", (cid, d, sp, l, imp, sends, opens, clicks, clicks))
        for k in range(3):
            w = (.55, .3, .15)[k]
            con.execute("INSERT INTO creative_daily VALUES (?,?,?,?,?,?,?,?)",
                        (f"{cid}{k}", d, sp * w, round(l * w), int(imp * w), int(sends * w), int(opens * w), int(clicks * w)))
con.commit()
con.close()
print("Seeded demo data")
