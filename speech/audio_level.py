"""Bring spoken audio to one loudness.

Speech RMS is the level, measured on the voiced frames. A peak past the
ceiling turns the whole line down. Samples are never bent. A tanh on the
peaks was the grit on the loud notes.
"""

import numpy as np

TARGET_DB = -20.0
PEAK = 0.80


# A breath inside a line. Anything longer is a hole, and a hole is not part of the reading.
BREATH_S = 0.11
# The seam between two lines. The line itself already ends on a word.
SEAM_S = 0.05


def close_gaps(audio: np.ndarray, rate: int, max_s: float = BREATH_S) -> np.ndarray:
    """Trim the ends and collapse quiet longer than a short breath.

    A speech model leaves a pause after a line, and a short line can come back
    with many seconds of silence after the words. The reading keeps a breath.
    """
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    if x.size == 0 or rate <= 0:
        return x
    window = max(1, rate // 100)
    floor = 0.012
    spans: list[tuple[int, int, bool]] = []
    index = 0
    total = int(x.size)
    while index < total:
        stop = min(total, index + window)
        peak = float(np.max(np.abs(x[index:stop])))
        quiet = peak < floor
        if spans and spans[-1][2] == quiet:
            spans[-1] = (spans[-1][0], stop, quiet)
        else:
            spans.append((index, stop, quiet))
        index = stop
    while spans and spans[0][2]:
        spans.pop(0)
    while spans and spans[-1][2]:
        spans.pop()
    if not spans:
        return np.zeros(max(1, int(rate * 0.04)), dtype=np.float32)
    cap = max(1, int(max_s * rate))
    parts = []
    for start, stop, quiet in spans:
        piece = x[start:stop]
        if quiet and piece.size > cap:
            piece = piece[:cap]
        parts.append(piece)
    out = np.concatenate(parts).astype(np.float32)
    ramp = min(max(1, int(rate * 0.006)), out.size // 2)
    if ramp > 1:
        fade = np.linspace(0.0, 1.0, ramp, dtype=np.float32)
        out[:ramp] *= fade
        out[-ramp:] *= fade[::-1]
    return out


def place_line(pieces: list, cursor: int, audio: np.ndarray, rate: int) -> int:
    """One spoken line on the end of the take. A short seam, then the words."""
    line = close_gaps(audio, rate)
    if pieces:
        seam = max(1, int(rate * SEAM_S))
        pieces.append(np.zeros(seam, dtype=np.float32))
        cursor += seam
    pieces.append(line)
    return cursor + int(line.size)


def match_level(audio: np.ndarray, target_db: float = TARGET_DB, peak: float = PEAK) -> np.ndarray:
    x = np.asarray(audio, dtype=np.float32).reshape(-1)
    if x.size < 16:
        return x
    x = x - float(np.mean(x))
    frame = 480
    if x.size < frame * 4:
        power = float(np.mean(x * x))
        rms = float(np.sqrt(power + 1e-12))
    else:
        count = x.size // frame
        frames = x[: count * frame].reshape(count, frame)
        energy = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
        voiced = energy[energy > 0.01]
        if voiced.size < 3:
            voiced = energy[energy > float(np.max(energy)) * 0.25]
        if voiced.size == 0:
            return x.astype(np.float32)
        rms = float(np.sqrt(np.mean(voiced * voiced)))
    if rms < 1e-5:
        return x.astype(np.float32)
    target = float(10 ** (target_db / 20.0))
    y = x * np.float32(target / rms)
    ceiling = float(peak)
    hot = float(np.max(np.abs(y))) if y.size else 0.0
    if hot > ceiling > 0.0:
        y = y * np.float32(ceiling / hot)
    return y.astype(np.float32)


def _check() -> None:
    rate = 24000
    voice = np.zeros(rate, dtype=np.float32)
    voice[1000:8000] = 0.2
    hole = np.zeros(int(rate * 27), dtype=np.float32)
    closed = close_gaps(np.concatenate([voice, hole]), rate)
    assert closed.size < rate * 2, closed.size
    assert float(np.max(np.abs(closed))) > 0.05
    pieces: list = []
    cursor = place_line(pieces, 0, voice, rate)
    cursor = place_line(pieces, cursor, voice, rate)
    joined = np.concatenate(pieces)
    # The seam is the only quiet between the two lines.
    assert joined.size < rate * 2
    quiet = np.abs(joined) < 0.012
    run = 0
    longest = 0
    for flag in quiet:
        run = run + 1 if flag else 0
        longest = max(longest, run)
    assert longest < int(rate * 0.2), longest


if __name__ == "__main__":
    _check()
    print("audio level ok")
