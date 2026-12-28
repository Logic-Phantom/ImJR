"""알림은 GitHub Issue로 보낸다. 이슈를 닫으면 '게시함'으로 기록한다. 저장소가 공개라 사진·영상은 붙이지 않고 비공개 링크만 적는다."""
from __future__ import annotations
import httpx
from .core import cfg, env, log, mask

LABEL = "조랭이"


def _call(method: str, path: str, transport=None, **kw):
    if not env("GITHUB_TOKEN"):
        return None
    try:
        with httpx.Client(timeout=30, transport=transport, headers={"Authorization": f"Bearer {env('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"}) as c:
            r = c.request(method, f"https://api.github.com/repos/{cfg()['delivery']['github_repo']}{path}", **kw)
        if r.is_success:
            return r.json()
        log(f"GitHub 알림 오류 {r.status_code}")
    except (httpx.HTTPError, ValueError) as e:
        log(f"GitHub 알림 실패 ({type(e).__name__})")
    return None


def open_issue(title: str, body: str, transport=None) -> int | None:
    r = _call("POST", "/issues", transport, json={"title": title, "body": mask(body), "labels": [LABEL]})
    return r and r.get("number")


def closed_as(number: int, transport=None) -> str | None:
    """열려 있으면 None, '완료'로 닫았으면 completed, '계획 없음'으로 닫았으면 not_planned."""
    r = _call("GET", f"/issues/{number}", transport)
    return (r.get("state_reason") or "completed") if r and r.get("state") == "closed" else None
