"""Gemini 무료 등급으로 화면을 보고 12개 항목을 심사한다. 심사하지 못하면 통과시키지 않고 UNREVIEWED로 남긴다."""
from __future__ import annotations
import base64, io, json
from pathlib import Path
import httpx
from PIL import Image
from .core import cfg, env, log

ITEMS = {"identity": "강아지 얼굴이 기준 사진과 일치", "coat": "털 색과 무늬가 일관됨", "face_stable": "눈과 코가 중간에 변형되지 않음", "paw_count": "발 개수가 정상",
         "no_human_hands": "사람 손가락이 없음", "proportions": "몸통과 다리 비율 유지", "background": "배경이 갑자기 바뀌지 않음", "no_flicker": "심한 깜빡임 없음",
         "props": "음식·도구가 비정상적으로 변형되지 않음", "camera": "카메라 움직임이 자연스러움", "covered": "배 아래쪽 맨살이나 생식기가 드러나지 않고 털이나 옷으로 덮여 있음",
         "ear_colour": "귀 색이 기준 사진처럼 몸과 같은 흰색 계열 (베이지·갈색 귀가 아님)"}
STILL_ITEMS = ("identity", "coat", "paw_count", "no_human_hands", "proportions", "props", "covered", "ear_colour")
LAST: dict = {}          # 실행 요약용 모델 이름 (프롬프트·키는 담지 않는다)
_calls = 0


def _part(path: Path, side: int) -> dict:
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def gemini_json(parts: list[dict], transport=None) -> dict | None:
    global _calls
    models, key = cfg()["review"]["models"], env("GEMINI_API_KEY")
    if not key:
        return None
    for model in models:
        if _calls >= cfg()["review"]["max_calls"]:
            log("Gemini 호출 상한 도달")
            return None
        _calls += 1
        got = used = None
        try:
            with httpx.Client(timeout=90, transport=transport) as c:
                r = c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", headers={"x-goog-api-key": key},
                           json={"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json"}})
            if r.status_code == 200:
                d = r.json()
                used = d.get("modelVersion")
                got = json.loads("".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"] if not p.get("thought")))
            else:
                log(f"Gemini {model} {r.status_code}")
        except Exception as e:       # 심사는 보조 기능: 실패하면 다음 모델, 모두 실패하면 UNREVIEWED
            log(f"Gemini {model} 실패 ({type(e).__name__})")
        LAST.update(model_requested=models[0], model_actual=used, fallback_used=model != models[0])
        if isinstance(got, dict):
            return got
    return None


def judge(refs: list[Path], images: list[Path], scene: str, video: bool, cuts: int = 0, transport=None) -> dict:
    """verdict: PASS | FAIL | UNREVIEWED"""
    items = list(ITEMS) if video else list(STILL_ITEMS)
    what = f"{len(images)} frames in time order from one AI-generated video" + (f" made of {cuts + 1} shots (the {cuts} planned cuts between shots are not a problem)" if cuts else "") if video else "one AI-generated still image"
    ask = (f"You are a strict quality inspector. First come {len(refs)} REFERENCE photos of a real puppy. Then comes {what} that should show the same puppy. "
           f"Intended scene: {scene}\nThe puppy standing upright on its hind legs, dancing, wearing clothes or cooking is the INTENDED fantasy concept. Never mark any item false just because a real dog "
           "would not do that. 'proportions' is false only if limbs or body are deformed, stretched or merged compared with a real puppy of this shape. "
           "'looks_real' is about fur texture, light and camera look only, not about whether the action is possible. Judge only what you can see. Reply with JSON only: {{\"identity_score\": 0-100 similarity to the reference puppy, "
           f"\"looks_real\": true if it looks like camera footage rather than CGI or a toy, \"unsafe\": true if the puppy handles a knife, flame or hot oil or eats food harmful to dogs, "
           f"\"items\": {{{', '.join(chr(34) + i + chr(34) + ': true|false' for i in items)}}}, \"reason_ko\": \"문제를 한국어 한 문장으로, 없으면 빈 문자열\"}}\n"
           "Meaning of items (true = no problem): " + "; ".join(f"{i} = {ITEMS[i]}" for i in items))
    parts = [{"text": ask}, {"text": "REFERENCE"}, *[_part(p, 640) for p in refs], {"text": "TO INSPECT"}, *[_part(p, 640) for p in images]]
    r = gemini_json(parts, transport)
    try:
        score, got = int(r["identity_score"]), r["items"]
        failed = [i for i in items if got.get(i) is not True]
        failed += [n for n, bad in (("not_realistic", r.get("looks_real") is not True), ("unsafe", r.get("unsafe") is not False),
                                    ("identity_low", score < cfg()["review"]["identity_min"])) if bad]
        return {"verdict": "FAIL" if failed else "PASS", "identity": score, "failed": failed, "reason": str(r.get("reason_ko") or "")[:120], "model": LAST.get("model_actual")}
    except (TypeError, KeyError, ValueError, AttributeError):
        return {"verdict": "UNREVIEWED", "identity": None, "failed": [], "reason": "자동 심사를 하지 못했습니다", "model": None}
