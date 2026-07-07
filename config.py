"""
LinkedIn Predictor — Configuration
Edit this file to match your account structure before first run.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── Credentials (loaded from .env) ───────────────────────────────────────────
CLIENT_ID     = os.getenv("LINKEDIN_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("LINKEDIN_CLIENT_SECRET", "")
ACCOUNT_ID    = os.getenv("LINKEDIN_ACCOUNT_ID", "")
ACCOUNT_URN   = f"urn:li:sponsoredAccount:{ACCOUNT_ID}"

# ── API ───────────────────────────────────────────────────────────────────────
API_BASE    = "https://api.linkedin.com/rest"
API_VERSION = "202602"         # LinkedIn rotates this monthly — update if you get 426 errors

# ── Dashboard ─────────────────────────────────────────────────────────────────
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", 8765))

# ── Segment Rules ─────────────────────────────────────────────────────────────
# Define your segments here. Each key is a segment name.
# Each value is a list of strings — if ANY string appears in the campaign name
# (case-insensitive), that campaign belongs to this segment.
#
# Example below matches Bureau ID's naming convention.
# Replace with your own segment names and keywords.
#
SEGMENTS = {
    "DN":        ["_DN_", "_dn_"],
    "FS":        ["_FS_", "_fs_"],
    "Bank":      ["_Bank_", "_bank_", "_BANK_"],
    "BOFU":      ["BOFU", "bofu"],
    "SEA":       ["SEA", "_sea_", "Indonesia", "Thailand", "Philippines", "Singapore"],
    "UAE":       ["UAE", "Dubai", "Saudi"],
}

# ── Fatigue Thresholds ────────────────────────────────────────────────────────
# InMail: alert when lifetime sends exceed this
INMAIL_SATURATION_LIMIT = 20_000

# Sponsored Content: alert when lifetime impressions exceed this
SC_SATURATION_LIMIT = 100_000

# CPL rise threshold: alert when CPL increases more than this % week-over-week
CPL_RISE_THRESHOLD_PCT = 25

# Zero-lead waste: alert when InMail sends exceed this with 0 leads
ZERO_LEAD_SEND_THRESHOLD = 1_500

# Open rate decay: alert when lifetime OR drops more than this many ppts in last 7d
OR_DECAY_THRESHOLD_PPTS = 8
