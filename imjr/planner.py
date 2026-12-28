"""오늘 만들 콘텐츠 고르기: 유형 비율, 콘셉트 간격, 30일 조합 중복 방지."""
from __future__ import annotations
import hashlib, random
from datetime import datetime
from .core import Blocked, cfg, concepts

TYPES = ("dance", "cooking")
LABEL = {"dance": "AI DOG DANCE", "cooking": "AI DOG COOKING"}


def combo_key(c: dict) -> str:
    raw = "|".join(str(c[k]) for k in ("content_type", "concept", "env", "outfit", "camera", "light", "ending"))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def pick_type(rng: random.Random, recent: list[dict]) -> str:
    s = cfg()["selection"]
    last = [j["content_type"] for j in sorted(recent, key=lambda j: j["id"])][-s["max_same_type_in_row"]:]
    choice = rng.choices(TYPES, [s["ratio"][t] for t in TYPES])[0]
    if len(last) == s["max_same_type_in_row"] and set(last) == {choice} and all(s["ratio"][t] > 0 for t in TYPES):
        choice = TYPES[1 - TYPES.index(choice)]
    return choice


def plan(state, day: datetime, job_id: str, content_type: str | None = None) -> dict:
    """작업 ID가 같으면 결과도 같다 (재실행해도 계획이 바뀌지 않는다)."""
    c, s, rng = concepts(), cfg()["selection"], random.Random(job_id)
    recent = state.recent(day, s["combo_days"])
    kind = content_type or pick_type(rng, recent)
    if kind not in TYPES:
        raise Blocked(f"모르는 콘텐츠 유형: {kind}", "bad_content_type")
    used_combos = {j["combo_key"] for j in recent}
    cooling = {j["concept"] for j in state.recent(day, s["concept_days"]) if j["content_type"] == kind}
    pool = [x for x in c[kind] if x["id"] not in cooling] or list(c[kind])
    last_use = {j["concept"]: j["date"] for j in sorted(recent, key=lambda j: j["date"]) if j["content_type"] == kind}
    rng.shuffle(pool)
    pool.sort(key=lambda x: last_use.get(x["id"], ""))          # 오래 안 쓴 콘셉트부터
    for concept in pool:
        for _ in range(40):
            combo = {"content_type": kind, "concept": concept["id"], "env": rng.choice(concept.get("envs") or c["cooking_envs"]),
                     "outfit": rng.choices(range(len(c["outfits"][kind])), [3] + [1] * (len(c["outfits"][kind]) - 1))[0], "camera": rng.randrange(len(c["cameras"])),
                     "light": 0, "ending": rng.randrange(len(c["endings"]))}
            combo["light"] = rng.choice(c["envs"][combo["env"]].get("lights", [0, 1, 2]))      # 저녁 장소에 아침 햇살이 들지 않게
            if combo_key(combo) not in used_combos:
                return combo | {"combo_key": combo_key(combo), "seed": rng.randrange(1, 2**31 - 1)}
    raise Blocked("최근 30일에 쓰지 않은 조합이 없습니다. config/concepts.yaml에 콘셉트를 추가하세요.", "no_new_combo")
