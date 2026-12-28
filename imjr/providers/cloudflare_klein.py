from __future__ import annotations
import base64, io
from pathlib import Path
import httpx
from PIL import Image
from .. import budget
from ..core import Blocked, Deferred, cfg, env


class CloudflareKlein:
    """같은 FLUX.2 klein 4B를 Cloudflare Workers AI 무료 한도로 부른다. Free 플랜은 한도를 넘으면 과금이 아니라 오류가 난다."""
    name = "cloudflare_klein"

    def __init__(self, transport=None):
        self.transport = transport

    def available(self) -> bool:
        return bool(env("CLOUDFLARE_ACCOUNT_ID") and env("CLOUDFLARE_API_TOKEN"))

    @staticmethod
    def _shrink(path: Path) -> tuple[bytes, tuple[int, int]]:
        side = cfg()["keyframe"]["cloudflare"]["input_max_px"]      # 입력 이미지는 512x512보다 작아야 한다
        im = Image.open(path).convert("RGB")
        im.thumbnail((side, side), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=95)
        return buf.getvalue(), im.size

    def cost(self, refs: list[Path]) -> tuple[str, float]:
        return budget.NEURONS, budget.keyframe_neurons([self._shrink(p)[1] for p in refs])

    def generate(self, prompt: str, refs: list[Path], seed: int, out: Path) -> Path:
        k = cfg()["keyframe"]
        files = {a: (None, str(b)) for a, b in (("prompt", prompt), ("width", k["width"]), ("height", k["height"]), ("seed", seed))}
        files |= {f"input_image_{i}": (f"ref{i}.jpg", self._shrink(p)[0], "image/jpeg") for i, p in enumerate(refs[:4])}
        url = f"https://api.cloudflare.com/client/v4/accounts/{env('CLOUDFLARE_ACCOUNT_ID')}/ai/run/{k['cloudflare']['model']}"
        try:
            with httpx.Client(timeout=120, transport=self.transport) as c:
                r = c.post(url, headers={"Authorization": f"Bearer {env('CLOUDFLARE_API_TOKEN')}"}, files=files)
        except httpx.HTTPError as e:
            raise Deferred(f"Cloudflare 연결 실패 ({type(e).__name__})", "cloudflare_unavailable") from e
        if r.status_code in (401, 403):
            raise Blocked(f"Cloudflare 권한 없음 ({r.status_code})", "cloudflare_no_access")
        if r.status_code == 429:
            raise Deferred("Cloudflare 무료 한도 소진", "cloudflare_quota")
        if r.status_code == 400:
            raise Blocked(f"Cloudflare 요청 거부: {r.text[:200]}", "cloudflare_bad_request")
        if r.status_code != 200:
            raise Deferred(f"Cloudflare 오류 ({r.status_code})", "cloudflare_unavailable")
        try:
            image = r.json()["result"]["image"]
            Image.open(io.BytesIO(base64.b64decode(image))).convert("RGB").save(out)
        except (KeyError, TypeError, ValueError, OSError) as e:
            raise Deferred("Cloudflare 응답에 이미지가 없습니다", "download_failed") from e
        return out
