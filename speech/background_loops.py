#!/usr/bin/env python3
"""Four original room tones. Rain, a hearth, night insects, and a cafe."""

import wave

import numpy as np

from places import ASSETS

OUT = ASSETS / "loops"
RATE = 24000
SECONDS = 8.0


def _write(name: str, audio: np.ndarray) -> None:
    audio = np.clip(audio, -1.0, 1.0)
    peak = float(np.max(np.abs(audio))) or 1.0
    audio = audio * (0.28 / peak)
    pcm = (audio * 32767.0).astype(np.int16)
    path = OUT / f"{name}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(pcm.tobytes())
    print(f"loop\t{name}\t{path.stat().st_size}", flush=True)


def _seamless(audio: np.ndarray, fade: float = 0.45) -> np.ndarray:
    n = int(RATE * fade)
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    head = audio[:n]
    tail = audio[-n:]
    body = audio[:-n].copy()
    body[:n] = tail * (1.0 - ramp) + head * ramp
    return body


def _lowpass(audio: np.ndarray, coeff: float) -> np.ndarray:
    out = np.empty_like(audio)
    acc = np.float32(0.0)
    one = np.float32(1.0 - coeff)
    gain = np.float32(coeff)
    for i, sample in enumerate(audio):
        acc = gain * sample + one * acc
        out[i] = acc
    return out


def rain() -> np.ndarray:
    rng = np.random.default_rng(11)
    n = int(RATE * SECONDS)
    noise = rng.normal(0, 1, n).astype(np.float32)
    bed = _lowpass(noise, 0.08) * 0.35
    drops = np.zeros(n, dtype=np.float32)
    for at in rng.integers(0, n - 400, 90):
        length = int(rng.integers(40, 180))
        env = np.linspace(1.0, 0.0, length, dtype=np.float32) ** 2
        drops[at : at + length] += env * rng.normal(0, 1, length).astype(np.float32) * 0.8
    return _seamless(bed + _lowpass(drops, 0.35))


def hearth() -> np.ndarray:
    rng = np.random.default_rng(22)
    n = int(RATE * SECONDS)
    t = np.arange(n, dtype=np.float32) / RATE
    rumble = (np.sin(2 * np.pi * 58 * t) * 0.15 + np.sin(2 * np.pi * 93 * t) * 0.08).astype(np.float32)
    crackle = np.zeros(n, dtype=np.float32)
    for at in rng.integers(0, n - 300, 46):
        length = int(rng.integers(20, 90))
        env = np.linspace(1.0, 0.0, length, dtype=np.float32)
        crackle[at : at + length] += env * rng.normal(0, 1, length).astype(np.float32)
    air = _lowpass(rng.normal(0, 1, n).astype(np.float32), 0.02) * 0.2
    return _seamless(rumble + crackle * 0.55 + air)


def night() -> np.ndarray:
    rng = np.random.default_rng(33)
    n = int(RATE * SECONDS)
    t = np.arange(n, dtype=np.float32) / RATE
    wind = _lowpass(rng.normal(0, 1, n).astype(np.float32), 0.015) * 0.45
    chirps = np.zeros(n, dtype=np.float32)
    step = int(RATE * 0.42)
    phase = 0.0
    for start in range(int(RATE * 0.2), n - int(RATE * 0.08), step):
        length = int(RATE * 0.045)
        local = np.arange(length, dtype=np.float32) / RATE
        tone = np.sin(2 * np.pi * (4100 + 180 * np.sin(phase)) * local)
        env = np.sin(np.linspace(0, np.pi, length, dtype=np.float32))
        chirps[start : start + length] += (tone * env).astype(np.float32) * 0.22
        phase += 0.7
    return _seamless(wind + chirps)


def cafe() -> np.ndarray:
    rng = np.random.default_rng(44)
    n = int(RATE * SECONDS)
    murmur = _lowpass(rng.normal(0, 1, n).astype(np.float32), 0.05)
    murmur += _lowpass(rng.normal(0, 1, n).astype(np.float32), 0.2) * 0.25
    clink = np.zeros(n, dtype=np.float32)
    for at in (int(RATE * 1.6), int(RATE * 4.2), int(RATE * 6.5)):
        length = int(RATE * 0.09)
        local = np.arange(length, dtype=np.float32) / RATE
        env = np.exp(-local * 28)
        clink[at : at + length] += (np.sin(2 * np.pi * 1860 * local) * env).astype(np.float32) * 0.35
    return _seamless(murmur * 0.55 + clink)


def build() -> None:
    _write("rain", rain())
    _write("hearth", hearth())
    _write("night", night())
    _write("cafe", cafe())


if __name__ == "__main__":
    build()
