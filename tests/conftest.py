"""공통 준비물. 외부 서비스는 전부 가짜이고, 진짜 주소로 나가는 요청은 막는다."""
import socket, subprocess
import pytest
from PIL import Image
from imjr import core, notify, pipeline, providers, refs, review, state as st
from imjr.core import SECRETS
from imjr.storage import LocalStorage


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    for k in (*SECRETS, "ENABLE_PAID_API", "FREE_VIDEO_MODE", "ENABLE_BROWSER_AUTOMATION", "VIDEO_PROVIDER", "VIDEO_GENERATION_MODE", "MAX_DAILY_VIDEO_CREDIT", "TIKTOK_DELIVERY", "BUFFER_TIKTOK_NAME", "DRY_RUN"):
        monkeypatch.delenv(k, raising=False)
    for mod in (core, refs):
        monkeypatch.setattr(mod, "WORK", tmp_path / "work")
    real = socket.socket.connect
    def connect(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"테스트에서 외부 접속: {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", connect)
    review.LAST.clear(); review._calls = 0


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    """움직이는 도형 영상 (강아지가 아닌 시험용)."""
    d = tmp_path_factory.mktemp("clip")
    def make(name="a", seconds=2.2, size="270x480", src="testsrc2", fps=16, extra=()):
        out = d / f"{name}.mp4"
        if not out.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=s={size}:r={fps}" if "=" not in src else src, "-t", str(seconds), *extra,
                            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(out)], check=True)
        return out
    return make


@pytest.fixture
def state(tmp_path):
    return st.State(tmp_path / "state")


@pytest.fixture
def storage(tmp_path):
    s = LocalStorage(tmp_path / "store")
    for i, r in enumerate(("face", "sit", "front", "lie")):
        p = tmp_path / f"{r}.jpg"
        Image.new("RGB", (640, 640), (200 + i, 190, 180)).save(p)
        s.put(p, refs.key(r))
    return s


PASS = {"verdict": "PASS", "identity": 90, "failed": [], "reason": "", "model": "gemini-3.8-flash"}
FAIL = {"verdict": "FAIL", "identity": 40, "failed": ["paw_count"], "reason": "발이 다섯 개로 보입니다", "model": "gemini-3.8-flash"}


@pytest.fixture
def world(monkeypatch, clip):
    """전체 흐름용 가짜 세계. w.calls로 호출 횟수를, w.*_error로 고장을 흉내 낸다."""
    class W:
        calls = {"keyframe": 0, "video": 0, "issue": []}
        keyframe_error = video_error = None
        still = [PASS]; video = PASS; closed = None
    w = W(); w.calls = {"keyframe": 0, "video": 0, "issue": []}
    monkeypatch.setenv("HF_TOKEN", "hf_testtesttest"); monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-test"); monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf-test-token")

    def keyframe(self, prompt, photos, seed, out):
        w.calls["keyframe"] += 1
        if w.keyframe_error: raise w.keyframe_error
        Image.new("RGB", (768, 1328), (seed % 255, 90, 90)).save(out)
        return out

    def video(self, image, prompt, negative, seconds, seed, out):
        w.calls["video"] += 1
        if w.video_error: raise w.video_error
        out.write_bytes(clip(f"v{seed % 3}", src=f"testsrc2=s=270x480:r=16,hue=h={seed % 3 * 40}").read_bytes())
        return out
    for p in providers.KEYFRAME.values():
        monkeypatch.setattr(p, "generate", keyframe)
    monkeypatch.setattr(providers.HFWan22, "generate", video)
    n = iter(range(10**6))
    monkeypatch.setattr(review, "judge", lambda r, i, s, video, cuts=0, transport=None: w.video if video else w.still[min(next(n), len(w.still) - 1)])
    monkeypatch.setattr(notify, "open_issue", lambda t, b, transport=None: w.calls["issue"].append((t, b)) or len(w.calls["issue"]))
    monkeypatch.setattr(notify, "closed_as", lambda n, transport=None: w.closed)
    fake = {"codec": "h264", "width": 1080, "height": 1920, "fps": 30.0, "audio": "aac", "seconds": 6.6, "frames": 198, "bytes": 1}
    def master(srcs, music, out):            # 실제 인코딩은 test_media.py가 검사한다
        out.write_bytes(srcs[0].read_bytes()); return fake
    monkeypatch.setattr(pipeline.media, "master", master)
    monkeypatch.setattr(pipeline.music, "write", lambda path, *a: path)
    return w
