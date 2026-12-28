"""외부 서비스 규격: 가짜 서버로 요청 모양과 오류 처리를 확인한다."""
import base64, io, json, types
import httpx
import pytest
from cryptography.fernet import Fernet
from PIL import Image
from imjr import copywriter, core, keys, notify, prompts, providers, refs, review, tiktok
from imjr.core import Blocked, Deferred
from imjr.providers import hf_space
from imjr import storage as storage_mod
from imjr.storage import HFStorage


def png(size=(768, 1328)):
    b = io.BytesIO(); Image.new("RGB", size, (9, 9, 9)).save(b, "PNG"); return base64.b64encode(b.getvalue()).decode()


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "p.jpg"; Image.new("RGB", (900, 700), (200, 200, 190)).save(p); return p


def test_cloudflare_request_and_errors(monkeypatch, photo, tmp_path):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-test"); monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf-test-token")
    seen = []
    ok = httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={"result": {"image": png()}}))
    p = providers.CloudflareKlein(ok)
    assert Image.open(p.generate("hi", [photo] * 3, 7, tmp_path / "o.png")).size == (768, 1328)
    body = seen[0].content
    assert b'name="input_image_0"' in body and b'name="input_image_2"' in body and b'name="prompt"' in body and "flux-2-klein-4b" in str(seen[0].url)
    assert max(p._shrink(photo)[1]) < 512 and 110 < p.cost([photo] * 3)[1] < 130
    for code, kind, name in ((429, Deferred, "cloudflare_quota"), (403, Blocked, "cloudflare_no_access"), (500, Deferred, "cloudflare_unavailable")):
        with pytest.raises(kind) as e:
            providers.CloudflareKlein(httpx.MockTransport(lambda r, c=code: httpx.Response(c, text="x"))).generate("hi", [photo], 7, tmp_path / "x.png")
        assert e.value.code == name
    with pytest.raises(Deferred):
        providers.CloudflareKlein(httpx.MockTransport(lambda r: httpx.Response(200, json={"result": {}}))).generate("hi", [photo], 7, tmp_path / "x.png")


def test_space_quota_error_is_deferred(monkeypatch, photo, tmp_path):
    import gradio_client
    from gradio_client.exceptions import AppError
    calls = []
    class Fake:
        def __init__(self, *a, **k): pass
        def submit(self, **k):
            calls.append(k)
            return types.SimpleNamespace(result=lambda timeout: (_ for _ in ()).throw(AppError(message="You have exceeded your ZeroGPU quota (142s requested vs. 127s left)")))
    monkeypatch.setattr(gradio_client, "Client", Fake)
    with pytest.raises(Deferred) as e:
        providers.HFWan22().generate(photo, "p", "n", 3.5, 1, tmp_path / "v.mp4")
    assert e.value.code == "zerogpu_quota" and len(calls) == 1 and calls[0]["duration_seconds"] == 3.5
    assert Image.open(tmp_path / "wan_input.png").size == (480, 832)
    with pytest.raises(Deferred):
        hf_space.save({"path": str(tmp_path / "none")}, tmp_path / "v.mp4")


def answer(**k):
    d = {"identity_score": 88, "looks_real": True, "unsafe": False, "items": {i: True for i in review.ITEMS}, "reason_ko": ""} | k
    return lambda r: httpx.Response(200, json={"modelVersion": "gemini-3.8-flash", "candidates": [{"content": {"parts": [{"text": json.dumps(d)}]}}]})


@pytest.mark.parametrize("reply,verdict,failed", [
    (answer(), "PASS", None), (answer(identity_score=50), "FAIL", "identity_low"), (answer(unsafe=True), "FAIL", "unsafe"), (answer(looks_real=False), "FAIL", "not_realistic"),
    (answer(items={i: i != "paw_count" for i in review.ITEMS}), "FAIL", "paw_count"), (answer(items={}), "FAIL", "identity"),
    (lambda r: httpx.Response(429), "UNREVIEWED", None), (lambda r: httpx.Response(200, json={"candidates": []}), "UNREVIEWED", None)])
def test_review_verdicts(monkeypatch, photo, reply, verdict, failed):
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test-key")
    r = review.judge([photo], [photo], "scene", video=True, cuts=2, transport=httpx.MockTransport(reply))
    assert r["verdict"] == verdict and (failed is None or failed in r["failed"])


def test_review_without_key_never_passes(photo):
    assert review.judge([photo], [photo], "scene", video=False)["verdict"] == "UNREVIEWED"


def test_review_call_cap(monkeypatch, photo):
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test-key"); n = []
    t = httpx.MockTransport(lambda r: n.append(1) or httpx.Response(429))
    for _ in range(8): review.judge([photo], [photo], "s", video=False, transport=t)
    assert len(n) == core.cfg()["review"]["max_calls"]


class Tik:
    """틱톡 서버 흉내."""
    def __init__(self, init=None, put=201, status="SEND_TO_USER_INBOX", refresh="refresh-new-2"):
        self.init, self.put, self.status, self.refresh, self.log = init, put, status, refresh, []
    def __call__(self, r):
        u = str(r.url); self.log.append((r.method, u, r.headers.get("content-range"), r.content[:300] if r.method == "POST" else len(r.content)))
        if "oauth/token" in u:
            return httpx.Response(200, json={"access_token": "act", "refresh_token": self.refresh} if self.refresh else {"error": "invalid_grant"})
        if "inbox/video/init" in u:
            return httpx.Response(200, json=self.init or {"data": {"publish_id": "pid", "upload_url": "https://up.test/x"}, "error": {"code": "ok"}})
        if r.method == "PUT":
            if self.put is None: raise httpx.ReadTimeout("x")
            return httpx.Response(self.put)
        return httpx.Response(200, json={"data": {"status": self.status, "fail_reason": "frame_rate_check_failed"}, "error": {"code": "ok"}})


@pytest.fixture
def tik(monkeypatch, storage, tmp_path):
    monkeypatch.setattr(tiktok, "WORK", tmp_path / "w")
    monkeypatch.setenv("TOKEN_STORE_KEY", Fernet.generate_key().decode()); monkeypatch.setenv("TIKTOK_CLIENT_KEY", "ck-test"); monkeypatch.setenv("TIKTOK_CLIENT_SECRET", "cs-test-1")
    tiktok._save_token(storage, "refresh-old-1")
    v = tmp_path / "v.mp4"; v.write_bytes(b"0" * 3_000_000)
    return lambda server, size=None: (v.write_bytes(b"0" * size) if size else None, tiktok.send_draft(v, storage, httpx.MockTransport(server), wait=0, tries=2))[1]


def test_tiktok_draft_and_token_rotation(tik, storage):
    s = Tik(); assert tik(s) == "pid"
    assert [x[2] for x in s.log if x[0] == "PUT"] == ["bytes 0-2999999/3000000"]
    raw = storage.get(tiktok.TOKEN_KEY).read_bytes()
    assert b"refresh-new-2" not in raw and json.loads(tiktok._fernet().decrypt(raw))["refresh_token"] == "refresh-new-2"
    s2 = Tik(refresh="refresh-new-3"); tik(s2); assert b"refresh_token=refresh-new-2" in s2.log[0][3]


def test_tiktok_chunks_follow_rules(tik):
    s = Tik(); tik(s, 25_000_123)
    assert [x[2] for x in s.log if x[0] == "PUT"] == ["bytes 0-9999999/25000123", "bytes 10000000-25000122/25000123"]


@pytest.mark.parametrize("server,kind,code", [
    (Tik(refresh=None), Blocked, "tiktok_auth"), (Tik(init={"error": {"code": "scope_not_authorized"}}), Blocked, "tiktok_permission"),
    (Tik(init={"error": {"code": "spam_risk_too_many_pending_share"}}), Blocked, "tiktok_pending_drafts"), (Tik(init={"error": {"code": "rate_limit_exceeded"}}), Deferred, "tiktok_unavailable"),
    (Tik(put=500), Deferred, "upload_interrupted"), (Tik(put=None), tiktok.Uncertain, "tiktok_uncertain"),
    (Tik(status="FAILED"), Blocked, "tiktok_rejected"), (Tik(status="PROCESSING_UPLOAD"), tiktok.Uncertain, "tiktok_uncertain")])
def test_tiktok_errors(tik, server, kind, code):
    with pytest.raises(kind) as e:
        tik(server)
    assert e.value.code == code


def test_public_dataset_refused():
    api = types.SimpleNamespace(repo_info=lambda *a, **k: types.SimpleNamespace(private=False))
    with pytest.raises(Blocked) as e:
        HFStorage("x/y", api)
    assert e.value.code == "storage_public"


def test_dataset_owner_comes_from_token():
    api = types.SimpleNamespace(whoami=lambda: {"name": "me"}, repo_info=lambda *a, **k: types.SimpleNamespace(private=True))
    assert HFStorage("imjr-assets", api).link("a.mp4") == "https://huggingface.co/datasets/me/imjr-assets/blob/main/a.mp4"


def test_storage_errors_are_sorted():
    from huggingface_hub.errors import HfHubHTTPError
    def api(code):
        def boom(*a, **k): raise HfHubHTTPError("x", response=httpx.Response(code, request=httpx.Request("GET", "https://hf.test")))
        return types.SimpleNamespace(repo_info=boom)
    with pytest.raises(Blocked): HFStorage("x/y", api(403))
    with pytest.raises(Deferred): HFStorage("x/y", api(503))


def test_reference_copy_keeps_original(tmp_path, monkeypatch):
    monkeypatch.setattr(refs, "LOCAL", tmp_path / "refs")
    src = tmp_path / "orig.jpg"; ex = Image.Exif(); ex[0x010F] = "phone"
    Image.new("RGB", (2000, 3000), (240, 235, 220)).save(src, exif=ex); before = src.read_bytes()
    out = refs.prepare(src, "face", (100, 100, 1500, 2100))
    assert src.read_bytes() == before and max(Image.open(out).size) == 1024 and not Image.open(out).getexif()
    with pytest.raises(Blocked): refs.prepare(src, "face", (0, 0, 200, 200))
    with pytest.raises(Blocked): refs.prepare(src, "nobody")


def test_issue_state(monkeypatch):
    assert notify.open_issue("t", "b") is None
    monkeypatch.setenv("GITHUB_TOKEN", "gh-test-token")
    t = lambda d, c=200: httpx.MockTransport(lambda r: httpx.Response(c, json=d))
    assert notify.open_issue("t", "b", t({"number": 3}, 201)) == 3 and notify.closed_as(3, t({"state": "open"})) is None
    assert notify.closed_as(3, t({"state": "closed", "state_reason": "not_planned"})) == "not_planned" and notify.closed_as(3, t({}, 500)) is None


def test_keys_saved_only_when_accepted(monkeypatch, tmp_path, capsys):
    (tmp_path / ".env.example").write_text("HF_TOKEN=\nGEMINI_API_KEY=\n", encoding="utf8")
    monkeypatch.setattr(keys, "ROOT", tmp_path)
    good, refused = "hf_" + "a1B2" * 8, "AIza" + "x9_-" * 9
    typed, sent, asked = iter([f"\x16{good} ", refused, "", ""]), [], []
    monkeypatch.setattr(keys.getpass, "getpass", lambda p: next(typed))
    monkeypatch.setattr(keys.httpx, "get", lambda u, headers, timeout: asked.append(u) or httpx.Response(200 if "huggingface" in u else 400))
    monkeypatch.setattr(keys.subprocess, "run", lambda a, **k: sent.append((a, k["input"])) or types.SimpleNamespace(returncode=0))
    assert keys.setup() == 1
    text, out = (tmp_path / ".env").read_text(encoding="utf8"), capsys.readouterr().out
    assert f"HF_TOKEN={good}\n" in text and refused not in text and [s[1] for s in sent] == [good]
    assert good not in str(sent[0][0]) and good not in out and refused not in out and len(asked) == 2


@pytest.mark.parametrize("name,raw", [("HF_TOKEN", "개인 메모 내용"), ("HF_TOKEN", "AIza" + "x" * 35), ("GEMINI_API_KEY", "hf_" + "a" * 34),
                                      ("CLOUDFLARE_API_TOKEN", "hf_" + "a" * 34), ("CLOUDFLARE_API_TOKEN", "가" * 45), ("HF_TOKEN", "")])
def test_wrong_clipboard_never_leaves_pc(monkeypatch, name, raw):
    def fail(*a, **k):
        raise AssertionError("보내거나 저장하면 안 된다")
    monkeypatch.setattr(keys.httpx, "get", fail); monkeypatch.setattr(keys, "save", fail)
    ok, msg = keys.accept(name, raw)
    assert not ok and (not raw or raw not in msg)


def test_github_save_retries_and_hides_value(monkeypatch, tmp_path):
    (tmp_path / ".env.example").write_text("HF_TOKEN=\n", encoding="utf8")
    monkeypatch.setattr(keys, "ROOT", tmp_path); monkeypatch.setattr(keys.time, "sleep", lambda s: None)
    value, codes = "hf_" + "a1B2" * 8, iter([1, 0, 1, 1, 1])
    monkeypatch.setattr(keys.subprocess, "run", lambda a, **k: types.SimpleNamespace(returncode=next(codes), stderr=f"HTTP 500 {value}", stdout=""))
    keys.save("HF_TOKEN", value)
    with pytest.raises(keys.Blocked) as e:
        keys.save("HF_TOKEN", value)
    assert "HTTP 500" in str(e.value) and value not in str(e.value)


JOB = {"prompt_ko": "[댄스] 거실", "metadata": {"video_title": "기본", "video_description": f"기본\n설명\n{prompts.AI_NOTE}", "hashtags": ["#조랭이", "#강아지댄스", "#dancingdog", "#강아지", "#AI영상"]}}


def _writer(monkeypatch, photo, answer, recent=()):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    reply = httpx.MockTransport(lambda q: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}))
    return copywriter.write(JOB, [photo], list(recent), reply)


def test_post_text_is_written_from_video(monkeypatch, photo):
    m = _writer(monkeypatch, photo, {"title": "간식 소리 듣자마자 이 상태", "description": "거실이 무대가 됐어요. 여러분 집 강아지는 언제 제일 신나나요?", "hashtags": ["#춤추는강아지", "반려견", "dogdance", "나쁜 태그!"]})
    text = prompts.caption(m)
    assert m["text_source"] == "ai" and text.startswith("간식 소리 듣자마자 이 상태\n") and prompts.AI_NOTE in text
    assert m["hashtags"] == ["#조랭이", "#춤추는강아지", "#반려견", "#dogdance", "#AI영상"]


@pytest.mark.parametrize("title,desc", [("몸무게 2kg의 바이브", "거실이 무대가 됐어요. 여러분은 어떤가요?"), ("간식 소리 듣자마자", "실제로 배운 춤이에요. 신기하지 않나요 여러분?"), ("짧음", "거실이 무대가 됐어요. 여러분은 어떤가요?"),
                                        ("Only English title", "거실이 무대가 됐어요. 여러분은 어떤가요?"), ("최근에 쓴 제목이에요", "거실이 무대가 됐어요. 여러분은 어떤가요?")])
def test_bad_post_text_falls_back(monkeypatch, photo, title, desc):
    m = _writer(monkeypatch, photo, {"title": title, "description": desc, "hashtags": []}, ["최근에 쓴 제목이에요!"])
    assert m["text_source"] == "template" and m["video_title"] == "기본"


def test_storage_account_name_is_hidden(monkeypatch, capsys):
    monkeypatch.setattr(core, "_hidden", set()); monkeypatch.setenv("GITHUB_ACTIONS", "true")
    api = types.SimpleNamespace(whoami=lambda: {"name": "my-account"}, repo_info=lambda *a, **k: types.SimpleNamespace(private=True))
    s = HFStorage("imjr-assets", api)
    assert "::add-mask::my-account" in capsys.readouterr().out and "my-account" not in core.mask(s.link("final/a/master.mp4"))


def test_stuck_upload_is_cut_and_retried_once(monkeypatch, photo):
    import time
    monkeypatch.setattr(storage_mod, "LIMIT", 0.2); n = []
    def upload(**k):
        n.append(1)
        if len(n) != 2: time.sleep(1)
    api = types.SimpleNamespace(whoami=lambda: {"name": "me-test"}, repo_info=lambda *a, **k: types.SimpleNamespace(private=True), upload_file=upload)
    s = HFStorage("imjr-assets", api)
    assert s.put(photo, "a.jpg") == "a.jpg" and len(n) == 2
    with pytest.raises(Deferred):
        s.put(photo, "a.jpg")
    assert len(n) == 4
