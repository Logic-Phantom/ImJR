"""완성된 영상을 보고 틱톡 제목·설명·해시태그를 쓴다 (Gemini 무료 등급). 쓰지 못했거나 규칙에 어긋나면 준비된 문구를 그대로 쓴다."""
from __future__ import annotations
import difflib, re
from pathlib import Path
from . import prompts, review
from .core import log

FIXED = ("#조랭이", "#AI영상")
# 확인하지 않은 사실, 광고, 링크, 실제로 한 행동이라는 주장은 쓰지 않는다
BANNED = re.compile(r"https?:|www\.|[@#<>`*\[\]]|\d\s*(?:kg|킬로|살|세|개월|만|천|%)|협찬|광고|무료|이벤트|팔로우|구독|링크|실화|실제로|진짜로|훈련|병원|치료|효과|먹여|급여|수컷|암컷|댕청|멍청|바보", re.I)
TAG = re.compile(r"#?([가-힣A-Za-z0-9_]{2,20})")


def _clean(r: dict | None, base: dict, recent: list[str]) -> dict | None:
    if not isinstance(r, dict):
        return None
    title, desc = (" ".join(str(r.get(k) or "").split()) for k in ("title", "description"))
    if not (6 <= len(title) <= 40 and 15 <= len(desc) <= 160) or any(BANNED.search(t) or not re.search("[가-힣]", t) for t in (title, desc)):
        return None
    if any(difflib.SequenceMatcher(None, title, t).ratio() > 0.8 for t in recent):
        return None
    raw = r.get("hashtags") if isinstance(r.get("hashtags"), list) else []
    tags = ["#" + m.group(1) for t in raw if (m := TAG.fullmatch(str(t).strip())) and not BANNED.search(m.group(1))]
    middle = [t for t in dict.fromkeys(tags + base["hashtags"]) if t not in FIXED][:3]
    return base | {"video_title": title, "video_description": f"{title}\n{desc}\n{prompts.AI_NOTE}", "hashtags": [FIXED[0], *middle, FIXED[1]], "text_source": "ai"}


def write(job: dict, stills: list[Path], recent: list[str], transport=None) -> dict:
    base = job["metadata"]
    ask = ("너는 강아지 조랭이의 틱톡 계정 글을 쓰는 사람이다. 아래 장면은 조랭이 사진으로 만든 AI 영상이다. 화면에 실제로 보이는 것만 바탕으로 한국어 글을 쓴다.\n"
           f"기획: {job['prompt_ko']}\n"
           "강아지를 부를 때는 항상 조랭이라고 쓴다. 놀리거나 낮춰 부르지 않는다.\n"
           "title: 6~30자. 첫 줄만 보고도 끝까지 보고 싶어지는 짧고 웃긴 한마디. 보는 사람이 공감할 상황이나 조랭이의 속마음.\n"
           "description: 20~120자, 한두 문장. 영상의 재미를 살리고 마지막은 댓글을 달고 싶어지는 가벼운 질문.\n"
           "hashtags: 내용에 맞는 태그 3개. 한국어 2개, 영어 1개.\n"
           "금지: 나이·몸무게·성별·품종 같은 확인하지 않은 사실, 실제로 이렇게 했다는 주장, 광고, 링크, 팔로우 요청, 제목과 설명 안의 해시태그.\n"
           + (f"최근에 쓴 제목과 겹치지 않게: {' / '.join(recent[-10:])}\n" if recent else "") + 'JSON만 답한다: {"title": "", "description": "", "hashtags": ["", "", ""]}')
    got = _clean(review.gemini_json([{"text": ask}, *[review._part(p, 512) for p in stills]], transport), base, recent)
    log(f"게시 문구: {'영상을 보고 새로 씀' if got else '준비된 문구 사용'}")
    return got or base | {"text_source": "template"}
