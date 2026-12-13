#!/usr/bin/env python3
"""Old synthesized audience cues. The recordings live in doll-assets/sounds.

build() writes those synthesized clips only when DOLL_SYNTH_SOUNDS=1.
A normal run leaves the recordings in place.
"""

import math
import os
import sys
import wave

import numpy as np

from places import ASSETS

OUT = ASSETS / "sounds"
RATE = 24000

# Seconds match speak.py and page.cpp. A cue with no words is this long.
LENGTH = {
    "applause": 3.2,
    "cheers": 2.6,
    "boos": 2.4,
    "laugh": 2.2,
    "drumroll": 2.6,
    "rimshot": 1.1,
}


def _lowpass(audio, cutoff):
    audio = np.asarray(audio, dtype=np.float64)
    coeff = 1.0 - math.exp(-2.0 * math.pi * float(cutoff) / RATE)
    out = np.empty_like(audio)
    acc = 0.0
    for i, sample in enumerate(audio):
        acc += coeff * (sample - acc)
        out[i] = acc
    return out


def _highpass(audio, cutoff):
    return np.asarray(audio, dtype=np.float64) - _lowpass(audio, cutoff)


def _bandpass(audio, freq, q):
    """RBJ constant-skirt bandpass. Peak gain is Q, so callers scale after."""
    audio = np.asarray(audio, dtype=np.float64)
    w0 = 2.0 * math.pi * float(freq) / RATE
    alpha = math.sin(w0) / (2.0 * max(0.2, float(q)))
    a0 = 1.0 + alpha
    b0 = alpha / a0
    b2 = -alpha / a0
    a1 = -2.0 * math.cos(w0) / a0
    a2 = (1.0 - alpha) / a0
    out = np.empty_like(audio)
    x1 = x2 = y1 = y2 = 0.0
    for i, sample in enumerate(audio):
        y0 = b0 * sample + b2 * x2 - a1 * y1 - a2 * y2
        x2 = x1
        x1 = sample
        y2 = y1
        y1 = y0
        out[i] = y0
    return out


def _rms(audio):
    audio = np.asarray(audio, dtype=np.float64)
    return float(np.sqrt(np.mean(audio * audio)) + 1e-12)


def _unit(audio):
    audio = np.asarray(audio, dtype=np.float64)
    peak = float(np.max(np.abs(audio)))
    if peak < 1e-8:
        return audio
    return audio / peak


def _add(buf, start, clip, gain=1.0):
    if gain == 0.0 or len(clip) == 0:
        return
    start = int(start)
    if start >= len(buf) or start + len(clip) <= 0:
        return
    i0 = max(0, start)
    c0 = i0 - start
    count = min(len(buf) - i0, len(clip) - c0)
    if count > 0:
        buf[i0 : i0 + count] += clip[c0 : c0 + count] * gain


def _silence(seconds):
    return np.zeros(int(round(seconds * RATE)), dtype=np.float64)


def _envelope(n, attack, decay):
    t = np.arange(n, dtype=np.float64) / RATE
    rise = np.minimum(1.0, t / max(attack, 1e-4))
    return rise * np.exp(-t / max(decay, 1e-4))


def _glottal(f0):
    """Differentiated Rosenberg pulse. A sine has no vowel in it."""
    f0 = np.asarray(f0, dtype=np.float64)
    phase = np.cumsum(f0 / RATE)
    phase -= np.floor(phase)
    open_q = 0.48
    pulse = np.where(phase < open_q, 0.5 * (1.0 - np.cos(math.pi * phase / open_q)), 0.0)
    return np.diff(pulse, prepend=pulse[0])


def _formants(source, specs):
    mixed = np.zeros(len(source), dtype=np.float64)
    for freq, q, gain in specs:
        band = _bandpass(source, freq, q)
        mixed += band * (gain / _rms(band))
    return mixed


def _drift(n, rng, depth):
    noise = _lowpass(rng.normal(0.0, 1.0, n), 6.0)
    noise /= np.max(np.abs(noise)) + 1e-9
    return 1.0 + depth * noise


def _room(audio, wet):
    """Short damped repeats, so a dry oscillator does not sit in a void."""
    audio = np.asarray(audio, dtype=np.float64)
    wet_sum = np.zeros_like(audio)
    for delay, feedback, cutoff, gain in (
        (0.013, 0.28, 4200.0, 0.45),
        (0.019, 0.34, 3200.0, 0.32),
        (0.031, 0.40, 2400.0, 0.22),
        (0.047, 0.36, 1800.0, 0.14),
    ):
        step = int(delay * RATE)
        comb = np.zeros_like(audio)
        coeff = 1.0 - math.exp(-2.0 * math.pi * cutoff / RATE)
        state = 0.0
        for i in range(len(audio)):
            delayed = comb[i - step] if i >= step else 0.0
            src = (audio[i - step] if i >= step else 0.0) + feedback * delayed
            state += coeff * (src - state)
            comb[i] = state
        wet_sum += comb * gain
    return audio * (1.0 - wet) + wet_sum * wet


def _seamless(audio, fade):
    """Overlap the ends so a cue under a spoken line does not pump."""
    n = int(RATE * fade)
    if n < 8 or n * 2 >= len(audio):
        return audio
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float64)
    head = audio[:n]
    tail = audio[-n:]
    body = audio[:-n].copy()
    body[:n] = tail * (1.0 - ramp) + head * ramp
    return body


def _finish(audio, loop_fade, end_fade, drive=1.15):
    audio = np.asarray(audio, dtype=np.float64)
    audio -= np.mean(audio)
    if loop_fade > 0.0:
        # The buffer is the cue plus the crossfade. Trimming lands on LENGTH.
        audio = _seamless(audio, loop_fade)
    else:
        n = max(2, int(end_fade * RATE))
        audio[:n] *= np.linspace(0.0, 1.0, n)
        audio[-n:] *= np.linspace(1.0, 0.0, n)
    peak = float(np.max(np.abs(audio))) or 1.0
    audio = np.tanh(audio * (drive / peak))
    peak = float(np.max(np.abs(audio))) or 1.0
    return (audio * (0.82 / peak)).astype(np.float32)


def _clap(rng):
    n = int(rng.uniform(0.02, 0.04) * RATE)
    noise = rng.normal(0.0, 1.0, n)
    palm = _bandpass(noise, float(rng.uniform(650.0, 1200.0)), 0.9)
    crack = _bandpass(noise, float(rng.uniform(1700.0, 3000.0)), 0.75)
    thump = _lowpass(noise, 220.0)
    palm = palm / (_rms(palm) + 1e-9)
    crack = crack / (_rms(crack) + 1e-9)
    thump = thump / (_rms(thump) + 1e-9)
    # A hand closes over a couple of milliseconds. A one-sample spike is a tick.
    env = _envelope(n, 0.0022, float(rng.uniform(0.009, 0.018)))
    clip = (palm * 0.7 + crack * 0.62 + thump * 0.22) * env
    if rng.random() < 0.5:
        gap = int(rng.uniform(0.0024, 0.005) * RATE)
        if 0 < gap < n:
            clip[gap:] += clip[:-gap] * float(rng.uniform(0.3, 0.55))
    return _unit(clip)


def applause():
    rng = np.random.default_rng(11)
    fade = 0.18
    span = LENGTH["applause"] + fade
    n = int(span * RATE)
    buf = _silence(span)
    white = rng.normal(0.0, 1.0, n)
    bed = _bandpass(white, 1500.0, 0.5)
    bed /= _rms(bed)
    flutter = np.abs(_lowpass(rng.normal(0.0, 1.0, n), 28.0))
    flutter /= np.max(flutter) + 1e-9
    buf += bed * (0.5 + 0.5 * flutter) * 0.055
    # Hands in uneven bunches. A flat noise bed is rain. A grid of ticks is a gun.
    t = 0.02
    while t < span - 0.05:
        t += float(rng.uniform(0.055, 0.16))
        for _ in range(int(rng.integers(1, 3))):
            at = t + float(rng.uniform(0.0, 0.018))
            gain = float(rng.uniform(0.16, 0.42))
            if rng.random() < 0.18:
                gain *= 1.8
            _add(buf, int(at * RATE), _clap(rng), gain)
    return _finish(_room(_highpass(buf, 120.0), 0.16), fade, 0.0, drive=1.02)


def _held_voice(rng, seconds, pitch, formants, noise_mix, glide, breath=0.1):
    n = max(1, int(seconds * RATE))
    t = np.arange(n, dtype=np.float64) / RATE
    shape = np.clip(t / max(seconds, 1e-3), 0.0, 1.0)
    f0 = pitch * (1.0 + glide * np.sin(math.pi * shape))
    f0 = f0 * _drift(n, rng, 0.018)
    vibrato = 1.0 + 0.012 * np.sin(2.0 * math.pi * float(rng.uniform(4.4, 6.4)) * t)
    pulse = _glottal(f0 * vibrato)
    soft = _lowpass(pulse, 850.0)
    source = soft / _rms(soft) * 0.62 + pulse / _rms(pulse) * 0.38
    if noise_mix > 0.0:
        air = _highpass(rng.normal(0.0, 1.0, n), 700.0)
        source = source / _rms(source) * (1.0 - noise_mix) + air / _rms(air) * noise_mix
    voice = _formants(source, formants)
    tremolo = (1.0 - breath) + breath * np.sin(
        2.0 * math.pi * float(rng.uniform(1.6, 3.2)) * t + float(rng.uniform(0, 6))
    )
    env = np.ones(n, dtype=np.float64)
    attack = int(float(rng.uniform(0.03, 0.07)) * RATE)
    attack = min(attack, n)
    if attack > 1:
        env[:attack] = np.linspace(0.0, 1.0, attack)
    return voice * tremolo * env


def cheers():
    rng = np.random.default_rng(12)
    fade = 0.16
    span = LENGTH["cheers"] + fade
    buf = _silence(span)
    woo = ((480, 5.0, 1.0), (1100, 6.0, 0.8), (2600, 6.5, 0.42))
    yeah = ((720, 4.5, 1.0), (1700, 5.5, 0.9), (2900, 6.5, 0.45))
    for pitch, level in (
        (188, 0.14),
        (226, 0.13),
        (264, 0.12),
        (310, 0.10),
        (360, 0.09),
        (214, 0.11),
    ):
        formants = tuple((freq * float(rng.uniform(0.93, 1.07)), q, gain) for freq, q, gain in woo)
        clip = _held_voice(rng, span - float(rng.uniform(0.0, 0.1)), pitch, formants, 0.28, 0.34, 0.22)
        _add(buf, int(rng.uniform(0.0, 0.04) * RATE), clip, level)
    for _ in range(14):
        pitch = float(rng.uniform(230, 490))
        formants = tuple((freq * float(rng.uniform(0.93, 1.08)), q, gain) for freq, q, gain in yeah)
        length = float(rng.uniform(0.16, 0.34))
        clip = _held_voice(rng, length, pitch, formants, 0.34, 0.18, 0.08)
        release = max(1, int(0.05 * RATE))
        if release < len(clip):
            clip[-release:] *= np.linspace(1.0, 0.0, release)
        _add(buf, int(rng.uniform(0.0, span - length) * RATE), clip, float(rng.uniform(0.28, 0.55)))
    return _finish(_room(_highpass(buf, 100.0), 0.22), fade, 0.0, drive=1.05)


def boos():
    rng = np.random.default_rng(13)
    fade = 0.16
    span = LENGTH["boos"] + fade
    buf = _silence(span)
    vowel = ((420, 5.5, 1.0), (980, 6.0, 0.82), (2400, 6.5, 0.3))
    for pitch, level in (
        (118, 0.30),
        (136, 0.28),
        (154, 0.26),
        (176, 0.24),
        (198, 0.20),
        (228, 0.18),
        (260, 0.15),
        (142, 0.16),
    ):
        formants = tuple((freq * float(rng.uniform(0.94, 1.07)), q, gain) for freq, q, gain in vowel)
        clip = _held_voice(rng, span, pitch, formants, 0.22, -0.18, 0.28)
        at = int(rng.uniform(0.0, 0.45) * RATE)
        burst_n = int(0.03 * RATE)
        burst = _lowpass(rng.normal(0.0, 1.0, burst_n), 900.0) * _envelope(burst_n, 0.003, 0.014)
        _add(buf, at, _unit(burst), level * 0.4)
        _add(buf, at + int(0.018 * RATE), clip, level)
    return _finish(_room(_highpass(buf, 85.0), 0.22), fade, 0.0, drive=1.06)


def _syllable(rng, pitch, formants, length, noise_mix):
    n = int(length * RATE)
    t = np.arange(n, dtype=np.float64) / RATE
    fall = pitch * (1.0 - 0.18 * np.clip(t / length, 0.0, 1.0))
    fall = fall * _drift(n, rng, 0.01)
    source = _glottal(fall)
    if noise_mix > 0.0:
        air = _highpass(rng.normal(0.0, 1.0, n), 900.0)
        source = source / _rms(source) * (1.0 - noise_mix) + air / _rms(air) * noise_mix
    voice = _formants(source, formants)
    env = _envelope(n, float(rng.uniform(0.014, 0.022)), float(rng.uniform(0.07, 0.11)))
    return voice * env


def laugh():
    rng = np.random.default_rng(14)
    fade = 0.12
    span = LENGTH["laugh"] + fade
    buf = _silence(span)
    hah = ((780, 4.5, 1.0), (1350, 5.5, 0.75), (2700, 6.5, 0.38))
    heh = ((560, 4.5, 0.8), (1800, 5.5, 0.95), (2900, 6.5, 0.34))
    # A few people, each with air between the has, staggered so the room stays full.
    cast = (
        (0.00, 172, 0.36),
        (0.18, 214, 0.30),
        (0.34, 148, 0.24),
        (0.52, 246, 0.22),
        (0.08, 198, 0.18),
        (0.70, 310, 0.16),
    )
    for start, pitch, level in cast:
        vowel = hah if pitch < 250 else heh
        at = start
        while at < span - 0.08:
            formants = tuple((freq * float(rng.uniform(0.94, 1.06)), q, gain) for freq, q, gain in vowel)
            length = float(rng.uniform(0.11, 0.16))
            this_pitch = pitch * float(rng.uniform(0.97, 1.04))
            clip = _syllable(rng, this_pitch, formants, length, 0.2)
            _add(buf, int(at * RATE), clip, level * float(rng.uniform(0.8, 1.05)))
            at += float(rng.uniform(0.16, 0.26))
    return _finish(_room(_highpass(buf, 95.0), 0.2), fade, 0.0)


def _snare(rng, rattle):
    n = int(0.08 * RATE)
    t = np.arange(n, dtype=np.float64) / RATE
    freq = 188.0 * (1.0 + 0.07 * np.exp(-t * 40.0))
    phase = 2.0 * math.pi * np.cumsum(freq) / RATE
    body = np.sin(phase) + 0.55 * np.sin(phase * 1.96) + 0.22 * np.sin(phase * 2.83)
    body = body * np.exp(-t / 0.04)
    noise = rng.normal(0.0, 1.0, n)
    snap = _bandpass(noise, 1450.0, 0.8) * np.exp(-t / 0.012)
    wires = _highpass(noise, 2800.0) * np.exp(-t / rattle)
    click = _highpass(noise, 4200.0) * _envelope(n, 0.0008, 0.0024)
    body = body / (_rms(body) + 1e-9)
    snap = snap / (_rms(snap) + 1e-9)
    wires = wires / (_rms(wires) + 1e-9)
    click = click / (_rms(click) + 1e-9)
    return _unit(body * 0.72 + snap * 0.55 + wires * 0.48 + click * 0.22)


def drumroll():
    rng = np.random.default_rng(15)
    buf = _silence(LENGTH["drumroll"])
    t = 0.02
    end = LENGTH["drumroll"] - 0.08
    hand = 0
    while t < end:
        done = t / end
        gap = 0.052 * (1.0 - done) + 0.015 * done
        gap *= float(rng.uniform(0.93, 1.07))
        level = 0.5 + 0.5 * min(1.0, done / 0.55)
        if hand:
            level *= 0.8
        rattle = 0.034 * (1.0 - done) + 0.012 * done
        hit = _snare(rng, rattle)
        _add(buf, int(t * RATE), hit, level)
        t += gap
        hand ^= 1
    return _finish(_room(buf, 0.16), 0.0, 0.012)


def _tom(freq, decay):
    n = int(0.28 * RATE)
    t = np.arange(n, dtype=np.float64) / RATE
    f = freq * (1.0 + 0.07 * np.exp(-t * 35.0))
    phase = 2.0 * math.pi * np.cumsum(f) / RATE
    body = np.sin(phase)
    body += 0.72 * np.sin(phase * 2.05 + 0.4)
    body += 0.34 * np.sin(phase * 2.94 + 1.1)
    body *= np.exp(-t / decay)
    noise = np.random.default_rng(int(freq) + 3).normal(0.0, 1.0, n)
    thud = _bandpass(noise, freq * 1.15, 1.1) * np.exp(-t / 0.018)
    stick = _highpass(noise, 2200.0) * _envelope(n, 0.0008, 0.0035)
    body = body / (_rms(body) + 1e-9)
    thud = thud / (_rms(thud) + 1e-9)
    stick = stick / (_rms(stick) + 1e-9)
    return _unit(body * 0.7 + thud * 0.4 + stick * 0.22)


def _cymbal(rng):
    n = int(0.72 * RATE)
    t = np.arange(n, dtype=np.float64) / RATE
    tone = np.zeros(n, dtype=np.float64)
    for freq, decay, amp in (
        (3180, 0.34, 0.55),
        (4210, 0.28, 0.40),
        (5470, 0.24, 0.32),
        (6920, 0.20, 0.22),
        (8340, 0.16, 0.16),
        (9810, 0.13, 0.10),
    ):
        tone += amp * np.sin(2.0 * math.pi * freq * t + float(rng.uniform(0, 6))) * np.exp(-t / decay)
    wash = _bandpass(rng.normal(0.0, 1.0, n), 6200.0, 0.6)
    wash = wash / (_rms(wash) + 1e-9) * np.exp(-t / 0.22)
    return _unit(tone + wash * 0.65)


def rimshot():
    rng = np.random.default_rng(16)
    buf = _silence(LENGTH["rimshot"])
    _add(buf, int(0.05 * RATE), _tom(148.0, 0.11), 0.85)
    _add(buf, int(0.21 * RATE), _tom(198.0, 0.09), 0.72)
    crack_n = int(0.045 * RATE)
    crack_t = np.arange(crack_n, dtype=np.float64) / RATE
    crack = _highpass(rng.normal(0.0, 1.0, crack_n), 2800.0) * _envelope(crack_n, 0.0006, 0.007)
    at = int(0.37 * RATE)
    _add(buf, at, _unit(crack), 0.9)
    _add(buf, at, _tom(246.0, 0.045), 0.28)
    _add(buf, at, _cymbal(rng), 0.42)
    return _finish(_room(buf, 0.12), 0.0, 0.02)


def _audit(name, audio):
    audio = np.asarray(audio, dtype=np.float64)
    spec = np.abs(np.fft.rfft(audio * np.hanning(len(audio)))) ** 2
    freqs = np.fft.rfftfreq(len(audio), 1.0 / RATE)
    total = float(spec.sum()) + 1e-12

    def share(lo, hi):
        return float(spec[(freqs >= lo) & (freqs < hi)].sum() / total)

    crest = float(np.max(np.abs(audio)) / _rms(audio))
    low = share(0, 160)
    mid = share(180, 2200)
    high = share(2000, 9000)
    print(
        f"{name:10} {len(audio) / RATE:.2f}s  crest {crest:.1f}  "
        f"low {low:.2f}  mid {mid:.2f}  high {high:.2f}",
        flush=True,
    )
    if name == "applause" and (crest > 10.0 or high + mid < 0.65 or low > 0.35):
        raise SystemExit(f"{name} is still a click train")
    if name in {"cheers", "boos", "laugh"} and (mid < 0.32 or low > 0.4 or crest > 9.5):
        raise SystemExit(f"{name} is still a drone")
    if name == "drumroll" and (high < 0.18 or mid < 0.08 or crest > 12.0):
        raise SystemExit(f"{name} is still a row of thumps")
    if name == "rimshot" and high < 0.15:
        raise SystemExit(f"{name} has no crack")


def build():
    if os.environ.get("DOLL_SYNTH_SOUNDS") != "1":
        print("sounds stay on disk. Set DOLL_SYNTH_SOUNDS=1 to synthesize.", flush=True)
        return 0
    clips = {
        "applause": applause(),
        "cheers": cheers(),
        "boos": boos(),
        "laugh": laugh(),
        "drumroll": drumroll(),
        "rimshot": rimshot(),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, audio in clips.items():
        _audit(name, audio)
        path = OUT / f"{name}.wav"
        pcm = np.clip(np.rint(audio * 32767.0), -32767, 32767).astype(np.int16)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(RATE)
            handle.writeframes(pcm.tobytes())
        print(f"sound\t{name}\t{path.stat().st_size}", flush=True)


if __name__ == "__main__":
    sys.exit(build() or 0)
