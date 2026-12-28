from datetime import timedelta
import pytest
from imjr import budget, planner, prompts, state as st
from imjr.core import Blocked, Deferred, concepts, guard_free, mask, now

BANNED = ("chocolate", "grape", "raisin", "onion", "garlic", "avocado", "macadamia", "xylitol")


def fill(state, days):
    out = []
    for i in range(days):
        d = now() + timedelta(days=i); jid = f"{d:%Y%m%d}-01"
        p = planner.plan(state, d, jid)
        state.jobs.append({"id": jid, "date": d.date().isoformat(), "status": st.POSTED, "created_at": d.isoformat(), **p}); out.append(p)
    return out


def test_no_repeat_for_90_days(state):
    plans = fill(state, 90)
    for i, p in enumerate(plans):
        assert p["combo_key"] not in {q["combo_key"] for q in plans[max(0, i - 29):i]}, "30일 안에 같은 조합"
        assert p["concept"] not in {q["concept"] for q in plans[max(0, i - 5):i] if q["content_type"] == p["content_type"]}, "콘셉트 간격"
    kinds = [p["content_type"] for p in plans]
    assert all(len(set(kinds[i:i + 3])) > 1 for i in range(88)), "같은 유형 3일 연속"
    assert 30 <= kinds.count("dance") <= 60 and len({p["concept"] for p in plans}) == 20


def test_same_job_id_same_plan(state):
    assert planner.plan(state, now(), "20270101-01") == planner.plan(state, now(), "20270101-01")


def test_all_concepts_follow_rules():
    c = concepts()
    assert len(c["dance"]) == len(c["cooking"]) == 10
    assert all(1 <= len(d["moves"]) <= 3 for d in c["dance"]) and all(len(d["steps"]) == 3 for d in c["cooking"])
    text = str([d["steps"] for d in c["cooking"]]).lower()
    assert not [b for b in BANNED if b in text], "개에게 해로운 식재료"
    assert not [w for w in ("knife", "flame", "frying", "hot oil", "stove") if w in text]


@pytest.mark.parametrize("kind", planner.TYPES)
def test_prompt_fields_and_identity(state, kind):
    for con in concepts()[kind]:
        p = {"content_type": kind, "concept": con["id"], "env": (con.get("envs") or concepts()["cooking_envs"])[0], "outfit": 0, "camera": 0, "light": 0, "ending": 0}
        b = prompts.build(p)
        assert all(b[k] for k in ("content_type", "scene_concept", "reference_image", "main_action", "secondary_action", "environment", "camera_direction", "lighting",
                                  "motion_description", "duration", "aspect_ratio", "positive_prompt", "negative_prompt", "korean_prompt_summary"))
        assert len(b["shots"]) == (1 if kind == "dance" else 3) and 5 <= b["duration"] <= 11
        for s in b["shots"]:
            assert "wispy white fur" in s["keyframe_prompt"] and "the same white as the body" in s["keyframe_prompt"] and "folded drop ears" in s["keyframe_prompt"] and "stay exactly the same" in s["prompt_en"]
            assert "Photorealistic" in s["prompt_en"] and s["prompt_en"].isascii() and s["keyframe_prompt"].isascii()
        assert len(prompts.build(p, story=False)["shots"]) == 1
        m = prompts.metadata(p, "x"); text = prompts.caption(m)
        assert prompts.AI_NOTE in text and m["requires_ai_disclosure"] and len(m["hashtags"]) == 5 and len(text) < 2200


def test_hashtags_differ_between_concepts():
    base = {"env": "kitchen_cream", "outfit": 0, "camera": 0, "light": 0, "ending": 0, "content_type": "cooking"}
    sets = {tuple(prompts.metadata(base | {"concept": c["id"]}, "x")["hashtags"]) for c in concepts()["cooking"]}
    assert len(sets) == 10


def test_budget_blocks_before_limit(state):
    one = budget.video_gpu_seconds(5)
    assert 70 < one < 80 and 3 * budget.video_gpu_seconds(3.5) < 240
    budget.reserve(state, budget.GPU, one, "a", "video"); budget.reserve(state, budget.GPU, one, "a", "video"); budget.reserve(state, budget.GPU, one, "a", "video")
    with pytest.raises(Deferred) as e:
        budget.reserve(state, budget.GPU, one, "b", "video")
    assert e.value.code == "free_quota_guard" and len(state.ledger) == 3
    state.ledger[0]["at"] = (now() - timedelta(hours=25)).isoformat()          # 24시간이 지나면 다시 쓸 수 있다
    budget.reserve(state, budget.GPU, one, "b", "video")


def test_budget_survives_restart(state):
    budget.reserve(state, budget.NEURONS, 800, "a", "keyframe")
    again = st.State(state.dir)
    assert budget.used(again, budget.NEURONS) == 800 and not budget.room(again, budget.NEURONS, 120)


@pytest.mark.parametrize("name,value", [("ENABLE_PAID_API", "true"), ("ENABLE_BROWSER_AUTOMATION", "true"), ("FREE_VIDEO_MODE", "false")])
def test_paid_and_browser_settings_refused(monkeypatch, name, value):
    guard_free()
    monkeypatch.setenv(name, value)
    with pytest.raises(Blocked):
        guard_free()


def test_mask_hides_secrets(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "supersecret1")
    s = mask("x supersecret1 hf_abcdefghijkl https://a?access_token=zzz&b=1")
    assert "supersecret1" not in s and "hf_abc" not in s and "zzz" not in s and "b=1" in s


def test_light_fits_place(state):
    from imjr.core import now
    for i in range(120):
        c = planner.plan(state, now(), f"light-{i}")
        assert c["light"] in concepts()["envs"][c["env"]].get("lights", [0, 1, 2])
        assert not (c["env"] in ("living_evening", "stage") and c["light"] != 3)
