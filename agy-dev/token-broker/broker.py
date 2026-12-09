#!/usr/bin/env python3
"""Minimal GitHub App installation access token broker.

Keeps the GitHub App private key isolated outside the agy-dev sandbox
and serves short-lived (1-hour) installation tokens over HTTP.
"""

import base64
import datetime
import http.server
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request

SECRET_DIR = os.environ.get("SECRET_DIR", "/secrets")
LISTEN_HOST = os.environ.get("LISTEN_HOST", "0.0.0.0")
LISTEN_PORT = int(os.environ.get("LISTEN_PORT", "8080"))
REFRESH_MARGIN_SECONDS = 300

_lock = threading.Lock()
_cache = {
    "token": None,
    "expires_at": None,
    "expires_ts": 0.0,
    "bot_name": None,
    "bot_email": None,
}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _read_secret(name: str) -> str:
    path = os.path.join(SECRET_DIR, name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def _generate_jwt(app_id: str, key_path: str) -> str:
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(
        json.dumps({"iat": now - 60, "exp": now + 540, "iss": app_id}, separators=(",", ":")).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", key_path],
        input=signing_input,
        capture_output=True,
        check=True,
    )
    signature = _b64url(proc.stdout)
    return f"{header}.{payload}.{signature}"


def _github_get(url: str, bearer: str) -> dict:
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {bearer}",
            "User-Agent": "homelab-gh-token-broker",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _resolve_bot_identity(jwt_token: str, inst_token: str) -> tuple[str | None, str | None]:
    try:
        app_info = _github_get("https://api.github.com/app", jwt_token)
        slug = app_info["slug"]
        bot_login = f"{slug}[bot]"
        bot_user = _github_get(f"https://api.github.com/users/{bot_login}", inst_token)
        bot_id = bot_user["id"]
        return bot_login, f"{bot_id}+{bot_login}@users.noreply.github.com"
    except Exception as e:
        print(f"[gh-token-broker] Warning: failed to resolve bot identity: {type(e).__name__}: {e}", flush=True)
        return None, None


def _mint_installation_token() -> tuple[str, str, float, str | None, str | None]:
    app_id = _read_secret("app_id")
    installation_id = _read_secret("installation_id")
    key_path = os.path.join(SECRET_DIR, "private-key.pem")

    jwt_token = _generate_jwt(app_id, key_path)
    url = f"https://api.github.com/app/installations/{installation_id}/access_tokens"
    req = urllib.request.Request(
        url,
        data=b"{}",
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {jwt_token}",
            "Content-Type": "application/json",
            "User-Agent": "homelab-gh-token-broker",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    token = body["token"]
    expires_at = body["expires_at"]
    expires_ts = datetime.datetime.fromisoformat(expires_at.replace("Z", "+00:00")).timestamp()
    bot_name, bot_email = _cache["bot_name"], _cache["bot_email"]
    if not bot_name or not bot_email:
        bot_name, bot_email = _resolve_bot_identity(jwt_token, token)
    return token, expires_at, expires_ts, bot_name, bot_email


def get_token() -> dict:
    now = time.time()
    with _lock:
        if _cache["token"] and now < (_cache["expires_ts"] - REFRESH_MARGIN_SECONDS):
            resp = {"token": _cache["token"], "expires_at": _cache["expires_at"]}
            if _cache["bot_name"] and _cache["bot_email"]:
                resp["bot_name"] = _cache["bot_name"]
                resp["bot_email"] = _cache["bot_email"]
            return resp
        token, expires_at, expires_ts, bot_name, bot_email = _mint_installation_token()
        _cache["token"] = token
        _cache["expires_at"] = expires_at
        _cache["expires_ts"] = expires_ts
        if bot_name and bot_email:
            _cache["bot_name"] = bot_name
            _cache["bot_email"] = bot_email
        print(f"[gh-token-broker] Minted new installation token (expires_at={expires_at})", flush=True)
        resp = {"token": token, "expires_at": expires_at}
        if _cache["bot_name"] and _cache["bot_email"]:
            resp["bot_name"] = _cache["bot_name"]
            resp["bot_email"] = _cache["bot_email"]
        return resp


class Handler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/healthz":
            self._send_json(200, {"status": "ok"})
        elif self.path == "/token":
            self._handle_token()
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path == "/token":
            self._handle_token()
        else:
            self._send_json(404, {"error": "not found"})

    def _handle_token(self) -> None:
        try:
            data = get_token()
            self._send_json(200, data)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            print(f"[gh-token-broker] GitHub API HTTP {e.code}: {detail}", flush=True)
            self._send_json(502, {"error": f"GitHub API HTTP {e.code}"})
        except Exception as e:
            print(f"[gh-token-broker] Error minting token: {type(e).__name__}: {e}", flush=True)
            self._send_json(500, {"error": "internal error"})

    def log_message(self, fmt: str, *args) -> None:
        print(f"[gh-token-broker] {self.address_string()} {fmt % args}", flush=True)


if __name__ == "__main__":
    subprocess.run(["openssl", "version"], check=True)
    server = http.server.ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler)
    print(f"[gh-token-broker] Listening on {LISTEN_HOST}:{LISTEN_PORT}", flush=True)
    server.serve_forever()
