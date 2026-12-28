"""Buffer 자동 게시: 가짜 서버로 요청 모양, 중복 방지, 실패 처리를 확인한다."""
import base64, json
from datetime import datetime
import httpx
import pytest
from imjr import buffer, pipeline, prompts, state as st
from imjr.core import KST, Blocked, Deferred


class Server:
    def __init__(self, channels=None, create=None, upload=201):
        self.channels = channels if channels is not None else [{"id": "c1", "name": "jorangi", "service": "tiktok"}, {"id": "c2", "name": "other", "service": "youtube"}]
        self.create, self.upload, self.posts, self.meta = create, upload, [], None

    def __call__(self, r):
        assert r.headers["authorization"] == "Bearer buf-test-key-0123456789"
        if r.url.host == "uploads.buffer.com":
            self.meta = dict(p.split(" ") for p in r.headers["upload-metadata"].split(","))
            assert int(r.headers["upload-length"]) == len(r.content)
            return httpx.Response(self.upload, json={"id": "asset1", "status": "ready"})
        b = json.loads(r.content); q = b["query"]
        if "createPost" in q:
            self.posts.append(b["variables"]["input"])
            if isinstance(self.create, Exception): raise self.create
            return httpx.Response(200, json={"data": {"createPost": self.create or {"__typename": "PostActionSuccess", "post": {"id": "p1", "dueAt": None}}}})
        if "organizations" in q:
            return httpx.Response(200, json={"data": {"account": {"organizations": [{"id": "o1"}]}}})
        base = {"isDisconnected": False, "isLocked": False, "isQueuePaused": False}
        return httpx.Response(200, json={"data": {"channels": [base | c for c in self.channels]}})


@pytest.fixture
def go(monkeypatch, tmp_path):
    monkeypatch.setenv("BUFFER_API_KEY", "buf-test-key-0123456789")
    v = tmp_path / "master.mp4"; v.write_bytes(b"video" * 100)
    def run(server, at=(17, 0), taken=()):
        monkeypatch.setattr(buffer, "now", lambda: datetime(2026, 12, 29, *at, tzinfo=KST))
        return buffer.schedule(v, "문구", taken, httpx.MockTransport(server))
    return run


def test_scheduled_public_with_ai_label(go):
    s = Server()
    assert go(s) == ("p1", "12월 30일 07:30")
    p = s.posts[0]
    assert p["channelId"] == "c1" and p["mode"] == "customScheduled" and p["schedulingType"] == "automatic" and p["dueAt"] == "2026-12-29T22:30:00.000Z"
    assert p["metadata"]["tiktok"]["isAiGenerated"] is True and p["assets"][0]["video"]["id"] == "asset1" and p["text"] == "문구"
    assert base64.b64decode(s.meta["organizationId"]) == b"o1" and base64.b64decode(s.meta["filename"]) == b"master.mp4"


@pytest.mark.parametrize("at,mode,due", [((6, 0), "customScheduled", "2026-12-28T22:30:00.000Z"), ((7, 28), "shareNow", None), ((8, 20), "shareNow", None),
                                         ((9, 15), "customScheduled", "2026-12-29T22:30:00.000Z"), ((23, 50), "customScheduled", "2026-12-29T22:30:00.000Z")])
def test_video_is_posted_only_in_the_morning(go, at, mode, due):
    s = Server(); go(s, at)
    assert s.posts[0]["mode"] == mode and s.posts[0].get("dueAt") == due


@pytest.mark.parametrize("at,taken,want", [((17, 0), {"12월 30일 07:30"}, "12월 31일 07:30"), ((7, 40), {"12월 29일 07:30"}, "12월 30일 07:30"),
                                            ((6, 0), {"12월 29일 07:30", "12월 30일 07:30"}, "12월 31일 07:30")])
def test_one_post_per_day(go, at, taken, want):
    assert go(Server(), at, taken)[1] == want


@pytest.mark.parametrize("channels", [[], [{"id": "a", "name": "one", "service": "tiktok"}, {"id": "b", "name": "two", "service": "tiktok"}], [{"id": "a", "name": "one", "service": "tiktok", "isDisconnected": True}]])
def test_unclear_channel_never_posts(go, channels):
    s = Server(channels)
    with pytest.raises(Blocked):
        go(s)
    assert not s.posts


def test_channel_chosen_by_name(go, monkeypatch):
    monkeypatch.setenv("BUFFER_TIKTOK_NAME", "@Two")
    s = Server([{"id": "a", "name": "one", "service": "tiktok"}, {"id": "b", "name": "two", "service": "tiktok"}]); go(s)
    assert s.posts[0]["channelId"] == "b"


@pytest.mark.parametrize("server,error", [(Server(upload=503), Deferred), (Server(upload=403), Blocked), (Server(create={"__typename": "InvalidInputError", "message": "x"}), Blocked),
                                          (Server(create=httpx.ReadTimeout("t")), buffer.Uncertain)])
def test_errors(go, server, error):
    with pytest.raises(error):
        go(server)


def buffered(monkeypatch, result):
    calls = []
    def fake(video, text, taken=()):
        calls.append(text)
        if isinstance(result, Exception): raise result
        return result
    monkeypatch.setenv("TIKTOK_DELIVERY", "buffer"); monkeypatch.setattr(buffer, "schedule", fake)
    return calls


def test_good_video_is_scheduled_once(world, state, storage, monkeypatch):
    calls = buffered(monkeypatch, ("p1", "12월 30일 07:30")); now_state = ["scheduled", None]
    monkeypatch.setattr(buffer, "status", lambda i: tuple(now_state))
    j = pipeline.daily(state, storage); pipeline.daily(state, storage)
    title, body = world.calls["issue"][0]
    assert j["status"] == st.SENT and len(calls) == 1 and prompts.AI_NOTE in calls[0] and "자동 게시 예약" in title and "07:30" in body and len(world.calls["issue"]) == 1
    now_state[:] = ["sent", "https://www.tiktok.com/x"]; pipeline.daily(state, storage)
    assert state.job(j["id"])["status"] == st.POSTED and state.history[0]["publish_status"] == st.POSTED and len(calls) == 1


@pytest.mark.parametrize("result", ["error", "gone", "unknown"])
def test_after_schedule(world, state, storage, monkeypatch, result):
    calls = buffered(monkeypatch, ("p1", "12월 30일 07:30"))
    def status(i):
        if result == "unknown": raise Blocked("권한", "buffer_no_access")
        return result, "틱톡이 거절함"
    monkeypatch.setattr(buffer, "status", status)
    j = pipeline.daily(state, storage); pipeline.daily(state, storage)
    want = {"error": st.READY, "gone": st.REJECTED, "unknown": st.SENT}[result]
    assert state.job(j["id"])["status"] == want and len(calls) == 1 and len(world.calls["issue"]) == (2 if result == "error" else 1)


@pytest.mark.parametrize("error,flag", [(buffer.Uncertain("모름"), "UNCERTAIN"), (Blocked("채널 없음", "buffer_channel"), "FAILED")])
def test_failed_schedule_tells_user_and_never_repeats(world, state, storage, monkeypatch, error, flag):
    calls = buffered(monkeypatch, error)
    j = pipeline.daily(state, storage); pipeline.daily(state, storage)
    assert j["status"] == st.READY and j["tiktok_sent"] == flag and len(calls) == 1 and str(error) in world.calls["issue"][0][1]


def test_held_video_is_never_posted(world, state, storage, monkeypatch):
    from conftest import FAIL
    calls = buffered(monkeypatch, ("p1", None)); world.video = FAIL
    assert pipeline.daily(state, storage)["status"] == st.HOLD and not calls


def test_video_made_before_connecting_is_scheduled(world, state, storage, monkeypatch):
    j = pipeline.daily(state, storage); assert j["status"] == st.READY and j["notified"]
    calls = buffered(monkeypatch, ("p1", "12월 30일 07:30")); monkeypatch.setattr(buffer, "status", lambda i: ("scheduled", None))
    pipeline.daily(state, storage); pipeline.daily(state, storage)
    assert state.job(j["id"])["status"] == st.SENT and len(calls) == 1 and world.calls["video"] == len(j["shots"])
