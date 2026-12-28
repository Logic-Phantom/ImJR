"""프롬프트 엔진. 키프레임(정지 화면)용과 영상(움직임)용을 나눠 쓴다.

이미지→영상 모델은 입력 사진을 첫 화면으로 그대로 쓴다. 그래서 장면·의상은 키프레임 프롬프트가, 움직임은 영상 프롬프트가 맡는다.
무료로 쓰는 4스텝 증류 모델은 guidance=1이라 네거티브 프롬프트가 거의 듣지 않는다. 꼭 지켜야 할 조건은 긍정문에도 적는다.
"""
from __future__ import annotations
import random
from .core import cfg, concepts, pet
from .planner import LABEL

REALISM = ("Photorealistic live-action footage, natural animal fur detail, realistic individual hair strands, physically plausible animal movement, "
           "natural weight and body balance, real-world lighting and shadows, natural lens characteristics, realistic depth of field, "
           "natural eye reflections, subtle organic micro movements, real camera recording")
NEGATIVE = ("cartoon, anime, 3D animation, CGI character, plastic-looking fur, toy-like dog, plush toy, excessive smoothing, unrealistic facial expression, "
            "deformed paws, human hands, human fingers, extra limbs, extra legs, changing coat pattern, changing dog breed, face morphing, flickering fur, "
            "unstable body proportions, unnatural camera movement, abrupt scene transition, people, text, subtitles, logo, watermark, knife, open flame, hot oil, bare skin, exposed private parts, yellow fur, beige ears")
AI_NOTE = "AI로 만든 영상이에요 (실제 강아지 사진을 바탕으로 제작)"


def parts(plan: dict) -> dict:
    c = concepts()
    return {"concept": next(x for x in c[plan["content_type"]] if x["id"] == plan["concept"]), "env": c["envs"][plan["env"]],
            "outfit": c["outfits"][plan["content_type"]][plan["outfit"]], "camera": c["cameras"][plan["camera"]],
            "light": c["lights"][plan["light"]], "ending": c["endings"][plan["ending"]]}


def _keyframe(p: dict, pose: str, follow: bool) -> str:
    wear = f"It wears {p['outfit']['en']}."
    same = ("The last reference image is the previous shot of the same video: keep exactly the same kitchen, counter, lighting, camera angle, apron and hat as in it, "
            "and change only the food and the paws. ") if follow else ""
    return (f"Photo of the exact same puppy as in the reference photos. Keep its identity unchanged: {pet()['identity_en']}. {wear} {pose} {same}"
            f"Setting: {p['env']['en']}, {p['light']['en']}, {p['camera']['en']}. Vertical 9:16 photo, bright, clean and softly lit, photorealistic, sharp real fur texture with "
            "individual strands, natural dog anatomy with two front paws and two hind legs, soft shallow depth of field, no people, no text.")


def _motion(p: dict, action: str, manner: str) -> str:
    return (f"The small fluffy white puppy {action}. {manner} Its face, fur colour, dark muzzle, ears, clothes and paws stay exactly the same from start to finish. The outfit stays on and keeps covering its belly and hips. "
            f"Natural dog paws, not hands. {p['camera']['move']} One single continuous shot, the background does not change. {REALISM}.")


def shots(plan: dict, story: bool) -> list[dict]:
    """장면 목록. 춤은 한 장면, 요리는 story일 때 준비 → 만들기 → 완성."""
    p, v = parts(plan), cfg()["video"]
    con, end = p["concept"], p["ending"]["en"]
    if plan["content_type"] == "dance":
        pose = ("The puppy stands upright on its hind legs like a little dancer, facing the camera, front paws lifted in front of its chest, head slightly tilted, "
                "big happy open-mouth smile with a pink tongue. Its whole body from ears to hind paws is visible, centred, filling about two thirds of the frame height, "
                "with space above the head and the floor visible below the feet. The outfit is closed in front and between the hind legs, "
                "only the fluffy head, front paws, lower hind legs and tail stick out.")
        action = f"dances on its hind legs: it {', '.join(con['moves'])}, its fluffy tail wagging, {end}"
        return [{"ko": con["moves_ko"], "seconds": v["seconds"], "keyframe_prompt": _keyframe(p, pose, False),
                 "prompt_en": _motion(p, action, "The dance is cheerful, bouncy and rhythmic, with believable balance and both hind feet staying near the floor.")}]
    steps = con["steps"][:v["story_shots"]] if story else con["steps"][:1]
    out = []
    for i, s in enumerate(steps):
        last = i == len(steps) - 1
        face = "a big happy open-mouth smile" if last or i else "a focused, curious look"
        pose = (f"The puppy stands upright behind the counter like a little chef, visible from the waist up, centred, with {face}. On the counter in front of it: {s['scene']}. "
                "Only safe pre-cut ingredients, no knife and no flame.")
        action = f"{s['move']}, {end if last else 'looking down at the food and then up at the camera'}"
        out.append({"ko": s["ko"], "seconds": v["story_seconds"] if story else v["seconds"], "keyframe_prompt": _keyframe(p, pose, i > 0),
                    "prompt_en": _motion(p, action, "The movement is slow, gentle and physically believable. It never eats or licks the food, and the food keeps its shape.")})
    return out


def build(plan: dict, story: bool = True) -> dict:
    p, scenes = parts(plan), shots(plan, story)
    con, dance = p["concept"], plan["content_type"] == "dance"
    moves = con["moves"] if dance else [s["move"] for s in con["steps"][:len(scenes)]]
    ko = (f"[{LABEL[plan['content_type']]}] {con['ko']} · {p['env']['ko']} · {p['outfit']['ko']} · {p['camera']['ko']} · {p['light']['ko']}. "
          f"{'동작' if dance else '장면'}: {' → '.join(s['ko'] for s in scenes)}, {p['ending']['ko']}. 조랭이의 얼굴·털·귀·체형은 기준 사진 그대로 유지합니다.")
    return {"content_type": LABEL[plan["content_type"]], "scene_concept": con["en"], "reference_image": pet()["use"][plan["content_type"]],
            "main_action": moves[0], "secondary_action": moves[1] if len(moves) > 1 else "wags its fluffy tail", "environment": p["env"]["en"],
            "camera_direction": f"{p['camera']['en']}. {p['camera']['move']}", "lighting": p["light"]["en"], "motion_description": "; ".join([*moves, p["ending"]["en"]]),
            "duration": sum(s["seconds"] for s in scenes), "aspect_ratio": "9:16", "shots": scenes, "positive_prompt": "\n\n".join(s["prompt_en"] for s in scenes),
            "negative_prompt": NEGATIVE, "korean_prompt_summary": ko}


def metadata(plan: dict, job_id: str) -> dict:
    """게시 문구. 콘셉트마다 문구와 태그가 다르다. 태그는 5개."""
    p, rng = parts(plan), random.Random("caption" + job_id)
    con = p["concept"]
    title = rng.choice(con["captions"])
    en = f"Jorangi's {con['en']}" if plan["content_type"] == "dance" else f"Jorangi {con['en']}"
    tags = ["#조랭이", *con["tags"], rng.choice(["#강아지", "#puppy", "#강아지일상"]), "#AI영상"]
    return {"video_title": title, "video_description": f"{title}\n조랭이의 {con['ko']} · {en}\n{AI_NOTE}", "hashtags": tags,
            "category": "Pets & Animals", "content_type": plan["content_type"], "is_ai_generated": True, "requires_ai_disclosure": True}


def caption(meta: dict) -> str:
    text = f"{meta['video_description']}\n\n{' '.join(meta['hashtags'])}"
    if AI_NOTE not in text:
        raise ValueError("AI 제작 고지가 문구에 없습니다")
    return text
