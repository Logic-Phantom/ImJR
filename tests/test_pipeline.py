from datetime import timedelta
import pytest
from conftest import FAIL, PASS
from imjr import budget, media, pipeline, refs, state as st, tiktok
from imjr.core import Blocked, Deferred, bgm, concepts, now


def run(state, storage, **k):
    return pipeline.daily(state, storage, **k)


def test_dance_day_to_ready(world, state, storage):
    j = run(state, storage, content_type="dance")
    assert j["status"] == st.READY and j["final_object_key"] and world.calls["keyframe"] == 1 and world.calls["video"] == 1
    title, body = world.calls["issue"][0]
    assert "게시 준비" in title and "AI 생성 콘텐츠" in body and "07:30" in body and "#조랭이" in body and j["source_resolution"] == "270x480@16"
    assert f"final/{j['id']}/master.mp4" in body and "huggingface.co" not in body and str(storage.root) not in body
    assert storage.exists(f"jobs/{j['id']}/manifest.json") and storage.exists(f"jobs/{j['id']}/prompt-ko.txt")
    mood = next(c["mood"] for c in concepts()["dance"] if c["id"] == j["concept"])
    assert j["music"] in bgm()["moods"][mood], "어떤 곡을 썼는지 남긴다"


def test_cooking_story_has_three_shots_within_budget(world, state, storage):
    j = run(state, storage, content_type="cooking")
    assert j["status"] == st.READY and world.calls["video"] == 3 and len(j["shots"]) == 3
    assert budget.used(state, budget.GPU) < 240 and budget.used(state, budget.NEURONS) < 900


def test_cooking_falls_back_to_one_shot_without_cloudflare(world, state, storage, monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN")
    j = run(state, storage, content_type="cooking")
    assert j["keyframe_provider"] == "hf_klein" and len(j["shots"]) == 1 and budget.used(state, budget.GPU) < 240


def test_second_run_same_day_does_nothing(world, state, storage):
    a = run(state, storage); before = dict(world.calls, issue=len(world.calls["issue"]))
    b = run(st.State(state.dir), storage)
    assert a["id"] == b["id"] and dict(world.calls, issue=len(world.calls["issue"])) == before


def test_missing_reference_blocks_without_spending(world, state, storage):
    (storage.root / refs.key("face")).unlink()
    with pytest.raises(Blocked) as e:
        run(state, storage)
    assert e.value.code == "reference_missing" and not state.ledger and world.calls["keyframe"] == 0


def test_quota_error_defers_then_resumes_without_redoing(world, state, storage):
    world.video_error = Deferred("쿼터", "zerogpu_quota")
    with pytest.raises(Deferred):
        run(state, storage, content_type="cooking")
    assert state.jobs[0]["status"] == st.KEYFRAME and world.calls == {"keyframe": 3, "video": 1, "issue": []}
    world.video_error = None
    j = run(st.State(state.dir), storage)
    assert j["status"] == st.READY and world.calls["keyframe"] == 3 and len(j["shots"]) == 3


def test_resume_keeps_finished_shots(world, state, storage):
    real = pipeline.providers.HFWan22.generate
    def flaky(self, *a):
        if world.calls["video"] == 2:
            world.calls["video"] += 1; raise Deferred("끊김", "space_unavailable")
        return real(self, *a)
    pipeline.providers.HFWan22.generate = flaky
    try:
        with pytest.raises(Deferred):
            run(state, storage, content_type="cooking")
        j = run(st.State(state.dir), storage)
    finally:
        pipeline.providers.HFWan22.generate = real
    assert j["status"] == st.READY and world.calls["video"] == 4          # 2개 완성 + 실패 1 + 남은 1


def test_no_endless_retry(world, state, storage):
    world.keyframe_error = Deferred("장애", "cloudflare_unavailable")
    for _ in range(pipeline.MAX_ATTEMPTS):
        with pytest.raises(Deferred):
            run(state, storage)
    j = run(state, storage)
    assert j["status"] == st.FAILED and world.calls["keyframe"] == pipeline.MAX_ATTEMPTS
    assert run(state, storage)["id"] == j["id"] and world.calls["keyframe"] == pipeline.MAX_ATTEMPTS     # 같은 날 새로 만들지 않는다


def test_bad_keyframe_holds_before_gpu(world, state, storage):
    world.still = [FAIL]
    j = run(state, storage, content_type="dance")
    assert j["status"] == st.HOLD and world.calls["video"] == 0 and world.calls["keyframe"] == 2 and "검수 보류" in world.calls["issue"][0][0]


def test_second_candidate_used_when_first_fails(world, state, storage):
    world.still = [FAIL, PASS]
    assert run(state, storage, content_type="dance")["status"] == st.READY


@pytest.mark.parametrize("verdict", [FAIL, {"verdict": "UNREVIEWED", "identity": None, "failed": [], "reason": "자동 심사를 하지 못했습니다", "model": None}])
def test_bad_or_unreviewed_video_is_held(world, state, storage, monkeypatch, verdict):
    monkeypatch.setenv("TIKTOK_DELIVERY", "inbox")
    monkeypatch.setattr(tiktok, "send_draft", lambda *a, **k: pytest.fail("보류 영상을 보냈다"))
    world.video = verdict
    j = run(state, storage)
    assert j["status"] == st.HOLD and j["final_object_key"] and verdict["reason"] in world.calls["issue"][0][1]


def test_broken_or_duplicate_video_is_held(world, state, storage, monkeypatch):
    monkeypatch.setattr(media, "check_source", lambda p: (_ for _ in ()).throw(media.BadVideo("깨짐")))
    assert run(state, storage)["status"] == st.HOLD
    monkeypatch.undo()


def test_duplicate_video_detected(world, state, storage):
    a = run(state, storage, content_type="dance")
    real = pipeline.providers.HFWan22.generate
    pipeline.providers.HFWan22.generate = lambda self, i, p, n, sec, seed, out: real(self, i, p, n, sec, a["seed"], out)
    try:
        b = run(state, storage, content_type="dance", extra=True)
    finally:
        pipeline.providers.HFWan22.generate = real
    assert b["status"] == st.HOLD and b["error_code"] == "duplicate_video"


def test_closing_issue_records_post_once(world, state, storage):
    j = run(state, storage); world.closed = "completed"
    run(state, storage); run(state, storage)
    rows = [h for h in state.history if h["job_id"] == j["id"]]
    assert len(rows) == 1 and rows[0]["publish_status"] == st.POSTED and rows[0]["published_at"] and state.job(j["id"])["status"] == st.POSTED


def test_not_planned_means_rejected(world, state, storage):
    j = run(state, storage); world.closed = "not_planned"; run(state, storage)
    assert state.job(j["id"])["status"] == st.REJECTED


def test_failed_notification_is_retried(world, state, storage, monkeypatch):
    good = pipeline.notify.open_issue
    monkeypatch.setattr(pipeline.notify, "open_issue", lambda *a, **k: None)
    assert not run(state, storage).get("notified")
    monkeypatch.setattr(pipeline.notify, "open_issue", good)
    j = run(state, storage)
    assert j["notified"] and len(world.calls["issue"]) == 1 and world.calls["video"] == len(j["shots"])


def test_pixverse_manual_flow(world, state, storage, monkeypatch, clip):
    monkeypatch.setenv("VIDEO_GENERATION_MODE", "manual")
    j = run(state, storage, content_type="cooking")
    assert j["status"] == st.WAITING_SOURCE and world.calls["video"] == 0 and j["prompt_en"] in world.calls["issue"][0][1] and len(j["shots"]) == 1
    assert run(state, storage)["status"] == st.WAITING_SOURCE and len(world.calls["issue"]) == 1       # 영상이 없으면 계속 기다린다
    storage.put(clip("manual", 5), f"inbox/{j['id']}/source.mp4")
    assert run(state, storage)["status"] == st.READY


def test_old_unfinished_job_expires(world, state, storage):
    world.keyframe_error = Deferred("장애")
    with pytest.raises(Deferred):
        run(state, storage)
    old = state.jobs[0]; old["date"] = (now() - timedelta(days=5)).date().isoformat(); old["id"] = "old-01"; world.keyframe_error = None
    j = run(state, storage)
    assert state.job("old-01")["status"] == st.FAILED and j["status"] == st.READY


def test_tiktok_inbox_sent_once(world, state, storage, monkeypatch):
    sent = []
    monkeypatch.setenv("TIKTOK_DELIVERY", "inbox")
    monkeypatch.setattr(tiktok, "send_draft", lambda v, s: sent.append(v) or "pid1")
    j = run(state, storage); run(state, storage)
    assert j["status"] == st.SENT and len(sent) == 1 and "알림함" in world.calls["issue"][0][1]


@pytest.mark.parametrize("error,flag", [(tiktok.Uncertain("모름"), "UNCERTAIN"), (Blocked("권한", "tiktok_permission"), "FAILED")])
def test_tiktok_failure_keeps_video_and_notifies(world, state, storage, monkeypatch, error, flag):
    calls = []
    def boom(*a): calls.append(1); raise error
    monkeypatch.setenv("TIKTOK_DELIVERY", "inbox"); monkeypatch.setattr(tiktok, "send_draft", boom)
    j = run(state, storage); run(state, storage)
    assert j["status"] == st.READY and j["tiktok_sent"] == flag and len(calls) == 1 and len(world.calls["issue"]) == 1


def test_state_has_no_secret(world, state, storage):
    world.video_error = Deferred("오류 cf-test-token hf_testtesttest")
    with pytest.raises(Deferred):
        run(state, storage)
    text = "".join(p.read_text(encoding="utf8") for p in state.dir.iterdir())
    assert "cf-test-token" not in text and "hf_testtesttest" not in text
