import threading
import urllib.request
from urllib.parse import parse_qs, urlsplit

from tools.definitions import youtube_tool as youtube


def test_login_loopback_checks_state_and_saves_only_the_refresh_token(tmp_path, monkeypatch):
    (tmp_path / "client.json").write_text('{"installed": {"client_id": "i", "client_secret": "s"}}')
    monkeypatch.setattr(youtube, "CLIENT_FILE", tmp_path / "client.json")
    monkeypatch.setattr(youtube, "TOKEN_FILE", tmp_path / "token.json")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    def browser(url):
        query = parse_qs(urlsplit(url).query)
        back, state = query["redirect_uri"][0], query["state"][0]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def visit():
            opener.open(f"{back}/?code=bad&state=wrong", timeout=5).read()
            opener.open(f"{back}/?code=good&state={state}", timeout=5).read()

        threading.Thread(target=visit, daemon=True).start()

    def google(method, url, headers, body):
        assert b"code=good" in body and b"code_verifier=" in body
        scope = youtube.SCOPES
        return 200, {}, (f'{{"refresh_token": "r", "access_token": "a", '
                         f'"scope": "{scope}"}}').encode()

    youtube.login(google, browser)
    assert (tmp_path / "token.json").read_text() == '{"refresh_token": "r"}'
