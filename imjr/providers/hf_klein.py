from __future__ import annotations
from pathlib import Path
from PIL import Image
from .. import budget
from ..core import cfg, env
from . import hf_space


class HFKlein:
    """FLUX.2 klein 4B (Apache-2.0). 조랭이 사진 여러 장을 참고해 한 장면을 만든다."""
    name = "hf_klein"

    def available(self) -> bool:
        return bool(env("HF_TOKEN"))

    def cost(self, refs: list[Path]) -> tuple[str, float]:
        return budget.GPU, budget.keyframe_gpu_seconds()

    def generate(self, prompt: str, refs: list[Path], seed: int, out: Path) -> Path:
        from gradio_client import handle_file
        k = cfg()["keyframe"]
        r = hf_space.call(k["hf"]["space"], "/infer", 240, prompt=prompt, input_images=[{"image": handle_file(str(p)), "caption": None} for p in refs],
                          mode_choice="Distilled (4 steps)", seed=seed, randomize_seed=False, width=k["width"], height=k["height"],
                          num_inference_steps=4, guidance_scale=1.0, prompt_upsampling=False)
        tmp = hf_space.save(r[0], out.with_suffix(".download"))
        Image.open(tmp).convert("RGB").save(out)
        tmp.unlink()
        return out
