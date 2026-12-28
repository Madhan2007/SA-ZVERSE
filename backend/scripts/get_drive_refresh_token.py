"""
One-time local helper to obtain a Google Drive OAuth 2.0 refresh token for the
organizer's personal Google account (no billing / no payment card required).

Usage (run locally on your own machine — do NOT paste secrets into chat):
    .venv\\Scripts\\python.exe scripts\\get_drive_refresh_token.py

Steps:
1. In Google Cloud Console -> APIs & Services -> Library -> enable "Google Drive API".
2. Configure OAuth consent screen (External).
   NOTE: In "Testing" mode, refresh tokens expire after 7 days. Switch publishing
   status to "In Production" before generating your final token if you want it
   to persist without weekly re-consent.
3. Create an OAuth 2.0 Client ID (type: Desktop app or Web application with
   redirect URI http://127.0.0.1:8765/callback).
4. Run this script, authorize in your browser with the organizer Google account,
   and copy ONLY the printed GOOGLE_OAUTH_REFRESH_TOKEN into your backend .env.
"""

from __future__ import annotations

import getpass
import http.server
import os
import secrets
import sys
import urllib.parse
import webbrowser

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/drive"
REDIRECT_HOST = "127.0.0.1"
REDIRECT_PORT = 8765
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}/callback"


def main() -> int:
    client_id = (
        os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
        or input("GOOGLE_OAUTH_CLIENT_ID: ").strip()
    )
    client_secret = (
        os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
        or getpass.getpass("GOOGLE_OAUTH_CLIENT_SECRET (hidden): ").strip()
    )

    if not client_id or not client_secret:
        print("Client ID and Client Secret are required.", file=sys.stderr)
        return 1

    state = secrets.token_urlsafe(24)
    received: dict[str, str | None] = {"code": None, "error": None, "state": None}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            params = urllib.parse.parse_qs(parsed.query)
            received["code"] = (params.get("code") or [None])[0]
            received["error"] = (params.get("error") or [None])[0]
            received["state"] = (params.get("state") or [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><body><h3>Authorization received. You can close this tab.</h3></body></html>"
            )

        def log_message(self, _format: str, *_args: object) -> None:
            return

    params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    auth_link = f"{AUTH_URL}?{urllib.parse.urlencode(params)}"

    print("\nOpening Google authorization page in your browser...")
    print("If it does not open automatically, copy this URL into your browser:\n")
    print(auth_link)
    print()
    webbrowser.open(auth_link)

    with http.server.HTTPServer((REDIRECT_HOST, REDIRECT_PORT), CallbackHandler) as server:
        server.handle_request()

    if received["error"]:
        print(f"Authorization failed: {received['error']}", file=sys.stderr)
        return 1
    if received["state"] != state:
        print("State mismatch — aborting for security.", file=sys.stderr)
        return 1
    if not received["code"]:
        print("No authorization code received.", file=sys.stderr)
        return 1

    resp = httpx.post(
        TOKEN_URL,
        data={
            "code": received["code"],
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        },
        timeout=20.0,
    )
    if resp.status_code != 200:
        print(
            f"Token exchange failed with HTTP {resp.status_code}. Check client credentials and redirect URI.",
            file=sys.stderr,
        )
        return 1

    refresh_token = resp.json().get("refresh_token")
    if not refresh_token:
        print(
            "Google did not return a refresh_token. Revoke prior app access in your Google "
            "Account settings and re-run this script.",
            file=sys.stderr,
        )
        return 1

    print("\nSuccess! Add this line to your local backend .env (keep it private):\n")
    print(f"GOOGLE_OAUTH_REFRESH_TOKEN={refresh_token}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
