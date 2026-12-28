"""FFmpeg/ffprobe 후처리와 결정적 검사 (AI 없이 수치로 판정하는 부분)."""
from __future__ import annotations
import hashlib, json, subprocess
from pathlib import Path
import numpy as np
from .core import Blocked, ImjrError, cfg


class BadVideo(ImjrError):
    code = "bad_video"


def _run(args: list[str], timeout: int = 300) -> bytes:
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout)
    except FileNotFoundError as e:
        raise Blocked(f"{args[0]} 가 설치되어 있지 않습니다", "ffmpeg_missing") from e
    except subprocess.TimeoutExpired as e:
        raise BadVideo(f"{args[0]} 시간 초과", "ffmpeg_timeout") from e
    if r.returncode:
        raise BadVideo(f"{args[0]} 실패: {r.stderr.decode('utf8', 'replace').strip()[-300:]}")
    return r.stdout


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def probe(path: Path) -> dict:
    path = Path(path)
    if not path.exists() or path.stat().st_size < 1000:
        raise BadVideo("영상 파일이 없거나 비어 있습니다", "video_missing")
    d = json.loads(_run(["ffprobe", "-v", "error", "-count_packets", "-show_streams", "-show_format", "-of", "json", str(path)], 60))
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    if not v:
        raise BadVideo("영상 트랙이 없습니다")
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    n, m = (int(x) for x in v["r_frame_rate"].split("/"))
    rot = next((abs(int(x["rotation"])) for x in v.get("side_data_list", []) if "rotation" in x), 0)
    w, h = (v["height"], v["width"]) if rot in (90, 270) else (v["width"], v["height"])
    return {"codec": v["codec_name"], "pix_fmt": v.get("pix_fmt"), "width": w, "height": h, "fps": round(n / (m or 1), 3),
            "frames": int(v.get("nb_read_packets") or 0), "seconds": float(d["format"].get("duration") or v.get("duration") or 0),
            "audio": a and a["codec_name"], "bytes": path.stat().st_size}


def check_source(path: Path) -> dict:
    """공급자에게서 받은 원본: 깨진 파일, 길이, 방향."""
    i, m = probe(path), cfg()["media"]
    if not m["min_seconds"] <= i["seconds"] <= m["max_seconds"]:
        raise BadVideo(f"영상 길이 {i['seconds']:.1f}초 (허용 {m['min_seconds']}~{m['max_seconds']}초)", "bad_duration")
    if abs(i["width"] / i["height"] - 9 / 16) > 0.06:
        raise BadVideo(f"세로 9:16이 아닙니다: {i['width']}x{i['height']}", "bad_aspect_ratio")
    _run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v:0", "-f", "null", "-"], 120)      # 끝까지 풀리는지
    return i


def frames(path: Path, w: int = 90, h: int = 160) -> np.ndarray:
    raw = _run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], 120)
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3).astype(np.float32)


def motion_check(path: Path) -> dict:
    """검은 화면, 멈춘 영상, 장면 전환, 깜빡임, 색 변화. problems가 비어 있으면 통과."""
    t, f = cfg()["media"]["thresholds"], frames(path)
    luma = f @ np.array([.299, .587, .114], np.float32)
    level, diff = luma.mean((1, 2)), np.abs(np.diff(luma, axis=0)).mean((1, 2))
    second = np.abs(np.diff(level, 2)) if len(level) > 2 else np.zeros(1)      # 밝기가 튀었다 돌아오는 정도
    k = max(1, len(f) // 10)
    drift = np.abs(f[:k].mean((0, 1, 2)) - f[-k:].mean((0, 1, 2))).max()
    m = {"min_luma": level.min(), "mean_diff": diff.mean(), "max_diff": diff.max(), "flicker": second.max(), "color_drift": drift}
    problems = [name for name, bad in (("black_frame", m["min_luma"] < t["black_luma"]), ("frozen", m["mean_diff"] < t["freeze_diff"]),
                                       ("scene_cut", m["max_diff"] > t["cut_diff"]), ("flicker", m["flicker"] > t["flicker_luma"]),
                                       ("color_drift", drift > t["color_drift"])) if bad]
    return {"metrics": {a: round(float(b), 2) for a, b in m.items()}, "problems": problems}


def master(srcs: list[Path], music: Path, out: Path) -> dict:
    """장면들을 이어 1080x1920 30fps H.264 + AAC로 만든다. 모자란 프레임은 움직임 보간으로 채운다 (장면마다 따로 해서 경계가 섞이지 않는다).

    공급자가 넣은 워터마크를 지우거나 가리지 않는다. 비율 차이만큼만 가운데 기준으로 자른다. 원본 해상도는 작업 기록에 따로 남긴다.
    """
    m, infos = cfg()["media"], [probe(s) for s in srcs]
    sec, chains, args = sum(i["seconds"] for i in infos), [], []
    for n, (src, info) in enumerate(zip(srcs, infos)):
        interp = f"minterpolate=fps={m['fps']}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1," if info["fps"] < m["fps"] - 1 else f"fps={m['fps']},"
        chains.append(f"[{n}:v]{interp}scale={m['width']}:{m['height']}:force_original_aspect_ratio=increase:flags=lanczos,crop={m['width']}:{m['height']},"
                      f"setsar=1,format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v{n}]")
        args += ["-i", str(src)]
    n = len(srcs)
    chains.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,fps={m['fps']}[v]")
    chains.append(f"[{n}:a]atrim=0:{sec:.3f},afade=t=in:d=0.15,afade=t=out:st={max(0, sec - .5):.3f}:d=0.5,loudnorm=I=-15:TP=-1.5:LRA=9,aresample=48000[a]")
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-v", "error", "-y", *args, "-i", str(music), "-filter_complex", ";".join(chains), "-map", "[v]", "-map", "[a]",
          "-c:v", "libx264", "-preset", "medium", "-crf", str(m["crf"]), "-profile:v", "high", "-c:a", "aac", "-b:a", "192k",
          "-t", f"{sec:.3f}", "-movflags", "+faststart", "-map_metadata", "-1", "-metadata", "comment=AI-generated video", str(out)], 600)
    i = probe(out)
    if (i["codec"], i["width"], i["height"], i["audio"]) != ("h264", m["width"], m["height"], "aac") or abs(i["fps"] - m["fps"]) > .1:
        raise BadVideo(f"최종 규격 불일치: {i}", "bad_master")
    if i["bytes"] > m["max_bytes"]:
        raise BadVideo(f"파일이 너무 큽니다: {i['bytes']}", "too_large")
    return i


def stills(path: Path, count: int, folder: Path, width: int = 432) -> list[Path]:
    """검수용 정지 화면을 고르게 뽑는다."""
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("still_*.jpg"):
        old.unlink()
    n = probe(path)["frames"]
    step = max(1, (n - 1) // max(1, count - 1))
    _run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-vf", f"select='not(mod(n,{step}))',scale={width}:-2", "-fps_mode", "vfr",
          "-frames:v", str(count), "-q:v", "3", str(folder / "still_%02d.jpg")], 120)
    return sorted(folder.glob("still_*.jpg"))
