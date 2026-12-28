"""작업 기록. state 브랜치(.state 폴더)에 JSON으로 저장한다. 저장소가 공개라서 사진·영상·비밀 값은 넣지 않는다."""
from __future__ import annotations
import json, os
from datetime import datetime, timedelta
from pathlib import Path
from .core import ROOT, mask, now

# 진행 순서. HOLD/FAILED/REJECTED는 여기서 멈춘 상태
PLANNED, KEYFRAME, WAITING_SOURCE, SOURCE, READY, SENT, POSTED = (
    "PLANNED", "KEYFRAME_READY", "WAITING_SOURCE", "SOURCE_READY", "READY", "SENT_TO_TIKTOK", "POSTED")
HOLD, FAILED, REJECTED = "HOLD", "FAILED", "REJECTED"
OPEN = (PLANNED, KEYFRAME, WAITING_SOURCE, SOURCE)      # 다음 실행에서 이어 갈 상태
WAITING_USER = (READY, SENT, HOLD)                       # 휴대폰에서 확인을 기다리는 상태
KEEP_DAYS = 400


class State:
    def __init__(self, folder: Path | str | None = None):
        self.dir = Path(folder or os.environ.get("IMJR_STATE_DIR") or ROOT / ".state")
        self.jobs: list[dict] = self._load("animal_video_jobs.json")
        self.history: list[dict] = self._load("animal_video_history.json")
        self.ledger: list[dict] = self._load("usage_ledger.json")

    def _load(self, name: str) -> list[dict]:
        p = self.dir / name
        return json.loads(p.read_text(encoding="utf8")) if p.exists() else []

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        cut = (now() - timedelta(days=KEEP_DAYS)).isoformat()
        for name, rows, key in (("animal_video_jobs.json", self.jobs, "created_at"), ("animal_video_history.json", self.history, "created_at"),
                                ("usage_ledger.json", self.ledger, "at")):
            tmp = self.dir / (name + ".tmp")
            tmp.write_text(json.dumps([r for r in rows if r[key] >= cut], ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")
            tmp.replace(self.dir / name)

    def job(self, job_id: str) -> dict | None:
        return next((j for j in self.jobs if j["id"] == job_id), None)

    def on_day(self, day: str) -> list[dict]:
        return [j for j in self.jobs if j["date"] == day]

    def add(self, job: dict) -> dict:
        if self.job(job["id"]):
            raise ValueError("작업 ID 중복: " + job["id"])
        job["created_at"] = job["updated_at"] = now().isoformat(timespec="seconds")
        self.jobs.append(job)
        self.save()
        return job

    def update(self, job: dict, **fields) -> dict:
        if fields.get("error_message"):
            fields["error_message"] = mask(str(fields["error_message"]))[:300]
        job.update(fields, updated_at=now().isoformat(timespec="seconds"))
        self.save()
        return job

    def record(self, job: dict, status: str, platform: str = "tiktok") -> None:
        """게시 이력. 같은 작업·플랫폼은 한 줄만 둔다 (중복 게시 방지 기준)."""
        t = now().isoformat(timespec="seconds")
        row = next((h for h in self.history if h["job_id"] == job["id"] and h["platform"] == platform), None)
        if not row:
            row = {"id": f"{job['id']}-{platform}", "job_id": job["id"], "content_id": None, "platform": platform, "published_at": None, "created_at": t}
            self.history.append(row)
        row["publish_status"] = status
        if status == POSTED:
            row["published_at"] = t
        self.save()

    def recent(self, today: datetime, days: int) -> list[dict]:
        """최근 days일 안에 쓴 작업. 실패·거절된 것은 영상이 나가지 않았으므로 뺀다."""
        cut = (today - timedelta(days=days)).date().isoformat()
        return [j for j in self.jobs if j["date"] > cut and j["status"] not in (FAILED, REJECTED)]
