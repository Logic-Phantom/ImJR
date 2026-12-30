"""배경 음악. CC0 음원에서 신나는 구간만 잘라 둔 파일 중 콘셉트 분위기에 맞는 것을 고른다. 출처와 라이선스는 config/music.yaml에 있다."""
from __future__ import annotations
import random
from pathlib import Path
from .core import ROOT, bgm
from .media import _run

FOLDER = ROOT / "config" / "bgm"


def pick(mood: str, seed: int) -> str:
    return random.Random(seed).choice(bgm()["moods"][mood])


def write(path: Path, clip: str, seconds: float) -> Path:
    """구간의 첫 박부터 영상 길이만큼 쓴다. 영상이 더 길면 8마디 단위로 반복된다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(FOLDER / f"{clip}.ogg"), "-t", f"{seconds:.3f}", "-ac", "2", "-ar", "48000", str(path)], 60)
    return path
