#!/usr/bin/env python3
"""Narrator voices that are synthesized here. None of them is Mira's clip.

SI is not in this list. His clip is John DiMaggio performing Bender, and a
Klatt synth is not that voice. voice_bank.py reads the clip in doll-assets/voices/si.wav.

espeak-ng speaks a neutral line in a different voice, pitch, and rate for each
age. The wav is the clone source. Zonos speaks from that file, not from Mira.
"""

import ctypes
import subprocess
import sys
import wave
from ctypes import CFUNCTYPE, POINTER, c_char_p, c_int, c_short, c_size_t, c_uint, c_void_p
from pathlib import Path

from places import ASSETS, CLIENT

OUT = ASSETS / "voices"
if not ASSETS.is_dir():
    OUT = CLIENT / "assets" / "voices"
LINE = (
    "Hello. I am here to read this page. "
    "These words stay with me until you choose someone else. "
    "I will say the chapter in my own voice."
)

# id, espeak voices to try, pitch 0-100, rate in words per minute, ffmpeg filter
CAST = (
    ("poppy", ("en-us+f3", "en+f3"), 84, 168, "highpass=f=140,treble=g=2"),
    ("willa", ("en-us+f2", "en+f2"), 64, 172, "highpass=f=100"),
    ("maren", ("en-us+f4", "en+f4"), 44, 158, "highpass=f=80"),
    ("hester", ("en+f1", "en-us+f1", "en+f2"), 30, 128, "highpass=f=70,lowpass=f=3400"),
    ("toby", ("en-us+m3", "en+m3", "en+m2"), 80, 170, "highpass=f=130,treble=g=2"),
    ("ellis", ("en-us+m4", "en+m4", "en+m2"), 56, 168, "highpass=f=90"),
    ("grant", ("en-us+m1", "en+m1"), 38, 152, "highpass=f=75"),
    # en+m5 and en+croak can sit forever inside espeak_Synchronize. m1 speaks.
    ("harlan", ("en-us+m1", "en+m1"), 24, 122, "highpass=f=70,lowpass=f=3200"),
)


class _EventId(ctypes.Union):
    _fields_ = [("number", c_int), ("name", c_char_p), ("string", ctypes.c_char * 8)]


class _Event(ctypes.Structure):
    _fields_ = [
        ("type", c_int),
        ("unique_identifier", c_uint),
        ("text_position", c_int),
        ("length", c_int),
        ("audio_position", c_int),
        ("sample", c_int),
        ("user_data", c_void_p),
        ("id", _EventId),
    ]


_LIB = ctypes.CDLL("libespeak-ng.so.1")
_CB = CFUNCTYPE(c_int, POINTER(c_short), c_int, POINTER(_Event))
_LIB.espeak_Initialize.argtypes = [c_int, c_int, c_char_p, c_int]
_LIB.espeak_Initialize.restype = c_int
_LIB.espeak_SetSynthCallback.argtypes = [_CB]
_LIB.espeak_SetVoiceByName.argtypes = [c_char_p]
_LIB.espeak_SetVoiceByName.restype = c_int
_LIB.espeak_SetParameter.argtypes = [c_int, c_int, c_int]
_LIB.espeak_SetParameter.restype = c_int
_LIB.espeak_Synth.argtypes = [c_void_p, c_size_t, c_uint, c_int, c_uint, c_uint, POINTER(c_uint), c_void_p]
_LIB.espeak_Synth.restype = c_int
_LIB.espeak_Synchronize.restype = c_int

_CHUNKS: list[bytes] = []


@_CB
def _on_audio(wav, count, _events):
    if wav and count > 0:
        _CHUNKS.append(ctypes.string_at(wav, count * 2))
    return 0


def _synth_file(voice: str, pitch: int, rate: int, dest: Path, text: str) -> None:
    """One espeak voice, in its own process. A hung voice can be killed."""
    sample_rate = _LIB.espeak_Initialize(1, 0, None, 0)
    if sample_rate <= 0:
        raise SystemExit(2)
    _LIB.espeak_SetSynthCallback(_on_audio)
    if _LIB.espeak_SetVoiceByName(voice.encode()) != 0:
        raise SystemExit(3)
    _LIB.espeak_SetParameter(1, rate, 0)
    _LIB.espeak_SetParameter(2, pitch, 0)
    _CHUNKS.clear()
    raw_text = text.encode()
    uid = c_uint(0)
    if _LIB.espeak_Synth(raw_text, len(raw_text) + 1, 0, 0, 0, 1, ctypes.byref(uid), None) != 0:
        raise SystemExit(4)
    _LIB.espeak_Synchronize()
    pcm = b"".join(_CHUNKS)
    if len(pcm) < sample_rate:
        raise SystemExit(5)
    _write(dest, pcm, sample_rate)


def _speak(voices: tuple[str, ...], pitch: int, rate: int, raw: Path, text: str) -> str:
    script = str(Path(__file__).resolve())
    for voice in voices:
        raw.unlink(missing_ok=True)
        try:
            subprocess.run(
                [sys.executable, script, "--synth", voice, str(pitch), str(rate), str(raw)],
                input=text.encode(),
                check=True,
                timeout=25,
            )
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            raw.unlink(missing_ok=True)
            continue
        if raw.is_file() and raw.stat().st_size > 4000:
            return voice
    raise RuntimeError("no speaking espeak voice in " + ", ".join(voices))


def _write(path: Path, pcm: bytes, rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm)


def build(only: set[str] | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, voices, pitch, rate, filt in CAST:
        if only and name not in only:
            continue
        raw = OUT / f".{name}.raw.wav"
        dest = OUT / f"{name}.wav"
        voice = _speak(voices, pitch, rate, raw, LINE)
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw),
            "-ac", "1", "-ar", "24000",
            "-af", filt + ",loudnorm=I=-18:TP=-1.5:LRA=11",
            str(dest),
        ]
        subprocess.run(cmd, check=True)
        raw.unlink(missing_ok=True)
        print(f"voice\t{name}\t{voice}\t{dest.stat().st_size}", flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--synth":
        spoken = sys.stdin.read() or LINE
        _synth_file(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]), spoken)
    else:
        build(set(sys.argv[1:]) or None)
