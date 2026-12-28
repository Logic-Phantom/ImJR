import subprocess
import numpy as np
import pytest
from imjr import media, music
from imjr.media import BadVideo


def test_master_joins_shots_and_keeps_length(clip, tmp_path):
    srcs = [clip("m0", 2.0), clip("m1", 2.0, src="testsrc2=s=270x480:r=16,hue=h=90")]
    out = media.master(srcs, music.write(tmp_path / "m.wav", "happy", 110, 4, 1), tmp_path / "o.mp4")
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


@pytest.mark.parametrize("mood", music.CHORDS)
def test_music_is_original_and_clean(mood):
    a, b = music.synth(mood, 100, 3, 1), music.synth(mood, 100, 3, 1)
    assert a.shape == (3 * music.SR, 2) and np.array_equal(a, b) and .3 < np.abs(a).max() < .99 and np.isfinite(a).all()
    assert not np.array_equal(a, music.synth(mood, 100, 3, 2))
