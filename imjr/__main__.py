from __future__ import annotations
import argparse, json, shutil, sys
from pathlib import Path
from . import budget, buffer, keys, notify, pipeline, planner, prompts, providers, refs, review, run_summary, state as st, tiktok
from .core import WORK, Blocked, Deferred, ImjrError, cfg, concepts, env, flag, guard_free, load_env, log, mask, now
from .storage import HFStorage

SUMMARY = {st.HOLD: "BLOCKED", st.FAILED: "FAIL"}


def doctor() -> int:
    """비밀 값의 유무와 연결만 확인한다. 값은 출력하지 않고, 생성 쿼터도 쓰지 않는다."""
    rows = [("무료 원칙 설정", True, "유료 API와 웹 자동 조작 꺼짐"), ("콘셉트", all(len(concepts()[t]) >= 10 for t in planner.TYPES), "댄스 10개, 요리 10개"),
            ("ffmpeg", bool(shutil.which("ffmpeg") and shutil.which("ffprobe")), "후처리"), ("HF_TOKEN", bool(env("HF_TOKEN")), "필수: 저장과 영상 생성"),
            ("GEMINI_API_KEY", bool(env("GEMINI_API_KEY")), "권장: 없으면 모든 영상이 검수 보류"),
            ("Cloudflare", bool(env("CLOUDFLARE_ACCOUNT_ID") and env("CLOUDFLARE_API_TOKEN")), "선택: 키프레임 후보 3장"), ("GITHUB_TOKEN", bool(env("GITHUB_TOKEN")), "알림 (Actions에서는 자동)")]
    try:
        s = HFStorage()
        rows += [("비공개 저장소", True, s.repo), ("조랭이 기준 사진", all(s.exists(refs.key(r)) for r in ("face", "sit", "front", "lie")), "refs/jorangi/")]
        if env("TIKTOK_DELIVERY") == "inbox":
            rows.append(("틱톡 연결", s.exists(tiktok.TOKEN_KEY), "초안 전송"))
        if env("BUFFER_API_KEY"):
            try:
                rows.append(("틱톡 자동 게시", bool(buffer.ready()), "Buffer 채널 연결됨" + ("" if env("TIKTOK_DELIVERY") == "buffer" else " (TIKTOK_DELIVERY=buffer 로 켜야 게시)")))
            except ImjrError as e:
                rows.append(("틱톡 자동 게시", False, str(e)))
    except ImjrError as e:
        rows.append(("비공개 저장소", False, str(e)))
    for name, ok, note in rows:
        print(f"{'OK  ' if ok else '없음'} {name}: {mask(note)}")
    return 0 if all(ok for n, ok, _ in rows if n in ("ffmpeg", "HF_TOKEN", "비공개 저장소", "조랭이 기준 사진")) else 1


def run_daily(a) -> int:
    with run_summary.recording(WORK / "run-summary.json", "ImJR", "daily") as facts:
        try:
            guard_free()
            state = st.State()
            job = pipeline.daily(state, HFStorage(), a.type, extra=a.extra)
            facts.update(status=SUMMARY.get(job["status"], "PASS"), error_code=job.get("error_code"), model=review.LAST)
            log(f"결과: {job['id']} {job['status']}")
            return 1 if job["status"] == st.FAILED else 0
        except Deferred as e:                 # 무료 한도·일시 장애: 백업 시간의 실행이 이어 간다
            print(f"::warning::{mask(str(e))}")
            facts.update(status="PARTIAL", error_code=e.code, model=review.LAST)
            return 0
        except Blocked as e:
            print(f"::error::{mask(str(e))}")
            facts.update(status="BLOCKED", error_code=e.code, model=review.LAST)
            return 1


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    load_env()
    ap = argparse.ArgumentParser(prog="imjr", description="조랭이 AI 숏폼 자동화 (무료 한도 전용)")
    sp = ap.add_subparsers(dest="cmd", required=True)
    x = sp.add_parser("daily", help="오늘 영상 만들기 (이미 끝났으면 건너뜀)"); x.add_argument("--type", choices=planner.TYPES); x.add_argument("--extra", action="store_true", help="오늘 하나 더 만들기")
    x = sp.add_parser("plan", help="기획과 프롬프트만 출력 (외부 요청 없음)"); x.add_argument("--type", choices=planner.TYPES); x.add_argument("--json", action="store_true")
    x = sp.add_parser("ref-add", help="사진에서 기준 사본 만들기 (원본은 그대로)"); x.add_argument("id"); x.add_argument("file", type=Path); x.add_argument("--crop", help="왼쪽,위,오른쪽,아래 픽셀")
    sp.add_parser("refs-upload", help="기준 사진을 비공개 저장소에 등록")
    x = sp.add_parser("ingest", help="직접 만든 MP4 등록 (PixVerse 수동 모드)"); x.add_argument("job"); x.add_argument("file", type=Path); x.add_argument("--credits", type=float, default=0)
    x = sp.add_parser("approve", help="보류된 영상을 합격 처리하고 전달"); x.add_argument("job")
    sp.add_parser("status", help="최근 작업과 무료 한도 사용량"); sp.add_parser("doctor", help="연결 점검"); sp.add_parser("keys", help="키를 한 번에 등록 (직접 입력)"); sp.add_parser("tiktok-auth", help="틱톡 초안 전송 연결 (직접 로그인)")
    a = ap.parse_args()
    if a.cmd == "daily":
        return run_daily(a)
    try:
        guard_free()
        if a.cmd == "doctor":
            return doctor()
        if a.cmd == "keys":
            return keys.run()
        state = st.State()
        if a.cmd == "plan":
            t = now(); p = planner.plan(state, t, f"{t:%Y%m%d}-01", a.type); b = prompts.build(p)
            print(json.dumps(p | b, ensure_ascii=False, indent=2) if a.json else
                  f"{b['korean_prompt_summary']}\n\n" + "".join(f"[장면 {i} {s['ko']} {s['seconds']}초]\n키프레임: {s['keyframe_prompt']}\n영상: {s['prompt_en']}\n\n" for i, s in enumerate(b["shots"], 1)) + f"[네거티브]\n{b['negative_prompt']}\n\n[게시 문구]\n{prompts.caption(prompts.metadata(p, 'preview'))}")
        elif a.cmd == "status":
            for j in state.jobs[-10:]:
                print(j["id"], j["status"], j["prompt_ko"][:60], j.get("error_message") or "")
            for k in (budget.GPU, budget.NEURONS, budget.CREDITS):
                print(f"{k}: {budget.used(state, k):.0f}/{budget.limit(k):.0f}")
        elif a.cmd == "ref-add":
            print("사본:", refs.prepare(a.file, a.id, tuple(int(v) for v in a.crop.split(",")) if a.crop else None))
        elif a.cmd == "refs-upload":
            refs.upload(HFStorage())
        elif a.cmd == "tiktok-auth":
            tiktok.setup(HFStorage())
        else:
            job = state.job(a.job)
            if not job:
                raise Blocked(f"작업이 없습니다: {a.job}", "job_missing")
            s = HFStorage()
            if a.cmd == "ingest":
                if job["status"] != st.WAITING_SOURCE:
                    raise Blocked(f"영상을 기다리는 작업이 아닙니다: {job['status']}", "bad_status")
                from .media import check_source
                check_source(a.file)
                if a.credits:
                    budget.reserve(state, budget.CREDITS, a.credits, job["id"], "pixverse")
                s.put(a.file, f"inbox/{job['id']}/source.mp4")
                state.update(job, actual_credits=a.credits or None)
                pipeline.advance(state, job, s)
            elif a.cmd == "approve":
                if job["status"] != st.HOLD or not job["final_object_key"]:
                    raise Blocked("승인할 수 있는 보류 영상이 아닙니다", "bad_status")
                state.update(job, status=st.READY, error_message=None, error_code=None, approved_by_user=True, notified=False)
                pipeline.deliver(state, job, s)
            print(job["id"], job["status"])
        return 0
    except ImjrError as e:
        print(f"중단: {mask(str(e))}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
