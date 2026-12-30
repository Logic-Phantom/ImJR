import subprocess, wave
import numpy as np
import pytest
from imjr import media, music
from imjr.core import bgm, concepts
from imjr.media import BadVideo


def test_master_joins_shots_and_keeps_length(clip, tmp_path):
    srcs = [clip("m0", 2.0), clip("m1", 2.0, src="testsrc2=s=270x480:r=16,hue=h=90")]
    out = media.master(srcs, music.write(tmp_path / "m.wav", "funshine_1", 4), tmp_path / "o.mp4")
    assert (out["codec"], out["width"], out["height"], out["fps"], out["audio"]) == ("h264", 1080, 1920, 30.0, "aac")
    assert abs(out["seconds"] - 4) < .15 and abs(out["frames"] - 120) <= 4
    assert len(media.stills(tmp_path / "o.mp4", 8, tmp_path / "s")) == 8


def test_broken_and_wrong_files_rejected(clip, tmp_path):
    cut = tmp_path / "cut.mp4"; cut.write_bytes(clip("a").read_bytes()[:9000])
    empty = tmp_path / "e.mp4"; empty.write_bytes(b"")
    for bad, code in ((cut, "bad_video"), (empty, "video_missing"), (tmp_path / "none.mp4", "video_missing"), (clip("short", 1.0), "bad_duration"),
                      (clip("long", 11), "bad_duration"), (clip("wide", 2.2, "480x270"), "bad_aspect_ratio")):
        with pytest.raises(BadVideo) as e:
            media.check_source(bad)
        assert e.value.code == code, bad
    assert media.check_source(clip("a"))["fps"] == 16


@pytest.mark.parametrize("name,src,problem", [
    ("black", "color=c=black:s=270x480:r=16", "black_frame"), ("still", "color=c=gray:s=270x480:r=16", "frozen"),
    ("flash", "testsrc2=s=270x480:r=16,eq=brightness='if(eq(mod(n,8),4),0.5,0)':eval=frame", "flicker"),
    ("cut", "testsrc2=s=270x480:r=16,negate=enable='gte(n,16)'", "scene_cut")])
def test_motion_problems_found(clip, name, src, problem):
    assert problem in media.motion_check(clip(name, 2.2, src=src))["problems"]


def test_normal_motion_passes(clip):
    assert media.motion_check(clip("a"))["problems"] == []


def test_every_mood_has_licensed_music():
    m, files = bgm(), {p.stem for p in music.FOLDER.glob("*.ogg")}
    clips = {f"{k}_{n}" for k, t in m["tracks"].items() for n in range(1, len(t["starts"]) + 1)}
    assert files == clips == {c for v in m["moods"].values() for c in v}, "파일, 출처 기록, 분위기 목록이 서로 맞아야 한다"
    assert all(t["license"] == "CC0-1.0" and t["page"].startswith("https://") and t["artist"] and len(t["sha256"]) == 64 for t in m["tracks"].values())
    for con in concepts()["dance"] + concepts()["cooking"]:
        assert music.pick(con["mood"], 1) == music.pick(con["mood"], 1) and len({music.pick(con["mood"], s) for s in range(40)}) == len(m["moods"][con["mood"]]) >= 2


@pytest.mark.parametrize("clip", sorted(p.stem for p in music.FOLDER.glob("*.ogg")))
def test_music_starts_at_once_and_fills_video(clip, tmp_path):
    with wave.open(str(music.write(tmp_path / "m.wav", clip, 25))) as w:          # 구간보다 길어도 끊기지 않는다
        assert (w.getnchannels(), w.getframerate()) == (2, 48000) and abs(w.getnframes() / 48000 - 25) < .05
        a = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2).mean(1) / 32768
    level = np.sqrt((a[:len(a) // 24000 * 24000].reshape(-1, 24000) ** 2).mean(1))          # 0.5초마다
    assert level[0] > .02 and level.min() > .01, "첫 순간부터 소리가 나고 중간에 비지 않는다"
