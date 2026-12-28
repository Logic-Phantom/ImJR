"""Buffer 공식 API로 틱톡에 자동 게시한다. Buffer는 틱톡 심사를 통과한 서비스라 전체 공개로 올릴 수 있다 (무료 플랜: 채널 3개, 채널당 예약 10개).

https://developers.buffer.com (2026-12-28 확인). 유료 전환이나 크레딧 구매 요청은 이 코드에 없다. 한도를 넘으면 오류로 끝난다.
"""
from __future__ import annotations
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx
from .core import KST, Blocked, Deferred, ImjrError, cfg, env, now

API, UPLOAD = "https://api.buffer.com", "https://uploads.buffer.com/uploads"
MAX_UPLOAD = 100 * 1024 * 1024      # 한 번의 요청으로 보낼 수 있는 크기


class Uncertain(ImjrError):
    """예약됐는지 확실하지 않다. 두 번 올라가지 않도록 다시 보내지 않는다."""
    code = "buffer_uncertain"


def _headers() -> dict:
    if not env("BUFFER_API_KEY"):
        raise Blocked("BUFFER_API_KEY가 없습니다", "no_buffer_key")
    return {"Authorization": f"Bearer {env('BUFFER_API_KEY')}"}


def _check(r: httpx.Response) -> None:
    if r.status_code in (401, 403):
        raise Blocked(f"Buffer 권한 없음 ({r.status_code}). 키의 권한(posts, account, assets)을 확인하세요.", "buffer_no_access")
    if r.status_code == 429:
        raise Deferred("Buffer 무료 요청 한도 도달", "buffer_quota")
    if r.status_code >= 500:
        raise Deferred(f"Buffer 일시 오류 ({r.status_code})", "buffer_unavailable")
    if r.status_code >= 400:
        raise Blocked(f"Buffer 요청 거부 ({r.status_code}): {r.text[:160]}", "buffer_rejected")


def _gql(http, query: str, variables: dict | None = None) -> dict:
    r = http.post(API, headers=_headers(), json={"query": query, "variables": variables or {}})
    _check(r)
    d = r.json()
    if d.get("errors"):
        raise Blocked(f"Buffer 오류: {str(d['errors'][0].get('message'))[:160]}", "buffer_rejected")
    return d["data"]


def channel(http) -> tuple[str, dict]:
    """연결된 틱톡 채널 하나. 여러 개면 설정에 적은 이름과 같은 것을 쓴다. 엉뚱한 계정에 올리지 않도록 애매하면 멈춘다."""
    found = []
    for o in _gql(http, "query { account { organizations { id } } }")["account"]["organizations"]:
        q = "query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name service isDisconnected isLocked isQueuePaused } }"
        found += [(o["id"], c) for c in _gql(http, q, {"o": o["id"]})["channels"] if c["service"] == "tiktok"]
    want = env("BUFFER_TIKTOK_NAME")
    if want:
        found = [f for f in found if f[1]["name"].lstrip("@").lower() == want.lstrip("@").lower()]
    if len(found) != 1:
        raise Blocked("Buffer에 연결된 틱톡 채널이 없습니다" if not found else "틱톡 채널이 여러 개입니다. BUFFER_TIKTOK_NAME에 조랭이 계정 이름을 넣어 주세요.", "buffer_channel")
    org, c = found[0]
    if c["isDisconnected"] or c["isLocked"] or c["isQueuePaused"]:
        raise Blocked("Buffer의 틱톡 채널이 끊겼거나 멈춰 있습니다. Buffer에서 다시 연결해 주세요.", "buffer_channel")
    return org, c


def label(t: datetime) -> str:
    return f"{t:%m월 %d일 %H:%M}"


def slot(t: datetime, taken=()) -> datetime | None:
    """게시 시각. 오늘 게시 시각 전이면 그 시각, 한 시간 안쪽으로 늦었으면 바로(None), 더 늦으면 내일 그 시각. 이미 예약이 있는 날(taken)은 건너뛴다."""
    h, m = map(int, cfg()["delivery"]["post_time"].split(":"))
    due = t.astimezone(KST).replace(hour=h, minute=m, second=0, microsecond=0)
    if t >= due - timedelta(minutes=5):
        if t < due + timedelta(hours=1) and label(due) not in taken:
            return None
        due += timedelta(days=1)
    while label(due) in taken:
        due += timedelta(days=1)
    return due


def _upload(http, video: Path, org: str) -> str:
    size = video.stat().st_size
    if size > MAX_UPLOAD:
        raise Blocked("영상이 100MB보다 큽니다", "buffer_rejected")
    b64 = lambda s: base64.b64encode(s.encode()).decode()
    r = http.post(UPLOAD, content=video.read_bytes(), headers=_headers() | {
        "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream", "Upload-Length": str(size),
        "Upload-Metadata": f"filename {b64(video.name)},organizationId {b64(org)}"})
    _check(r)
    d = r.json()
    if d.get("status") != "ready" or not d.get("id"):
        raise Deferred("Buffer가 영상을 아직 처리하지 못했습니다", "buffer_unavailable")
    return d["id"]


CREATE = """mutation($input: CreatePostInput!) { createPost(input: $input) {
  __typename ... on PostActionSuccess { post { id dueAt } } ... on MutationError { message } } }"""


def schedule(video: Path, text: str, taken=(), transport=None) -> tuple[str, str | None]:
    """영상을 올리고 게시를 예약한다. (게시물 ID, 예약 시각 또는 None=바로 게시)"""
    with httpx.Client(timeout=180, transport=transport) as http:
        try:
            org, ch = channel(http)
            asset = _upload(http, video, org)
        except httpx.HTTPError as e:                    # 아직 게시물을 만들기 전이라 다음에 다시 해도 안전하다
            raise Deferred(f"Buffer 연결 실패 ({type(e).__name__})", "buffer_unavailable") from e
        due = slot(now(), taken)
        body = {"channelId": ch["id"], "text": text, "schedulingType": "automatic", "mode": "customScheduled" if due else "shareNow", "aiAssisted": True,
                "assets": [{"video": {"id": asset, "metadata": {"thumbnailOffset": 1000}}}], "metadata": {"tiktok": {"isAiGenerated": True}}}
        if due:
            body["dueAt"] = due.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        try:
            d = _gql(http, CREATE, {"input": body})["createPost"]
        except (httpx.HTTPError, ValueError) as e:
            raise Uncertain("Buffer에 예약됐는지 확인하지 못했습니다. Buffer 앱에서 확인해 주세요.") from e
        except Deferred as e:
            if e.code == "buffer_unavailable":           # 5xx: 예약이 됐을 수도 있다
                raise Uncertain("Buffer에 예약됐는지 확인하지 못했습니다. Buffer 앱에서 확인해 주세요.") from e
            raise
        if d["__typename"] != "PostActionSuccess":
            raise Blocked(f"Buffer가 예약을 거절했습니다: {str(d.get('message'))[:160]}", "buffer_rejected")
        return d["post"]["id"], label(due) if due else None


def status(post_id: str, transport=None) -> tuple[str, str | None]:
    """(scheduled | sending | sent | error ..., 틱톡 주소 또는 오류 내용)"""
    with httpx.Client(timeout=60, transport=transport) as http:
        try:
            p = _gql(http, "query($id: PostId!) { post(input: {id: $id}) { status externalLink error { message } } }", {"id": post_id})["post"]
        except (httpx.HTTPError, ValueError) as e:
            raise Deferred(f"Buffer 연결 실패 ({type(e).__name__})", "buffer_unavailable") from e
        except Blocked as e:
            if e.code == "buffer_rejected":              # 예약 목록에서 지운 게시물
                return "gone", None
            raise
    if not p:
        return "gone", None
    return p["status"], (p.get("error") or {}).get("message") or p.get("externalLink")


def ready() -> str:
    """연결 점검. 게시하지 않는다."""
    with httpx.Client(timeout=60) as http:
        return channel(http)[1]["name"]
