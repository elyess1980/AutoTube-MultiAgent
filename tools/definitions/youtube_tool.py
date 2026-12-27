"""YouTube sign-in and upload. Not in any agent's tool registry: only the CLI calls it.

Always private, always declares synthetic media. Tokens stay in token.json and are never printed.
"""

import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from tools.definitions.http import ToolError, tls_context

ROOT = Path(__file__).resolve().parents[2]
CLIENT_FILE = ROOT / "client_secret.json"
TOKEN_FILE = ROOT / "token.json"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true"
UPLOAD_URL = ("https://www.googleapis.com/upload/youtube/v3/videos"
              "?uploadType=resumable&part=snippet,status&notifySubscribers=false")
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload "
          "https://www.googleapis.com/auth/youtube.readonly")


def send(method: str, url: str, headers: dict, body: bytes | None = None):
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()))
    try:
        with opener.open(request, timeout=3600) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()
    except OSError as exc:
        raise ToolError(f"network error: {type(exc).__name__}") from None


def _client() -> dict:
    client_id = os.environ.get("YOUTUBE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET", "").strip()
    if client_id and client_secret:
        return {"client_id": client_id, "client_secret": client_secret}
    if not CLIENT_FILE.exists():
        raise ToolError("client_secret.json is missing")
    return json.loads(CLIENT_FILE.read_text(encoding="utf-8"))["installed"]


def _token_request(fields: dict, transport) -> dict:
    status, _, body = transport("POST", TOKEN_URL,
                                {"Content-Type": "application/x-www-form-urlencoded"},
                                urlencode(fields).encode())
    data = json.loads(body or b"{}")
    if status != 200:  # only the error code: never echo the request
        raise ToolError(f"sign-in failed ({data.get('error', status)}). Run: main.py --login")
    return data


def _wait_for_code(server: HTTPServer, state: str, seconds: int = 300) -> str:
    answer: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlsplit(self.path).query)
            if query.get("state") == [state]:
                answer.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"You can close this tab and return to PowerShell.")

        def log_message(self, *args):  # the URL holds the code: do not log it
            pass

    server.RequestHandlerClass = Handler
    server.timeout = 5
    deadline = time.monotonic() + seconds
    while not answer and time.monotonic() < deadline:
        server.handle_request()
    if "code" not in answer:
        raise ToolError("sign-in was refused or timed out")
    return answer["code"][0]


def login(transport=send, show=webbrowser.open) -> None:
    """Browser sign-in (loopback + PKCE). Saves the tokens locally."""
    client = _client()
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = AUTH_URL + "?" + urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
            "scope": SCOPES, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})
        print("Opening your browser. If nothing opens, copy this address into it:\n" + url)
        show(url)
        code = _wait_for_code(server, state)
    data = _token_request({
        "client_id": client["client_id"], "client_secret": client["client_secret"],
        "code": code, "code_verifier": verifier, "redirect_uri": redirect,
        "grant_type": "authorization_code"}, transport)
    granted = set(data.get("scope", "").split())
    if not set(SCOPES.split()) <= granted or "refresh_token" not in data:
        raise ToolError("not all permissions were granted: run --login and tick every box")
    TOKEN_FILE.write_text(json.dumps({"refresh_token": data["refresh_token"]}), encoding="utf-8")


def access_token(transport=send) -> str:
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN", "").strip()
    if not refresh_token:
        if not TOKEN_FILE.exists():
            raise ToolError("not signed in. Run: main.py --login")
        refresh_token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))["refresh_token"]
    client = _client()
    return _token_request({
        "client_id": client["client_id"], "client_secret": client["client_secret"],
        "refresh_token": refresh_token, "grant_type": "refresh_token"},
        transport)["access_token"]


def channel_title(token: str, transport=send) -> str:
    status, _, body = transport("GET", CHANNELS_URL, {"Authorization": f"Bearer {token}"}, None)
    if status != 200:
        raise ToolError(f"cannot read the channel: HTTP {status}: {body[:300]!r}")
    items = json.loads(body).get("items", [])
    if not items:
        raise ToolError("this sign-in has no YouTube channel")
    return items[0]["snippet"]["title"]


def require_channel(token: str, expected: str, transport=send) -> None:
    found = channel_title(token, transport)
    if found != expected:
        raise ToolError(f"signed in to channel '{found}', expected '{expected}'. "
                        "Run --login and choose the right one")


def upload_private(token: str, video: bytes, metadata: dict, transport=send) -> dict:
    body = {
        "snippet": {"title": metadata["title"], "description": metadata["description"],
                    "categoryId": "27", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True},
    }
    auth = {"Authorization": f"Bearer {token}"}
    status, headers, answer = transport("POST", UPLOAD_URL, {
        **auth, "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(len(video)), "X-Upload-Content-Type": "video/mp4"},
        json.dumps(body).encode())
    location = {k.lower(): v for k, v in headers.items()}.get("location", "")
    if status != 200 or not location.startswith("https://www.googleapis.com/"):
        raise ToolError(f"upload refused: HTTP {status}: {answer[:300]!r}")
    status, _, answer = transport("PUT", location, {**auth, "Content-Type": "video/mp4"}, video)
    if status not in (200, 201):
        raise ToolError(f"upload failed: HTTP {status}: {answer[:300]!r}")
    return json.loads(answer)


def set_thumbnail(token: str, video_id: str, png: bytes, transport=send) -> None:
    """YouTube refuses this until the channel is verified by phone."""
    url = THUMBNAIL_URL + "?" + urlencode({"videoId": video_id, "uploadType": "media"})
    status, _, answer = transport(
        "POST", url, {"Authorization": f"Bearer {token}", "Content-Type": "image/png"}, png)
    if status != 200:
        raise ToolError(f"HTTP {status}: {answer[:200]!r}")
