#!/usr/bin/env python3
"""
Bootstrap Reddit OAuth and store refresh-token credentials.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import json
import secrets
import threading
import urllib.parse
import urllib.request
from pathlib import Path


CONFIG_DIR = Path.home() / ".config" / "tweet-to-reddit-skill"
CREDS_FILE = CONFIG_DIR / "reddit_credentials.json"


class OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
    server_version = "OAuthCallbackHandler/1.0"
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return

        params = urllib.parse.parse_qs(parsed.query)
        code = params.get("code", [None])[0]
        state = params.get("state", [None])[0]
        self.server.oauth_code = code  # type: ignore[attr-defined]
        self.server.oauth_state = state  # type: ignore[attr-defined]

        body = (
            "<html><body><h2>Auth complete.</h2>"
            "<p>You can close this tab and return to your terminal.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Set up Reddit OAuth credentials.")
    parser.add_argument("--client-id", required=True, help="Reddit app client ID")
    parser.add_argument("--client-secret", required=True, help="Reddit app client secret")
    parser.add_argument(
        "--redirect-uri",
        default="http://localhost:8080/callback",
        help="OAuth redirect URI configured in Reddit app",
    )
    return parser.parse_args()


def make_auth_header(client_id: str, client_secret: str) -> str:
    raw = f"{client_id}:{client_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("utf-8")


def exchange_code_for_tokens(
    *,
    code: str,
    redirect_uri: str,
    client_id: str,
    client_secret: str,
) -> dict:
    token_url = "https://www.reddit.com/api/v1/access_token"
    payload = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        token_url,
        data=payload,
        method="POST",
        headers={
            "Authorization": make_auth_header(client_id, client_secret),
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "tweet-to-reddit-skill/0.1 by local-script",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data


def stable_token_fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def main() -> int:
    args = parse_args()

    parsed_redirect = urllib.parse.urlparse(args.redirect_uri)
    host = parsed_redirect.hostname or "localhost"
    port = parsed_redirect.port or 8080
    path = parsed_redirect.path or "/callback"
    if path != "/callback":
        print("Warning: this script expects /callback path for local listener.")

    state = secrets.token_urlsafe(24)
    scope = "identity read submit"
    auth_url = (
        "https://www.reddit.com/api/v1/authorize?"
        + urllib.parse.urlencode(
            {
                "client_id": args.client_id,
                "response_type": "code",
                "state": state,
                "redirect_uri": args.redirect_uri,
                "duration": "permanent",
                "scope": scope,
            }
        )
    )

    server = http.server.HTTPServer((host, port), OAuthCallbackHandler)
    server.oauth_code = None  # type: ignore[attr-defined]
    server.oauth_state = None  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    print("\nOpen this URL in your browser and approve access:\n")
    print(auth_url)
    print("\nWaiting for callback on", args.redirect_uri)

    while getattr(server, "oauth_code") is None:
        thread.join(timeout=0.2)

    code = getattr(server, "oauth_code")
    returned_state = getattr(server, "oauth_state")
    server.shutdown()
    server.server_close()

    if returned_state != state:
        raise RuntimeError("OAuth state mismatch. Abort for safety.")
    if not code:
        raise RuntimeError("No authorization code received.")

    tokens = exchange_code_for_tokens(
        code=code,
        redirect_uri=args.redirect_uri,
        client_id=args.client_id,
        client_secret=args.client_secret,
    )
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        raise RuntimeError(
            "No refresh_token returned. Ensure app duration=permanent and consented."
        )

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "client_id": args.client_id,
        "client_secret": args.client_secret,
        "redirect_uri": args.redirect_uri,
        "refresh_token": refresh_token,
        "user_agent": "tweet-to-reddit-skill/0.1 by local-script",
    }
    CREDS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\nSaved credentials to:", CREDS_FILE)
    print("Refresh token fingerprint:", stable_token_fingerprint(refresh_token))
    print("OAuth setup complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
