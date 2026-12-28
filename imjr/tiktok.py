"""틱톡 공식 Content Posting API의 초안 전송(video.upload). 영상이 틱톡 앱 알림함으로 가고, 게시는 사용자가 앱에서 누른다.

공개 자동 게시(Direct Post)는 넣지 않았다. 공식 지침이 개인용 앱과 본인 계정 업로드 도구를 심사 대상에서 제외하기 때문이다.
갱신 토큰은 새로 받을 때마다 바뀔 수 있어, 암호화해서 비공개 저장소에 보관한다.
"""
from __future__ import annotations
import getpass, hashlib, http.server, json, secrets, time, urllib.parse, webbrowser
from pathlib import Path
import httpx
from .core import WORK, Blocked, Deferred, ImjrError, env

API = "https://open.tiktokapis.com/v2"
TOKEN_KEY = "secrets/tiktok_token.enc"
SCOPE = "video.upload"
AUTH_ERRORS = ("access_token_invalid", "scope_not_authorized", "invalid_grant", "invalid_client")


class Uncertain(ImjrError):
    """보냈는지 확실하지 않다. 중복 전송을 막기 위해 다시 보내지 않고 사용자에게 확인을 맡긴다."""
    code = "tiktok_uncertain"


def _fernet():
    from cryptography.fernet import Fernet
    try:
        return Fernet(env("TOKEN_STORE_KEY").encode())
    except ValueError as e:
        raise Blocked("TOKEN_STORE_KEY가 없거나 형식이 다릅니다", "no_token_store_key") from e


def _save_token(storage, refresh: str) -> None:
    p = WORK / "tiktok_token.enc"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(_fernet().encrypt(json.dumps({"refresh_token": refresh, "saved_at": int(time.time())}).encode()))
    try:
        for i in range(3):                                          # 이전 토큰은 이미 무효라서 저장에 실패하면 다시 로그인해야 한다
            try:
                storage.put(p, TOKEN_KEY)
                return
            except Deferred:
                time.sleep(2 * i)
        raise Blocked("새 틱톡 토큰을 저장하지 못했습니다. `python -m imjr tiktok-auth`로 다시 연결하세요.", "tiktok_auth")
    finally:
        p.unlink()


def _token_request(http, data: dict) -> dict:
    try:
        r = http.post(f"{API}/oauth/token/", data={"client_key": env("TIKTOK_CLIENT_KEY"), "client_secret": env("TIKTOK_CLIENT_SECRET"), **data})
        d = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise Deferred(f"틱톡 인증 서버 연결 실패 ({type(e).__name__})", "tiktok_unavailable") from e
    if "access_token" not in d:
        raise Blocked(f"틱톡 인증 실패: {d.get('error')}. `python -m imjr tiktok-auth`로 다시 연결하세요.", "tiktok_auth")
    return d


def access_token(storage, http) -> str:
    from cryptography.fernet import InvalidToken
    try:
        saved = json.loads(_fernet().decrypt(storage.get(TOKEN_KEY).read_bytes()))
    except InvalidToken as e:
        raise Blocked("틱톡 토큰을 풀 수 없습니다. TOKEN_STORE_KEY를 확인하세요.", "tiktok_auth") from e
    d = _token_request(http, {"grant_type": "refresh_token", "refresh_token": saved["refresh_token"]})
    if d.get("refresh_token", saved["refresh_token"]) != saved["refresh_token"]:
        _save_token(storage, d["refresh_token"])                    # 바뀐 토큰을 먼저 저장한 뒤 사용한다
    return d["access_token"]


def _post(http, path: str, token: str, body: dict) -> dict:
    r = http.post(API + path, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}, json=body)
    try:
        d = r.json()
    except ValueError:
        d = {}
    code = (d.get("error") or {}).get("code", f"http_{r.status_code}")
    if code == "ok":
        return d["data"]
    if code in AUTH_ERRORS or r.status_code in (401, 403) and "spam" not in code:
        raise Blocked(f"틱톡 권한 오류: {code}", "tiktok_permission")
    if code.startswith("spam_risk"):
        raise Blocked("게시하지 않은 틱톡 초안이 5개입니다. 앱에서 게시하거나 지워 주세요.", "tiktok_pending_drafts")
    raise Deferred(f"틱톡 오류: {code}", "tiktok_unavailable")


def send_draft(video: Path, storage, transport=None, wait: float = 5, tries: int = 24) -> str:
    """초안으로 보내고 publish_id를 돌려준다."""
    size, chunk = video.stat().st_size, 10_000_000
    count = max(1, size // chunk)                                   # 남는 바이트는 마지막 조각에 붙인다 (5MB 미만 조각 금지)
    chunk = size if count == 1 else chunk
    with httpx.Client(timeout=120, transport=transport) as http:
        token = access_token(storage, http)
        try:
            d = _post(http, "/post/publish/inbox/video/init/", token,
                      {"source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}})
        except httpx.HTTPError as e:
            raise Deferred(f"틱톡 연결 실패 ({type(e).__name__})", "tiktok_unavailable") from e
        data, pid = video.read_bytes(), d["publish_id"]
        try:
            for i in range(count):
                a, b = i * chunk, size if i == count - 1 else (i + 1) * chunk
                r = http.put(d["upload_url"], content=data[a:b], headers={"Content-Type": "video/mp4", "Content-Range": f"bytes {a}-{b - 1}/{size}"})
                if r.status_code not in (200, 201, 206):
                    raise Deferred(f"틱톡 업로드 중단 ({r.status_code})", "upload_interrupted")
        except httpx.HTTPError as e:
            if i < count - 1:
                raise Deferred(f"틱톡 업로드 중단 ({type(e).__name__})", "upload_interrupted") from e
            raise Uncertain(f"마지막 조각 전송 결과를 알 수 없습니다: {pid}") from e
        for _ in range(tries):
            time.sleep(wait)
            try:
                s = _post(http, "/post/publish/status/fetch/", token, {"publish_id": pid})
            except (Deferred, httpx.HTTPError):
                continue
            if s.get("status") in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
                return pid
            if s.get("status") == "FAILED":
                raise Blocked(f"틱톡이 영상을 거절했습니다: {s.get('fail_reason')}", "tiktok_rejected")
        raise Uncertain(f"전송 상태를 확인하지 못했습니다: {pid}")


def setup(storage, port: int = 3455) -> None:
    """사용자가 직접 실행한다. 브라우저에서 로그인·동의하면 암호화한 토큰을 비공개 저장소에 둔다. 토큰은 화면에 찍지 않는다."""
    import os
    for k, label in (("TIKTOK_CLIENT_KEY", "Client key: "), ("TIKTOK_CLIENT_SECRET", "Client secret(보이지 않음): "), ("TOKEN_STORE_KEY", "TOKEN_STORE_KEY(보이지 않음): ")):
        if not env(k):
            os.environ[k] = getpass.getpass(label).strip()
    _fernet()
    state, verifier, got = secrets.token_urlsafe(24), secrets.token_urlsafe(64)[:80], {}
    redirect = f"http://127.0.0.1:{port}/callback/"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()})
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("연결됐습니다. 이 창을 닫아도 됩니다.".encode())

        def log_message(self, *a): pass

    url = "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode(
        {"client_key": env("TIKTOK_CLIENT_KEY"), "response_type": "code", "scope": SCOPE, "redirect_uri": redirect, "state": state,
         "code_challenge": hashlib.sha256(verifier.encode()).hexdigest(), "code_challenge_method": "S256"})       # 틱톡은 hex 인코딩을 쓴다
    server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 300
    webbrowser.open(url)
    print("브라우저에서 틱톡 로그인과 권한 동의를 마쳐 주세요 (5분 안에).")
    server.handle_request()
    server.server_close()
    if got.get("state") != state or "code" not in got:
        raise Blocked(f"틱톡 로그인이 끝나지 않았습니다: {got.get('error', '시간 초과')}", "tiktok_auth")
    with httpx.Client(timeout=60) as c:
        d = _token_request(c, {"grant_type": "authorization_code", "code": got["code"], "redirect_uri": redirect, "code_verifier": verifier})
    _save_token(storage, d["refresh_token"])
    print("완료: 틱톡 초안 전송이 연결됐습니다. 권한:", d.get("scope"))
