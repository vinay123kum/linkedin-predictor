"""
LinkedIn OAuth 2.0 — authentication and token management.

On first run: opens browser for LinkedIn authorization.
On subsequent runs: auto-refreshes token silently if expired.
"""
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from config import API_BASE, API_VERSION, ACCOUNT_ID, CLIENT_ID, CLIENT_SECRET

REDIRECT_URI = "http://localhost:8000"
SCOPES       = ["r_ads", "r_ads_reporting", "rw_ads"]
TOKEN_FILE   = os.path.join(os.path.dirname(__file__), "linkedin_token.json")

_auth_code = None


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        global _auth_code
        params = parse_qs(urlparse(self.path).query)
        if "code" in params:
            _auth_code = params["code"][0]
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authorization successful!</h1><p>You can close this window.</p>")
            print("[OK] Auth code received")
        else:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"<h1>Error — no authorization code found.</h1>")

    def log_message(self, *args):
        pass


def _get_auth_url():
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "scope": " ".join(SCOPES),
        "state": "linkedin_predictor",
    }
    return f"https://www.linkedin.com/oauth/v2/authorization?{urlencode(params)}"


def _browser_auth():
    """Full browser OAuth flow — used only when no token exists."""
    global _auth_code
    _auth_code = None

    server = HTTPServer(("localhost", 8000), _CallbackHandler)
    t = threading.Thread(target=server.serve_forever)
    t.daemon = True
    t.start()

    auth_url = _get_auth_url()
    print(f"\nOpening browser for LinkedIn authorization...")
    print(f"If the browser doesn't open, visit:\n  {auth_url}\n")
    webbrowser.open(auth_url)

    import time
    for _ in range(120):
        if _auth_code:
            break
        time.sleep(1)
    server.shutdown()

    if not _auth_code:
        raise RuntimeError("Timeout waiting for LinkedIn authorization (2 min)")

    resp = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type":    "authorization_code",
        "code":          _auth_code,
        "redirect_uri":  REDIRECT_URI,
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    })
    resp.raise_for_status()
    token_data = resp.json()
    _save_token(token_data)
    return token_data["access_token"]


def _refresh_silently():
    """Exchange refresh_token for a new access_token — no browser needed."""
    if not os.path.exists(TOKEN_FILE):
        return None
    data = json.load(open(TOKEN_FILE))
    rt = data.get("refresh_token")
    if not rt:
        return None
    resp = requests.post("https://www.linkedin.com/oauth/v2/accessToken", data={
        "grant_type":    "refresh_token",
        "refresh_token": rt,
        "client_id":     CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    })
    if resp.status_code != 200:
        return None
    new_data = resp.json()
    if "refresh_token" not in new_data:
        new_data["refresh_token"] = rt
        new_data["refresh_token_expires_in"] = data.get("refresh_token_expires_in", 31535999)
    _save_token(new_data)
    print("[OK] Token refreshed silently")
    return new_data["access_token"]


def _save_token(data):
    with open(TOKEN_FILE, "w") as f:
        json.dump(data, f, indent=2)


def _is_token_live(token):
    """Quick API ping to check if the token still works."""
    try:
        r = requests.get(
            f"https://api.linkedin.com/rest/adAccounts/{ACCOUNT_ID}/adCampaigns?q=search&count=1",
            headers={
                "Authorization": f"Bearer {token}",
                "LinkedIn-Version": API_VERSION,
                "X-Restli-Protocol-Version": "2.0.0",
            },
            timeout=10,
        )
        return r.status_code == 200
    except Exception:
        return False


def load_token():
    """
    Returns a valid access token.
    Priority: saved token → silent refresh → browser auth.
    """
    if os.path.exists(TOKEN_FILE):
        token = json.load(open(TOKEN_FILE)).get("access_token", "")
        if _is_token_live(token):
            return token
        print("[INFO] Token expired — attempting silent refresh...")
        refreshed = _refresh_silently()
        if refreshed and _is_token_live(refreshed):
            return refreshed
        print("[INFO] Silent refresh failed — launching browser auth...")

    return _browser_auth()


if __name__ == "__main__":
    token = load_token()
    print(f"Access token: {token[:30]}...")
