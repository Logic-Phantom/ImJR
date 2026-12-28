"""조랭이 사진과 영상을 두는 곳. Hugging Face 비공개 데이터셋(무료 100GB)을 쓰고, 테스트에서는 폴더를 쓴다."""
from __future__ import annotations
import os, shutil, threading
from pathlib import Path
from .core import WORK, Blocked, Deferred, cfg, env, hide


LIMIT = 90           # 저장소 요청 하나의 제한 시간(초)


class LocalStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def exists(self, key: str) -> bool:
        return (self.root / key).exists()

    def put(self, src: Path, key: str) -> str:
        (self.root / key).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, self.root / key)
        return key

    def get(self, key: str) -> Path:
        if not self.exists(key):
            raise Blocked(f"저장소에 파일이 없습니다: {key}", "storage_missing")
        return self.root / key

    def link(self, key: str) -> str:
        return str(self.root / key)


class HFStorage:
    def __init__(self, repo_id: str | None = None, api=None):
        self.repo = repo_id or cfg()["storage"]["repo_id"]
        if api is None:
            os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")      # 로그가 진행 막대로 덮이지 않게
            os.environ.setdefault("HF_HUB_DISABLE_XET", "1")                # 2026-12-28 xet 업로드가 응답 없이 멈춤 → 일반 업로드를 쓴다
            from huggingface_hub import HfApi
            if not env("HF_TOKEN"):
                raise Blocked("HF_TOKEN이 없습니다", "no_hf_token")
            api = HfApi(token=env("HF_TOKEN"))
        self.api = api
        if "/" not in self.repo:                       # 계정 이름은 공개 저장소에 적지 않고 토큰에서 알아낸다
            self.repo = f"{self._call(self.api.whoami)['name']}/{self.repo}"
        hide(self.repo.split("/")[0])
        info = self._call(lambda: self.api.repo_info(self.repo, repo_type="dataset"))
        if not info.private:
            raise Blocked(f"{self.repo} 데이터셋이 공개 상태입니다. 비공개로 바꾸기 전에는 사진을 올리지 않습니다.", "storage_public")

    @staticmethod
    def _limited(fn, seconds: float):
        """정한 시간 안에 끝나지 않으면 포기한다. 멈춘 요청 하나가 작업 전체를 묶지 않게 한다."""
        box = {}
        def work():
            try:
                box["value"] = fn()
            except BaseException as e:      # 원래 스레드에서 다시 던진다
                box["error"] = e
        t = threading.Thread(target=work, daemon=True)
        t.start(); t.join(seconds)
        if t.is_alive():
            raise TimeoutError
        if "error" in box:
            raise box["error"]
        return box["value"]

    def _call(self, fn):
        from huggingface_hub.errors import HfHubHTTPError, RepositoryNotFoundError
        try:
            return self._limited(fn, LIMIT)
        except RepositoryNotFoundError as e:
            raise Blocked(f"{self.repo} 데이터셋이 없거나 권한이 없습니다", "storage_no_access") from e
        except HfHubHTTPError as e:
            code = getattr(e.response, "status_code", 0)
            if code in (401, 403):
                raise Blocked(f"저장소 권한 없음 ({code})", "storage_no_access") from e
            raise Deferred(f"저장소 일시 오류 ({code})", "storage_unavailable") from e
        except (OSError, TimeoutError) as e:
            raise Deferred(f"저장소 연결 실패 ({type(e).__name__})", "storage_unavailable") from e

    def exists(self, key: str) -> bool:
        return self._call(lambda: self.api.file_exists(self.repo, key, repo_type="dataset"))

    def put(self, src: Path, key: str) -> str:
        send = lambda: self._call(lambda: self.api.upload_file(path_or_fileobj=str(src), path_in_repo=key, repo_id=self.repo, repo_type="dataset", commit_message=f"add {key}"))
        try:
            send()
        except Deferred:                    # 같은 파일을 같은 이름으로 올리므로 한 번 더 해도 안전하다
            send()
        return key

    def get(self, key: str) -> Path:
        if not self.exists(key):
            raise Blocked(f"저장소에 파일이 없습니다: {key}", "storage_missing")
        return Path(self._call(lambda: self.api.hf_hub_download(self.repo, key, repo_type="dataset", local_dir=WORK / "hf")))

    def link(self, key: str) -> str:
        """로그인한 본인만 열리는 주소. 계정 이름이 들어 있어 공개 이슈에는 적지 않는다."""
        return f"https://huggingface.co/datasets/{self.repo}/blob/main/{key}"
