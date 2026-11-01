# LinkedIn Predictor

![LinkedIn Predictor dashboard](docs/dashboard.png)

*Sample data: campaign names and numbers are made up. Run `python seed_demo.py`, then start the dashboard with `LINKEDIN_DB=dashboard/linkedin.demo.db` to see it without a LinkedIn token.*

A predictive analytics dashboard for LinkedIn Ads.

Connects to your LinkedIn Ads account via API, pulls raw campaign and creative data, and surfaces what Campaign Manager never shows you in one place:

- Which 2 creatives are driving 80% of your leads
- Which InMail campaigns will saturate in the next 7 days
- Which segments have good leads but bad CPL trends
- Where budget is inverted (high spend, low output)
- CPL trend alerts before they become expensive problems

Built for B2B marketers running LinkedIn Ads with InMail and Sponsored Content campaigns.

---

## Prerequisites

### 1. LinkedIn Developer App
1. Go to [developer.linkedin.com](https://developer.linkedin.com/)
2. Click **Create App** — use your company page
3. Under **Auth**, add OAuth 2.0 redirect URL: `http://localhost:8000`
4. Under **Products**, request access to **Marketing Developer Platform**
5. Copy your `Client ID` and `Client Secret`

Required scopes: `r_ads`, `r_ads_reporting`, `rw_ads`

### 2. Your LinkedIn Ads Account ID
Found in the Campaign Manager URL:
```
https://www.linkedin.com/campaignmanager/accounts/YOUR_ACCOUNT_ID/
```

### 3. Python 3.10+
Download from [python.org](https://python.org) if not installed.

---

## Installation

```bash
# 1. Clone the repo
git clone https://github.com/vinay123kum/linkedin-predictor.git
cd linkedin-predictor

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure credentials
cp .env.example .env
# Edit .env and fill in your CLIENT_ID, CLIENT_SECRET, ACCOUNT_ID

# 4. Configure segments (optional but recommended)
# Edit config.py → SEGMENTS to match your campaign naming convention
```

---

## Configuration

### `.env` file
```
LINKEDIN_CLIENT_ID=86ns0noid40v3t          # replace with yours
LINKEDIN_CLIENT_SECRET=WPL_AP1.xxx...      # replace with yours
LINKEDIN_ACCOUNT_ID=514964441              # replace with yours
DASHBOARD_PORT=8765
```

### `config.py` — Segment Rules
Edit the `SEGMENTS` dict to match how your campaigns are named:

```python
SEGMENTS = {
    "Brand":    ["_brand_", "_Brand_"],
    "TOFU":     ["_tofu_", "awareness"],
    "BOFU":     ["BOFU", "bofu", "demo"],
    "Region1":  ["_US_", "_NA_"],
    "Region2":  ["_APAC_", "_SEA_"],
}
```

Any campaign whose name contains one of those strings (case-insensitive) gets tagged with that segment. Campaigns matching no segment go to `Other`.

---

## Usage

### Step 1 — Authenticate
```bash
python linkedin_oauth.py
```
Opens your browser for LinkedIn login. Token is saved to `linkedin_token.json` and auto-refreshes on future runs.

### Step 2 — Sync data
```bash
python sync.py
```
Pulls last 30 days of campaigns, creatives, and daily analytics into a local SQLite database.

### Step 3 — Launch dashboard
```bash
uvicorn dashboard.app:app --port 8765 --reload
```
Open [http://localhost:8765](http://localhost:8765)

---

## Analysis Scripts

### Segment Report
```bash
python analysis/segment_report.py --from 2026-04-01 --to 2026-06-30
```
Shows per-segment spend, leads, CPL, and creative concentration.

### Creative Concentration
```bash
python analysis/creative_concentration.py --days 30
```
Ranks all creatives by leads. Shows the 80% threshold line — everything above it is carrying your account. Everything below it with significant spend is dead weight.

### Quarterly Report
```bash
python analysis/quarterly_report.py --quarter Q2-2026
# or custom range:
python analysis/quarterly_report.py --from 2026-04-01 --to 2026-06-30
```
Generates a full markdown report: what worked, what didn't, why CPL changed, budget allocation analysis, and recommendations. Saved to `data/`.

---

## Dashboard Features

### Reporting Tab
- 30-day spend + leads trend chart
- Spend breakdown by campaign format (InMail vs Sponsored Content)
- Top campaigns (lowest CPL) and campaigns needing attention (highest CPL or zero leads)
- Period-over-period KPI comparison

### Forecast Tab
- Next 7-day projection per active campaign (persistence baseline)
- CPL rise alerts (>25% increase week-over-week)
- Creative fatigue scores: Fresh / Monitor / Refresh Soon / Urgent
- InMail saturation ETA (days until 20K sends threshold)
- Open rate decay detection

### Sync
Click **Sync Now** in the dashboard header to refresh data without running the CLI.

---

## What "Saturation" Means

LinkedIn InMail campaigns have a finite reachable audience. When an InMail creative approaches ~20,000 lifetime sends to the same audience, the algorithm starts running out of recipients and CPL rises. The predictor flags this before it happens.

Sponsored Content saturates later (~100K impressions) but shows frequency buildup as CPL rise.

---

## Fatigue Score Labels

| Score | Label | Meaning |
|-------|-------|---------|
| 0–39 | Fresh | Well within delivery capacity |
| 40–69 | Monitor | Watch open rate and CPL weekly |
| 70–89 | Refresh Soon | Queue new creative now |
| 90–100 | Urgent | CPL will spike within days |

---

## LinkedIn API Notes

- API version rotates monthly. If you get `426` errors, update `API_VERSION` in `config.py`
- The API returns `oneClickLeads` (LinkedIn form fills) as leads — not CRM-qualified MQLs
- Analytics data has a 24–48 hour lag
- Creative-level analytics require the campaign to have been active in the sync window

---

## Project Structure

```
linkedin-predictor/
├── .env.example          ← copy to .env and fill in credentials
├── .gitignore
├── config.py             ← all configuration (segments, thresholds, API version)
├── linkedin_oauth.py     ← OAuth with auto-refresh
├── sync.py               ← pulls data from LinkedIn API into SQLite
├── requirements.txt
├── dashboard/
│   ├── app.py            ← FastAPI backend (all API endpoints)
│   └── static/
│       └── index.html    ← dark UI (Tailwind + Chart.js, no build step)
├── analysis/
│   ├── segment_report.py       ← per-segment breakdown
│   ├── creative_concentration.py ← which creatives carry the account
│   └── quarterly_report.py     ← full narrative report → markdown
└── data/                 ← report outputs (gitignored)
```

---

## Built by
Used in production for B2B SaaS LinkedIn Ads accounts.
