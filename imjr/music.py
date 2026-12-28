"""오리지널 배경 음악 합성. 외부 음원이나 샘플을 쓰지 않으므로 저작권 문제가 없다."""
from __future__ import annotations
import random, wave
from pathlib import Path
import numpy as np

SR = 48000
CHORDS = {"happy": [(0, 4, 7), (9, 12, 16), (5, 9, 12), (7, 11, 14)], "pop": [(5, 9, 12), (7, 11, 14), (4, 7, 11), (9, 12, 16)],
          "disco": [(9, 12, 16), (2, 5, 9), (7, 11, 14), (0, 4, 7)], "hiphop": [(9, 12, 16), (5, 9, 12)], "slow": [(0, 4, 11), (9, 12, 19), (5, 9, 16), (7, 11, 14)],
          "cozy": [(0, 4, 7), (5, 9, 12), (0, 4, 7), (7, 11, 14)], "playful": [(0, 4, 7), (2, 5, 9), (7, 11, 14), (0, 4, 7)], "fresh": [(5, 9, 12), (0, 4, 7), (7, 11, 14), (9, 12, 16)]}
DRUMS = {"happy": "k.h.s.h.k.k.s.h.", "pop": "k.h.s.h.k.h.s.hh", "disco": "k.h.k.h.k.h.k.h.", "hiphop": "k..hs..k..k.s..h", "slow": "k...h...s...h...",
         "cozy": "k...s...k...s...", "playful": "k.h.s.h.k.h.s.h.", "fresh": "k.h.s.h.k.k.s.h."}


def _hz(semi: float) -> float:
    return 261.63 * 2 ** (semi / 12)


def _pluck(freq: float, sec: float, bright: float) -> np.ndarray:
    t = np.arange(int(sec * SR)) / SR
    return sum(np.sin(2 * np.pi * freq * k * t) * np.exp(-t * (3 + 2.5 * k)) * bright ** (k - 1) / k for k in range(1, 6)) * np.minimum(1, t / .004)


def synth(mood: str, bpm: int, seconds: float, seed: int) -> np.ndarray:
    rng, noise = random.Random(seed), np.random.default_rng(seed)
    step = 60 / bpm / 4
    out = np.zeros((int((seconds + 2) * SR), 2), np.float32)
    key, chords, drums = rng.choice([-3, -1, 0, 2, 4]), CHORDS[mood], DRUMS[mood]

    def add(sig: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
        i = int(at * SR)
        n = min(len(sig), len(out) - i)
        if n > 0:
            out[i:i + n, 0] += sig[:n] * gain * (1 - max(0, pan))
            out[i:i + n, 1] += sig[:n] * gain * (1 + min(0, pan))

    t = np.arange(int(.25 * SR)) / SR
    kick = np.sin(2 * np.pi * (48 * t + 5.5 * (1 - np.exp(-t * 32)))) * np.exp(-t * 14)
    snare = (noise.normal(size=len(t)) * .5 + np.sin(2 * np.pi * 190 * t) * .5) * np.exp(-t * 22)
    hat = np.diff(noise.normal(size=len(t) + 1)) * np.exp(-t * 70)
    motif = [rng.choice([0, 1, 2, 2, 1, None]) for _ in range(8)]           # 한 마디 멜로디를 정해 두고 반복·변주한다
    for n in range(int(seconds / step) + 1):
        at, chord = n * step, chords[(n // 16) % len(chords)]
        hit = drums[n % 16]
        soft = .55 if mood in ("slow", "cozy") else 1
        if hit == "k": add(kick, at, .75 * soft)
        if hit == "s": add(snare, at, .30 * soft)
        if hit == "h": add(hat, at, .10 * soft, .25)
        if n % 4 == 0: add(_pluck(_hz(key + chord[0] - 24), .5, .5), at, .42)
        if n % 8 == 4 or (mood in ("disco", "pop") and n % 4 == 2):
            for j, c in enumerate(chord): add(_pluck(_hz(key + c), .6, .35), at, .13, (j - 1) * .5)
        if n % 2 == 0 and (m := motif[(n // 2) % 8]) is not None:
            octave = 12 + (12 if (n // 32) % 2 and rng.random() < .4 else 0)
            add(_pluck(_hz(key + chord[m] + octave), .5, .28), at, .20, -.15)
    out = out[:int(seconds * SR)]
    return np.tanh(out * 1.1) * .8


def write(path: Path, mood: str, bpm: int, seconds: float, seed: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((synth(mood, bpm, seconds, seed) * 32767).astype("<i2").tobytes())
    return path
