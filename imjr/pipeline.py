"""하루 작업의 흐름. 단계마다 상태와 파일을 저장해, 중간에 멈춰도 다음 실행이 그 자리에서 이어 간다."""
from __future__ import annotations
import json
from datetime import date, timedelta
from . import budget, buffer, copywriter, media, music, notify, planner, prompts, providers, refs, review, state as st, tiktok
from .core import Blocked, Deferred, ImjrError, cfg, env, flag, log, now, pet

MAX_ATTEMPTS = 4          # 한 작업을 이어서 시도하는 횟수. 넘으면 FAILED (무한 재시도 금지)
OPEN_DAYS = 3             # 수동 대기 작업을 기다리는 날짜 수


def todays_job(state, today: date) -> dict | None:
    """이어 갈 작업이 있으면 그것, 없으면 오늘 이미 끝난 작업, 둘 다 없으면 None."""
    for j in state.jobs:
        if j["status"] in st.OPEN:
            if date.fromisoformat(j["date"]) < today - timedelta(days=OPEN_DAYS):
                state.update(j, status=st.FAILED, error_message="기한 안에 끝내지 못함", error_code="expired")
            else:
                return j
    done = [j for j in state.jobs if today.isoformat() in (j["date"], j.get("finished_on"))]
    return done[-1] if len(done) >= cfg()["budget"]["videos_per_kst_day"] else None


def create(state, content_type: str | None = None) -> dict:
    t = now()
    job_id = f"{t:%Y%m%d}-{len(state.on_day(t.date().isoformat())) + 1:02d}"
    video, still = providers.video_provider(), providers.keyframe_provider()
    plan = planner.plan(state, t, job_id, content_type)
    # 3장면 이야기는 키프레임을 여러 장 만들 수 있을 때만. ZeroGPU로 키프레임까지 만들면 하루 쿼터가 모자란다
    p = prompts.build(plan, story=video.mode == "auto" and still.name == "cloudflare_klein")
    kind, cost = (budget.GPU, sum(video.cost(s["seconds"])[1] for s in p["shots"])) if video.mode == "auto" else (budget.CREDITS, None)
    return state.add({"id": job_id, "date": t.date().isoformat(), "pet_id": pet()["id"], **plan, "prompt_ko": p["korean_prompt_summary"],
                      "prompt_en": p["positive_prompt"], "negative_prompt": p["negative_prompt"],
                      "shots": [s | {"keyframe_key": None, "source_key": None, "review": None} for s in p["shots"]],
                      "duration": p["duration"], "aspect_ratio": p["aspect_ratio"], "provider": video.name, "keyframe_provider": still.name, "dog_reference_id": p["reference_image"],
                      "source_object_key": None, "final_object_key": None, "source_sha256": None, "source_resolution": None, "final_resolution": None,
                      "estimated_credits": cost and round(cost, 1), "actual_credits": None, "credit_unit": kind, "status": st.PLANNED, "attempts": 0,
                      "checks": {}, "metadata": prompts.metadata(plan, job_id), "issue": None, "error_message": None, "error_code": None})


def write_manifest(job: dict, storage) -> None:
    d = refs.workdir(job["id"])
    texts = {"manifest.json": json.dumps(job, ensure_ascii=False, indent=2), "prompt-ko.txt": job["prompt_ko"], "prompt-en.txt": job["prompt_en"], "negative-prompt.txt": job["negative_prompt"]}
    for name, text in texts.items():
        (d / name).write_text(text + "\n", encoding="utf8", newline="\n")
        storage.put(d / name, f"jobs/{job['id']}/{name}")


def make_keyframes(state, job: dict, storage) -> None:
    """값싼 정지 화면에서 먼저 걸러, 불합격 장면에 영상 쿼터를 쓰지 않는다. 두 번째 장면부터는 첫 장면을 함께 보여 주방과 의상을 맞춘다."""
    photos, p, d = refs.fetch(storage, job["content_type"]), providers.KEYFRAME[job["keyframe_provider"]](), refs.workdir(job["id"])
    if job["attempts"] <= 1:
        write_manifest(job, storage)
    for n, shot in enumerate(job["shots"]):
        if shot["keyframe_key"]:
            continue
        look = photos if n == 0 else [*photos[:2], storage.get(job["shots"][0]["keyframe_key"])]
        best = None
        for i in range(cfg()["keyframe"]["candidates"][p.name]):
            kind, cost = p.cost(look)
            if best and not budget.room(state, kind, cost):
                break
            budget.reserve(state, kind, cost, job["id"], "keyframe")
            img = p.generate(shot["keyframe_prompt"], look, job["seed"] + n * 100 + i, d / f"keyframe_{n}_{i}.png")
            r = review.judge(photos[:2], [img], f"{job['prompt_ko']} / 이 장면: {shot['ko']}", video=False)
            log(f"키프레임 장면 {n + 1}/{len(job['shots'])} 후보 {i + 1}: {r['verdict']} 닮음 {r['identity']} {' '.join(r['failed'])}")
            rank = ({"PASS": 2, "UNREVIEWED": 1, "FAIL": 0}[r["verdict"]], r["identity"] or 0)
            if best is None or rank > best[0]:
                best = (rank, img, r)
            if r["verdict"] != "FAIL":                # 합격했거나 심사할 수 없으면 더 만들지 않는다
                break
        _, img, shot["review"] = best
        shot["keyframe_key"] = storage.put(img, f"jobs/{job['id']}/keyframe_{n + 1}.png")
        if shot["review"]["verdict"] == "FAIL":
            why = shot["review"]["reason"] or ", ".join(shot["review"]["failed"])
            state.update(job, status=st.HOLD, error_code="keyframe_rejected", error_message=f"장면 {n + 1} 키프레임 불합격: {why}", finished_on=now().date().isoformat())
            return
        state.update(job)
    state.update(job, status=st.KEYFRAME)


def make_videos(state, job: dict, storage) -> None:
    p = providers.VIDEO[job["provider"]]()
    if p.mode == "manual":
        if not job["issue"]:
            n = notify.open_issue(f"[생성 필요] {job['id']} {job['metadata']['video_title']}", p.guide(job, where(job["shots"][0]["keyframe_key"])) + "\n\n" + job["prompt_ko"])
            state.update(job, issue=n)
        state.update(job, status=st.WAITING_SOURCE)
        return
    for n, shot in enumerate(job["shots"]):
        key = f"jobs/{job['id']}/source_{n + 1}.mp4"
        if not shot["source_key"] and not storage.exists(key):       # 이미 만든 장면은 다시 만들지 않는다
            kind, cost = p.cost(shot["seconds"])
            budget.reserve(state, kind, cost, job["id"], "video")
            log(f"영상 생성: 장면 {n + 1}/{len(job['shots'])} {p.name}, 예상 {cost:.0f}초")
            out = p.generate(storage.get(shot["keyframe_key"]), shot["prompt_en"], job["negative_prompt"], shot["seconds"], job["seed"] + n, refs.workdir(job["id"]) / f"source_{n + 1}.mp4")
            storage.put(out, key)
            job["actual_credits"] = round((job["actual_credits"] or 0) + cost, 1)
        shot["source_key"] = key
        state.update(job)
    state.update(job, status=st.SOURCE, source_object_key=job["shots"][0]["source_key"])


def collect_manual(state, job: dict, storage) -> None:
    key = f"inbox/{job['id']}/source.mp4"
    if storage.exists(key):
        job["shots"][0]["source_key"] = key
        state.update(job, status=st.SOURCE, source_object_key=key)


def finish(state, job: dict, storage) -> None:
    """후처리 → 수치 검사 → 화면 심사. 하나라도 걸리면 HOLD."""
    d, srcs = refs.workdir(job["id"]), [storage.get(s["source_key"]) for s in job["shots"]]
    infos, digest = [media.check_source(s) for s in srcs], "+".join(media.sha256(s)[:32] for s in srcs)
    if dup := next((j["id"] for j in state.jobs if j["id"] != job["id"] and j.get("source_sha256") == digest), None):
        raise media.BadVideo(f"{dup} 작업과 같은 영상입니다", "duplicate_video")
    con, seconds = prompts.parts(job)["concept"], sum(i["seconds"] for i in infos)
    clip = music.pick(con["mood"], job["seed"])
    out = media.master(srcs, music.write(d / "music.wav", clip, seconds), d / "master.mp4")
    motion = [media.motion_check(s) for s in srcs]                  # 장면마다 검사한다 (계획된 장면 전환은 문제가 아니다)
    problems = sorted({x for m in motion for x in m["problems"]})
    stills = media.stills(d / "master.mp4", cfg()["review"]["frames"], d / "stills")
    r = review.judge(refs.fetch(storage, job["content_type"])[:2], stills, job["prompt_ko"], video=True, cuts=len(srcs) - 1)
    job["checks"] |= {"motion": motion, "video": r}
    key = storage.put(d / "master.mp4", f"final/{job['id']}/master.mp4")
    if r["verdict"] == "PASS":
        job["metadata"] = copywriter.write(job, stills[::2], [j["metadata"]["video_title"] for j in state.recent(now(), 60) if j["id"] != job["id"]])
    ok = r["verdict"] == "PASS" and not problems
    why = None if ok else "; ".join(x for x in (", ".join(problems), r["reason"] or ", ".join(r["failed"])) if x)
    state.update(job, status=st.READY if ok else st.HOLD, final_object_key=key, source_sha256=digest, duration=round(seconds, 1), music=clip,
                 source_resolution=f"{infos[0]['width']}x{infos[0]['height']}@{infos[0]['fps']:g}", final_resolution=f"{out['width']}x{out['height']}@{out['fps']:g}",
                 error_message=why, error_code=None if ok else "quality_hold", finished_on=now().date().isoformat())
    log(f"검수: {job['status']} 닮음 {r['identity']} {why or ''}")


def where(key: str) -> str:
    """저장소가 공개라 알림에는 계정 이름이 든 주소 대신 비공개 저장소 안의 위치만 적는다."""
    return f"비공개 저장소의 `{key}`"


def message(job: dict) -> tuple[str, str]:
    good, auto = job["status"] in (st.READY, st.SENT), job["status"] == st.SENT and job.get("delivery") == "buffer"
    head = "자동 게시 예약" if auto else "게시 준비" if good else "검수 보류"
    lines = [job["prompt_ko"], ""]
    if not good:
        lines += [f"**보류 이유:** {job['error_message']}", "", "직접 보고 괜찮으면 게시해도 됩니다. 버리려면 이슈를 '계획 없음'으로 닫아 주세요.", ""]
    if job["final_object_key"]:
        lines += [f"**영상:** {where(job['final_object_key'])}", ""]
    if auto:
        lines += [f"**{job['post_at'] or '지금 바로'}** 틱톡에 전체 공개로 올라갑니다. 하실 일은 없습니다.", "올리고 싶지 않으면 그 전에 Buffer 앱의 예약 목록에서 지워 주세요.", "",
                  "```text", prompts.caption(job["metadata"]), "```"]
    elif job["final_object_key"]:
        if job.get("error_code") and good:
            lines += [f"**자동 게시 안 됨:** {job['error_message']}", ""]
        lines += ["1. 틱톡 앱 알림함에서 초안을 엽니다." if job["status"] == st.SENT else f"1. 휴대폰에 즐겨찾기해 둔 조랭이 영상 폴더에서 **{job['id']}** 을 열어 영상을 내려받고 틱톡에 올립니다.",
                  "2. 아래 문구를 붙여 넣습니다.", "3. 게시 화면의 더 보기에서 **AI 생성 콘텐츠** 표시를 켭니다.", f"4. 추천 게시 시각은 **{cfg()['delivery']['post_time']}** 입니다 (다른 채널과 겹치지 않는 시간).", "5. 게시한 뒤 이 이슈를 닫으면 '게시함'으로 기록됩니다.", "",
                  "```text", prompts.caption(job["metadata"]), "```"]
    ident = (job["checks"].get("video") or job["shots"][0]["review"] or {}).get("identity")
    lines += ["", f"작업 {job['id']} · 원본 {job['source_resolution'] or '-'} → 최종 {job['final_resolution'] or '-'} · 닮음 {ident if ident is not None else '심사 못 함'}"]
    return f"[{head}] {job['id']} {job['metadata']['video_title']}", "\n".join(lines)


def deliver(state, job: dict, storage) -> None:
    """합격한 영상을 설정한 방식(buffer: 자동 공개 게시, inbox: 틱톡 초안)으로 보내고 알린다. 보류 영상은 보내지 않는다."""
    if job["status"] == st.READY and env("TIKTOK_DELIVERY", "manual") == "buffer" and not flag("DRY_RUN", False) and not job.get("tiktok_sent"):
        state.update(job, tiktok_sent="SENDING")            # 보내는 중에 끊겨도 두 번 올리지 않는다
        try:
            taken = {j["post_at"] for j in state.jobs if j.get("post_at")}      # 하루에 하나씩만 올린다
            pid, at = buffer.schedule(storage.get(job["final_object_key"]), prompts.caption(job["metadata"]), taken)
            state.update(job, status=st.SENT, delivery="buffer", tiktok_sent=pid, post_at=at, error_message=None, error_code=None)
            state.record(job, "SCHEDULED")
            log(f"틱톡 자동 게시 예약: {at or '바로 게시'}")
        except ImjrError as e:                              # 예약하지 못하면 직접 올릴 수 있게 안내한다
            state.update(job, tiktok_sent="UNCERTAIN" if isinstance(e, buffer.Uncertain) else "FAILED", error_message=str(e), error_code=e.code)
            log(f"틱톡 자동 게시 예약 실패: {e}")
    if job["status"] == st.READY and env("TIKTOK_DELIVERY", "manual") == "inbox" and not flag("DRY_RUN", False) and not job.get("tiktok_sent"):
        state.update(job, tiktok_sent="SENDING")            # 보내는 중에 끊겨도 두 번 보내지 않는다
        try:
            pid = tiktok.send_draft(storage.get(job["final_object_key"]), storage)
            state.update(job, status=st.SENT, tiktok_sent=pid, uploaded_at=now().isoformat(timespec="seconds"))
            state.record(job, "DRAFT_SENT")
        except tiktok.Uncertain as e:
            state.update(job, tiktok_sent="UNCERTAIN", error_message=str(e), error_code=e.code)
        except ImjrError as e:                              # 못 보내도 영상은 남는다. 직접 게시로 안내한다
            state.update(job, tiktok_sent=None if isinstance(e, Deferred) else "FAILED", error_message=str(e), error_code=e.code)
            log(f"틱톡 초안 전송 실패: {e}")
    if not job.get("notified"):
        title, body = message(job)
        if n := notify.open_issue(title, body):
            state.update(job, issue=n, notified=True)
            if job.get("delivery") != "buffer":
                state.record(job, "WAITING_USER" if job["status"] != st.SENT else "DRAFT_SENT")
        else:
            log("알림을 보내지 못했습니다. 다음 실행에서 다시 알립니다.")


def sync_posts(state) -> None:
    """예약한 게시물이 실제로 올라갔는지 Buffer에서 확인한다. 실패했으면 직접 올릴 수 있게 다시 알린다."""
    for j in state.jobs:
        if j["status"] == st.SENT and j.get("delivery") == "buffer":
            try:
                s, note = buffer.status(j["tiktok_sent"])
            except ImjrError as e:                          # 확인만 못 한 것이다. 이미 올라갔을 수 있으니 다시 올리라고 하지 않는다
                log(f"게시 상태 확인 실패: {e}")
                continue
            if s == "sent":
                state.update(j, status=st.POSTED, post_url=note)
                state.record(j, st.POSTED)
            elif s == "gone":                               # 사용자가 Buffer에서 예약을 지웠다
                state.update(j, status=st.REJECTED)
                state.record(j, st.REJECTED)
            elif s == "error":
                state.update(j, status=st.READY, delivery=None, tiktok_sent="FAILED", error_message=note or "게시 실패", error_code="post_failed", notified=False)
                state.record(j, "FAILED")
                deliver(state, j, None)


def sync_issues(state) -> None:
    """사용자가 닫은 이슈를 게시 이력에 반영한다."""
    for j in state.jobs:
        if j["status"] in st.WAITING_USER and j.get("delivery") != "buffer" and j.get("notified") and (why := notify.closed_as(j["issue"])):
            posted = why == "completed" and j["final_object_key"]
            state.update(j, status=st.POSTED if posted else st.REJECTED)
            state.record(j, st.POSTED if posted else st.REJECTED)


def advance(state, job: dict, storage) -> dict:
    if job["attempts"] >= MAX_ATTEMPTS and job["status"] != st.WAITING_SOURCE:
        return state.update(job, status=st.FAILED, error_message=f"{MAX_ATTEMPTS}번 시도했지만 끝내지 못함: {job['error_message']}", finished_on=now().date().isoformat())
    if job["status"] in st.OPEN and job["status"] != st.WAITING_SOURCE:
        state.update(job, attempts=job["attempts"] + 1)
    try:
        if job["status"] == st.PLANNED:
            make_keyframes(state, job, storage)
        if job["status"] == st.KEYFRAME:
            make_videos(state, job, storage)
        if job["status"] == st.WAITING_SOURCE:
            collect_manual(state, job, storage)
        if job["status"] == st.SOURCE:
            finish(state, job, storage)
    except media.BadVideo as e:
        state.update(job, status=st.HOLD, error_message=str(e), error_code=e.code, finished_on=now().date().isoformat())
    except ImjrError as e:
        state.update(job, error_message=str(e), error_code=e.code)
        raise
    if job["status"] in st.WAITING_USER:
        deliver(state, job, storage)
    return job


def daily(state, storage, content_type: str | None = None, extra: bool = False) -> dict | None:
    """extra=True는 사용자가 직접 요청한 추가 제작. 하루 개수 제한만 풀고 무료 한도 검사는 그대로 한다."""
    sync_posts(state)
    sync_issues(state)
    job = None if extra else todays_job(state, now().date())
    if job is None:
        job = create(state, content_type)
        log(f"새 작업 {job['id']}: {job['prompt_ko']}")
    elif job["status"] == st.READY and env("TIKTOK_DELIVERY") == "buffer" and not job.get("tiktok_sent"):
        deliver(state, job, storage)            # 자동 게시를 켜기 전에 만든 오늘 영상도 예약한다
        return job
    elif job["status"] not in st.OPEN and (job["status"] not in st.WAITING_USER or job.get("notified")):
        log(f"오늘 작업은 이미 끝났습니다: {job['id']} {job['status']}")
        return job
    return advance(state, job, storage)
