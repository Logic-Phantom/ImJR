"""생성 공급자 모음. 새 공급자는 아래 두 모양 중 하나로 만들고 등록만 하면 된다.

키프레임: available() / cost(refs) -> (장부 종류, 양) / generate(prompt, refs, seed, out)
영상:     mode("auto"|"manual") / available() / cost(seconds) / generate(keyframe, prompt, negative, seconds, seed, out)
추가 조건: 공식 문서에서 무료 조건과 자동화 허용을 확인한 서비스만 넣는다 (docs/PROMPT_REVIEW.md).
"""
from ..core import Blocked, cfg, env
from .cloudflare_klein import CloudflareKlein
from .hf_klein import HFKlein
from .hf_wan22 import HFWan22
from .pixverse_manual import PixVerseManual

KEYFRAME = {p.name: p for p in (CloudflareKlein, HFKlein)}
VIDEO = {p.name: p for p in (HFWan22, PixVerseManual)}


def keyframe_provider():
    for name in cfg()["keyframe"]["order"]:
        if (p := KEYFRAME[name]()).available():
            return p
    raise Blocked("키프레임을 만들 공급자가 없습니다. HF_TOKEN 또는 Cloudflare 키를 등록하세요.", "no_keyframe_provider")


def video_provider():
    name = "pixverse_manual" if env("VIDEO_GENERATION_MODE", "auto") == "manual" else env("VIDEO_PROVIDER", "hf_wan22")
    if name not in VIDEO:
        raise Blocked(f"모르는 영상 공급자: {name}", "bad_video_provider")
    p = VIDEO[name]()
    if not p.available():
        raise Blocked(f"{name}에 필요한 비밀 값이 없습니다", "no_video_provider")
    return p
