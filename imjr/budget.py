"""무료 한도 장부. 외부에 요청하기 전에 먼저 적는다. 요청이 실패해도 지우지 않는다 (실제보다 많게 세는 쪽이 안전하다)."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from .core import Deferred, cfg, env, now

GPU, NEURONS, CREDITS = "gpu_seconds", "neurons", "pixverse_credits"


def used(state, kind: str) -> float:
    t = now()
    if kind == GPU:                                   # 첫 사용 24시간 뒤 초기화 → 최근 24시간 합계
        since = t - timedelta(hours=24)
    elif kind == NEURONS:                             # 00:00 UTC 초기화
        since = t.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        since = t.replace(hour=0, minute=0, second=0, microsecond=0)
    return sum(r["amount"] for r in state.ledger if r["kind"] == kind and datetime.fromisoformat(r["at"]) >= since)


def limit(kind: str) -> float:
    b = cfg()["budget"]
    return {GPU: b["gpu_seconds_per_24h"], NEURONS: b["neurons_per_utc_day"], CREDITS: float(env("MAX_DAILY_VIDEO_CREDIT", "30"))}[kind]


def room(state, kind: str, amount: float) -> bool:
    return used(state, kind) + amount <= limit(kind)


def reserve(state, kind: str, amount: float, job_id: str, what: str) -> None:
    if not room(state, kind, amount):
        raise Deferred(f"무료 한도 보호: {what}에 {amount:.0f} 필요, 사용 {used(state, kind):.0f}/{limit(kind):.0f} ({kind})", "free_quota_guard")
    state.ledger.append({"at": now().isoformat(timespec="seconds"), "kind": kind, "amount": round(amount, 1), "job_id": job_id, "what": what})
    state.save()


def video_gpu_seconds(seconds: float) -> float:
    """Wan 2.2 Space의 예약 공식(get_duration)과 같은 계산에 실측 배율을 곱한다."""
    v = cfg()["video"]
    frames = 1 + round(seconds * v["fps"])
    factor = frames * v["width"] * v["height"] / (81 * 832 * 624)
    return (10 + v["steps"] * 15 * factor ** 1.5) * cfg()["budget"]["gpu_reserve_factor"]


def keyframe_neurons(input_sizes: list[tuple[int, int]]) -> float:
    k, mp = cfg()["keyframe"], 1024 * 1024
    out = max(1.0, k["width"] * k["height"] / mp)
    return k["cloudflare"]["neurons_first_mp"] * out + k["cloudflare"]["neurons_input_mp"] * sum(w * h for w, h in input_sizes) / mp


def keyframe_gpu_seconds() -> float:
    return cfg()["keyframe"]["hf"]["reserve_seconds"] * cfg()["budget"]["gpu_reserve_factor"]
