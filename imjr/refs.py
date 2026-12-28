"""조랭이 기준 사진 등록과 확인. 사용자가 준 사진만 쓰고, 원본 파일은 읽기만 한다."""
from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageOps
from .core import ROOT, WORK, Blocked, log, pet
from .media import sha256

LOCAL = ROOT / "assets" / "refs"


def key(ref_id: str) -> str:
    return f"refs/{pet()['id']}/{ref_id}.jpg"


def prepare(src: Path, ref_id: str, crop: tuple[int, int, int, int] | None = None) -> Path:
    """원본에서 사본을 만든다. 위치 정보(EXIF)를 지우고, 필요하면 강아지만 남게 자른다."""
    if ref_id not in {r["id"] for r in pet()["refs"]}:
        raise Blocked(f"config/pet_profile.yaml의 refs에 '{ref_id}'가 없습니다", "unknown_reference")
    before = sha256(src)
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    im = im.crop(crop) if crop else im
    if min(im.size) < 480:
        raise Blocked(f"사진이 너무 작습니다: {im.size}. 짧은 변이 480 이상이어야 합니다", "reference_too_small")
    im.thumbnail((1024, 1024), Image.LANCZOS)
    LOCAL.mkdir(parents=True, exist_ok=True)
    out = LOCAL / f"{ref_id}.jpg"
    if out.resolve() == src.resolve():
        raise Blocked("원본과 같은 위치에는 저장하지 않습니다", "reference_same_path")
    im.save(out, quality=95)
    assert sha256(src) == before, "원본이 바뀌었습니다"
    return out


def upload(storage) -> list[str]:
    done = []
    for r in pet()["refs"]:
        p = LOCAL / r["file"]
        if not p.exists():
            raise Blocked(f"기준 사진이 없습니다: {p}", "reference_missing")
        done.append(storage.put(p, key(r["id"])))
        log(f"등록: {r['id']} ({r['view']}) {Image.open(p).size}")
    return done


def fetch(storage, content_type: str) -> list[Path]:
    out = []
    for ref_id in pet()["use"][content_type]:
        if not storage.exists(key(ref_id)):
            raise Blocked(f"조랭이 기준 사진이 없습니다: {ref_id}. `python -m imjr refs-upload`로 등록하세요.", "reference_missing")
        out.append(storage.get(key(ref_id)))
    return out


def workdir(job_id: str) -> Path:
    p = WORK / job_id
    p.mkdir(parents=True, exist_ok=True)
    return p
