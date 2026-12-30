"""설정·시간·로그·오류·비용 안전장치."""
from __future__ import annotations
import functools, os, re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
KST = timezone(timedelta(hours=9))
SECRETS = ("HF_TOKEN", "GEMINI_API_KEY", "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "TIKTOK_CLIENT_KEY",
           "TIKTOK_CLIENT_SECRET", "TOKEN_STORE_KEY", "GITHUB_TOKEN", "BUFFER_API_KEY")


_hidden: set[str] = set()


def hide(value: str) -> None:
    """비밀은 아니지만 공개 저장소의 로그·알림·기록에 남기지 않을 값 (저장소 계정 이름)."""
    if len(value) > 2 and value not in _hidden:
        _hidden.add(value)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::add-mask::{value}", flush=True)


class ImjrError(Exception):
    """code는 실행 요약과 작업 기록에 남는 원인 이름이다 (영문·밑줄만)."""
    code = "error"

    def __init__(self, msg: str, code: str | None = None):
        super().__init__(msg)
        self.code = code or self.code


class Blocked(ImjrError):
    """사람이 손봐야 풀린다: 사진 없음, 권한 없음, 설정 오류. 다시 시도하지 않는다."""
    code = "blocked"


class Deferred(ImjrError):
    """지금은 못 한다: 무료 한도 부족, 외부 서비스 지연. 상태를 남기고 다음 실행에서 이어 간다."""
    code = "deferred"


def load_env() -> None:
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf8").splitlines():
            k, sep, v = line.partition("=")
            if sep and v.strip() and not k.strip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip())


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def flag(name: str, default: bool) -> bool:
    return env(name, str(default)).lower() in ("1", "true", "yes", "on")


@functools.lru_cache
def _yaml(name: str) -> dict:
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf8"))


def cfg() -> dict:
    return _yaml("settings.yaml")


def concepts() -> dict:
    return _yaml("concepts.yaml")


def pet() -> dict:
    return _yaml("pet_profile.yaml")


def bgm() -> dict:
    return _yaml("music.yaml")


def now() -> datetime:
    return datetime.now(KST)


def mask(text: str) -> str:
    """로그와 기록에 비밀 값이 남지 않게 가린다."""
    for k in SECRETS:
        v = os.environ.get(k)
        if v and len(v) > 5:
            text = text.replace(v, "***")
    for v in _hidden:
        text = text.replace(v, "***")
    return re.sub(r"((?:access_token|refresh_token|key|token)=)[^&\s\"']+|\bhf_[A-Za-z0-9]{8,}", lambda m: (m.group(1) or "") + "***", text)


def log(msg: str) -> None:
    print(mask(f"[{now():%H:%M:%S}] {msg}"), flush=True)


def guard_free() -> None:
    """무료 원칙. 유료 호출이나 브라우저 조작 코드는 이 저장소에 없으므로, 켜려는 설정 자체를 오류로 본다."""
    if not flag("FREE_VIDEO_MODE", True) or flag("ENABLE_PAID_API", False):
        raise Blocked("유료 API는 지원하지 않습니다. FREE_VIDEO_MODE=true, ENABLE_PAID_API=false 로 두세요.", "paid_api_refused")
    if flag("ENABLE_BROWSER_AUTOMATION", False):
        raise Blocked("웹사이트 무인 조작은 지원하지 않습니다. ENABLE_BROWSER_AUTOMATION=false 로 두세요.", "browser_automation_refused")
