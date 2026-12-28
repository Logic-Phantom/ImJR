from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageOps
from .. import budget
from ..core import cfg, env
from . import hf_space


class HFWan22:
    """Wan 2.2 I2V A14B (Apache-2.0)를 ZeroGPU 무료 쿼터로 부른다. 480x832, 최대 5초, 무음."""
    name, mode = "hf_wan22", "auto"

    def available(self) -> bool:
        return bool(env("HF_TOKEN"))

    def cost(self, seconds: float) -> tuple[str, float]:
        return budget.GPU, budget.video_gpu_seconds(seconds)

    def generate(self, keyframe: Path, prompt: str, negative: str, seconds: float, seed: int, out: Path) -> Path:
        from gradio_client import handle_file
        v = cfg()["video"]
        small = out.with_name("wan_input.png")
        small.parent.mkdir(parents=True, exist_ok=True)
        # 크기를 여기서 맞춰 보내야 예약 시간이 예산 계산과 같아진다
        ImageOps.fit(Image.open(keyframe).convert("RGB"), (v["width"], v["height"]), Image.LANCZOS).save(small)
        r = hf_space.call(v["space"], v["api_name"], v["timeout_seconds"], input_image=handle_file(str(small)), prompt=prompt, steps=v["steps"],
                          negative_prompt=negative, duration_seconds=seconds, guidance_scale=1, guidance_scale_2=1, seed=seed, randomize_seed=False)
        return hf_space.save(r[0] if isinstance(r, (list, tuple)) else r, out)
