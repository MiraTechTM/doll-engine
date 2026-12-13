#!/usr/bin/env python3
"""Speak a script in the voice of a sample.

This is the record-studio path. Coqui XTTS copies the reference clip and
says the new line. The clip itself is not played back.

Stdout matches speak.py so the studio can read it:
  NOTE <text>
  SPEAK <index> <total> <label> <speaker> <text>
  BLOCK <index> <start> <end> <speaker>
  WAV <path>
  ERROR <text>
"""

import argparse
import contextlib
import hashlib
import io
import os
import re
import sys
import wave
from pathlib import Path

os.environ.setdefault("COQUI_TOS_AGREED", "1")
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np

from audio_level import TARGET_DB, match_level, place_line
from places import ASSETS, CLIENT, user_cache
from voice_text import for_voice

MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"
LANGUAGE = "en"


def note(text: str) -> None:
    print(f"NOTE\t{text}", flush=True)


def sentences_of(paragraph: str, speaker: str | None = None) -> list[str]:
    beats = []
    pieces = re.split(r"(?<=[.!?])\s+", paragraph.strip())
    for sentence in pieces:
        sentence = for_voice(sentence)
        limit = 240
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            if cut < 40:
                cut = limit
            beats.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            beats.append(sentence)
    return beats


def parse_cues(text: str):
    header = re.compile(r"^@([A-Za-z][A-Za-z0-9_-]*)\s+(\d+)\s*$")
    blocks = []
    speaker = None
    index = None
    buf: list[str] = []
    saw = False

    def flush() -> None:
        nonlocal speaker, index, buf
        if speaker is None:
            return
        beats = sentences_of("\n".join(buf), speaker)
        if beats:
            blocks.append({"speaker": speaker, "index": index, "beats": beats})
        speaker = None
        index = None
        buf = []

    for line in text.splitlines():
        match = header.match(line.strip())
        if match:
            saw = True
            flush()
            speaker = match.group(1).lower()
            index = int(match.group(2))
            continue
        if speaker is not None:
            buf.append(line)
    flush()
    if not saw:
        return None
    return blocks


def cache_dir() -> Path:
    return user_cache() / "xtts"


def timbre_dir() -> Path:
    return user_cache() / "voices"


def cache_key(voice: Path, text: str, speaker: str = "mira") -> str:
    stat = voice.stat()
    speed = 0.92 if speaker == "rfk" else (0.94 if speaker == "reaper" else 1.0)
    stamp = (
        f"{voice.resolve()}\n{stat.st_mtime_ns}\n{stat.st_size}\n{text}\n{MODEL}\n{LANGUAGE}\n"
        f"{speed}\n{speaker}\nlevel-{TARGET_DB:.0f}"
    )
    return hashlib.sha256(stamp.encode("utf-8")).hexdigest()


def write_wav(path: Path, audio: np.ndarray, rate: int) -> None:
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        width = handle.getsampwidth()
        channels = handle.getnchannels()
        frames = handle.readframes(handle.getnframes())
    if width != 2 or channels < 1:
        raise RuntimeError(f"stored speech is not 16-bit: {path}")
    pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return np.ascontiguousarray(pcm.reshape(-1)), rate


def fit_rate(audio: np.ndarray, file_rate: int, rate: int) -> np.ndarray:
    if file_rate == rate or len(audio) < 2:
        return audio
    count = max(1, int(round(len(audio) * rate / file_rate)))
    source = np.linspace(0.0, 1.0, len(audio), endpoint=False)
    target = np.linspace(0.0, 1.0, count, endpoint=False)
    return np.interp(target, source, audio).astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser(description="Speak a script in the sample's voice.")
    parser.add_argument("--text-file", type=Path, required=True)
    parser.add_argument("--wav", type=Path, required=True)
    parser.add_argument("--voice", type=Path, required=True)
    parser.add_argument("--witch", type=Path, default=None)
    parser.add_argument("--trump", type=Path, default=None)
    parser.add_argument("--tiefling", type=Path, default=None)
    parser.add_argument("--reaper", type=Path, default=None)
    parser.add_argument("--mandy", type=Path, default=None)
    parser.add_argument("--kimmel", type=Path, default=None)
    parser.add_argument("--miller", type=Path, default=None)
    parser.add_argument("--billy", type=Path, default=None)
    parser.add_argument("--elon", type=Path, default=None)
    parser.add_argument("--desi", type=Path, default=None)
    args = parser.parse_args()

    if not args.voice.is_file():
        print(f"ERROR\tMissing the reference voice: {args.voice}", flush=True)
        sys.exit(1)
    text = args.text_file.read_text(encoding="utf-8")
    blocks = parse_cues(text)
    if not blocks:
        print("ERROR\tNothing to say.", flush=True)
        sys.exit(1)
    flat = [(block, beat) for block in blocks for beat in block["beats"]]
    if not flat:
        print("ERROR\tNothing to say.", flush=True)
        sys.exit(1)

    voices = {"mira": args.voice}

    def take_voice(speaker: str, path: Path | None, label: str) -> None:
        ready = path is not None and path.is_file()
        needs = any(block["speaker"] == speaker for block in blocks)
        if ready:
            voices[speaker] = path
        elif needs:
            note(f"The {label} clip is missing. Using Mira's sample.")
            voices[speaker] = args.voice
        else:
            voices[speaker] = args.voice

    take_voice("witch", args.witch, "witch")
    take_voice("trump", args.trump, "Trump")
    take_voice("tiefling", args.tiefling, "tiefling")
    take_voice("reaper", args.reaper, "reaper")
    take_voice("mandy", args.mandy, "Mandy")
    take_voice("kimmel", args.kimmel, "Kimmel")
    take_voice("miller", args.miller, "Miller")
    take_voice("billy", args.billy, "Billy")
    take_voice("elon", args.elon, "Elon")
    take_voice("desi", args.desi, "Desi")
    bank = timbre_dir()
    for block in blocks:
        speaker = block["speaker"]
        if speaker in ("mira", "professor", "singer"):
            continue
        if speaker == "goddess":
            voices["goddess"] = voices.get("witch", args.voice)
            continue
        path = bank / f"timbre-{speaker}.wav"
        if not path.is_file():
            env = os.environ.get("DOLL_ASSETS")
            roots = [Path(env)] if env else []
            roots.extend((ASSETS, CLIENT / "assets"))
            for root in roots:
                baked = root / "voices" / f"{speaker}.wav"
                if baked.is_file() and baked.stat().st_size > 1000:
                    path = baked
                    break
        if path.is_file() and (speaker not in voices or voices[speaker] == args.voice):
            voices[speaker] = path

    store = cache_dir()
    store.mkdir(parents=True, exist_ok=True)
    plan = []
    for block, beat in flat:
        voice = voices.get(block["speaker"], args.voice)
        key = cache_key(voice, beat, block["speaker"])
        plan.append({"block": block, "beat": beat, "voice": voice, "path": store / f"{key}.wav"})

    tts = None
    rate = 24000

    def ensure() -> None:
        nonlocal tts, rate
        if tts is not None:
            return
        note("Loading the sample voice.")
        import torch
        from TTS.api import TTS

        torch.set_num_threads(4)
        with contextlib.redirect_stdout(io.StringIO()):
            tts = TTS(MODEL, gpu=False)
        synth = getattr(tts, "synthesizer", None)
        sample_rate = getattr(synth, "output_sample_rate", None) if synth is not None else None
        if sample_rate:
            rate = int(sample_rate)

    def speak_beat(item: dict, index: int, total: int) -> np.ndarray:
        cached = item["path"]
        label = "cache" if cached.is_file() else "body"
        speaker = item["block"]["speaker"]
        print(f"SPEAK\t{index}\t{total}\t{label}\t{speaker}\t{item['beat']}", flush=True)
        if cached.is_file():
            audio, file_rate = read_wav(cached)
            return fit_rate(audio, file_rate, rate)
        ensure()
        assert tts is not None
        cached.parent.mkdir(parents=True, exist_ok=True)
        speed = 0.92 if speaker == "rfk" else (0.94 if speaker == "reaper" else 1.0)
        kwargs = {
            "text": item["beat"],
            "speaker_wav": str(item["voice"]),
            "language": LANGUAGE,
            "file_path": str(cached),
        }
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                tts.tts_to_file(**kwargs, speed=speed)
            except TypeError:
                tts.tts_to_file(**kwargs)
        audio, file_rate = read_wav(cached)
        if file_rate != rate:
            audio = fit_rate(audio, file_rate, rate)
        audio = match_level(audio)
        write_wav(cached, audio, rate)
        return audio

    if any(not item["path"].is_file() for item in plan):
        ensure()
    else:
        note("Using stored speech.")
        _, rate = read_wav(plan[0]["path"])

    pieces: list[np.ndarray] = []
    total = len(plan)
    cursor_samples = 0
    spoken_index = 0
    prepared = None
    for block in blocks:
        start = cursor_samples / rate
        voice = voices.get(block["speaker"], args.voice)
        if prepared != voice:
            names = {
                "witch": "the witch",
                "trump": "Trump",
                "tiefling": "the tiefling",
                "reaper": "the reaper",
                "mandy": "Mandy",
                "kimmel": "Kimmel",
                "miller": "Miller",
                "billy": "Billy",
                "elon": "Elon",
                "desi": "Desi",
                "colbert": "Colbert",
                "meyers": "Meyers",
                "obama": "Obama",
                "aoc": "AOC",
                "bernie": "Bernie",
                "stewart": "Stewart",
                "putin": "Putin",
                "zelensky": "Zelensky",
                "fella": "Fella",
                "russian": "Russian",
                "oliver": "Oliver",
                "rfk": "RFK Jr",
            }
            who = names.get(block["speaker"], "Mira") if voice != args.voice else "Mira"
            note(f"Copying {who}'s sample.")
            prepared = voice
        block_items = [item for item in plan if item["block"] is block]
        for item in block_items:
            spoken_index += 1
            audio = speak_beat(item, spoken_index, total)
            cursor_samples = place_line(pieces, cursor_samples, audio, rate)
        print(
            f"BLOCK\t{block['index']}\t{start:.3f}\t{cursor_samples / rate:.3f}\t{block['speaker']}",
            flush=True,
        )

    out = np.concatenate(pieces) if pieces else np.zeros(rate, dtype=np.float32)
    write_wav(args.wav, out, rate)
    print(f"WAV\t{args.wav}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR\t{exc}", flush=True)
        sys.exit(1)
