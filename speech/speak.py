#!/usr/bin/env python3
"""Speak a script with a reference clip.

The engine is Chatterbox Turbo, Chatterbox Nano, Chatterbox Flash, or
Zonos3-Mini. Turbo is the default. Preview asks for Zonos3-Mini.

The studio runs this file with --serve and leaves the process up. The model
stays loaded. A different model unloads it and drops the prepared voices.
The same model is not loaded again.

Stdout is a small protocol the studio reads:
  NOTE <text>
  PREP <index> <total> <description>
  PREP done
  PACE <factor> <chars>
  SPEAK <index> <total> <label> <chars> <speaker> <text>
  BLOCK <index> <start> <end> <speaker> <chapter-wav>
  WAV <path>
  ERROR <text>

PACE is how many seconds of speech this model writes per second of compute,
against Chatterbox Turbo. Turbo and Zonos3-Mini are 1. Flash is 2. Nano is 3.
The character count is the whole page, so the studio can move Audio by the
words still to speak. PREP lines run first, one cleanup at a time, and PREP
done is printed before PACE. The Audio bar stays put until that bar is full.

A cue file is paragraphs that start with @name and a chapter index. Each
paragraph is one voice. A markdown page is the same chapters: `[@Name]` then
the words, and `[&sound seconds]` is silence. A line `&sound index` with no
words is silence for that audience cue. `&sound index seconds` is that many
seconds, not the whole file. The studio plays the wav on that window and
fades the last second. A plain script stays one voice, Mira's.

A stored line is spoken again only when its text or the reference clip changes.
The label is "cache" for a stored line and "body" for a new one. A stored clip
is the bare speech. Assembly closes the holes, so a pause the model left in
the file does not play.

Each chapter is written to its own wav as soon as that chapter is spoken.
The take is those files joined. A stored chapter is not spoken again, and it
is not written again. Editing one chapter changes that chapter's key. The
other chapter files stay on disk and are joined into the new take. A long
page is one chapter at a time, so the show is not one block of audio that
exists only when the last line finishes. BLOCK's last field is that chapter
wav, so the client can keep the matching picture segment.
"""

import argparse
import base64
import gc
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np

from audio_level import TARGET_DB, match_level, place_line
from places import ASSETS, CLIENT, user_cache
from voice_text import prepare


def note(text: str) -> None:
    print(f"NOTE\t{text}", flush=True)


def show_prep(notes: list[str]) -> None:
    """Print the preprocessor bar before any audio work. One line per rewrite."""
    seen: list[str] = []
    for item in notes:
        text = " ".join(item.split())
        if not text or text in seen:
            continue
        seen.append(text)
        if len(seen) >= 24:
            break
    if not seen:
        seen = ["Cleaned the line"]
    total = len(seen)
    gap = 0.0 if os.environ.get("DOLL_PREP_FAST") else min(0.35, max(0.05, 4.0 / total))
    for index, label in enumerate(seen, start=1):
        print(f"PREP\t{index}\t{total}\tPreprocessor {index}/{total} · {label}", flush=True)
        if gap:
            time.sleep(gap)
    print("PREP\tdone", flush=True)


def beats_from(text: str, engine: str = "plain", notes: list[str] | None = None) -> list[str]:
    chunks = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            block = block.lstrip("#").strip()
        sentences = re.split(r"(?<=[.!?])\s+", block)
        for sentence in sentences:
            sentence, found = prepare(sentence, engine)
            if notes is not None:
                notes.extend(found)
            while len(sentence) > 240:
                cut = sentence.rfind(" ", 0, 240)
                if cut < 40:
                    cut = 240
                chunks.append(sentence[:cut].strip())
                sentence = sentence[cut:].strip()
            if sentence:
                chunks.append(sentence)
    return chunks


def sentences_of(
    paragraph: str, speaker: str | None = None, engine: str = "plain", notes: list[str] | None = None
) -> list[str]:
    beats = []
    # The reference clip carries the delivery. Chopping a line into bursts
    # and speeding it pushed the pitch up and broke the voice.
    pieces = re.split(r"(?<=[.!?])\s+", paragraph.strip())
    for sentence in pieces:
        sentence, found = prepare(sentence, engine)
        if notes is not None:
            notes.extend(found)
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


# Audience cues. Seconds match page.cpp and the recordings. A known name with no extra word is silence.
SOUNDS = {
    "applause": 6.08,
    "cheers": 5.43,
    "boos": 5.38,
    "laugh": 2.38,
    "drumroll": 4.33,
    "rimshot": 1.53,
}
SOUND_ALIASES = {
    "boohs": "boos",
    "boo": "boos",
    "booing": "boos",
    "drum-roll": "drumroll",
    "drum_roll": "drumroll",
    "drums": "drumroll",
    "rim-shot": "rimshot",
    "rim_shot": "rimshot",
    "laughter": "laugh",
    "laughs": "laugh",
    "cheer": "cheers",
    "clap": "applause",
    "clapping": "applause",
}


def sound_name(raw: str) -> str | None:
    name = (raw or "").strip().lower().replace(" ", "")
    name = SOUND_ALIASES.get(name, name)
    return name if name in SOUNDS else None


def parse_cues(text: str, engine: str = "plain", notes: list[str] | None = None):
    """Paragraphs headed by `@name index`.

    None when the file is a plain script. `&sound index` is silence for the
    whole clip. `&sound index seconds` is silence for that many seconds.
    An older `&name index tune` line is spoken, not sung.
    """
    header = re.compile(
        r"^@([A-Za-z][A-Za-z0-9_-]*)(?:\s+&([A-Za-z][A-Za-z0-9_-]*))?\s+(\d+)\s*$"
    )
    old_header = re.compile(
        r"^&([A-Za-z][A-Za-z0-9_-]*)\s+(\d+)(?:\s+([A-Za-z][A-Za-z0-9_-]*))?(?:\s+([0-9]+(?:\.[0-9]+)?))?\s*$"
    )
    blocks = []
    speaker = None
    index = None
    buf: list[str] = []
    saw = False

    def flush() -> None:
        nonlocal speaker, index, buf
        if speaker is None:
            return
        beats = sentences_of("\n".join(buf), speaker, engine, notes)
        if beats:
            blocks.append(
                {
                    "speaker": speaker,
                    "index": index,
                    "beats": beats,
                    "gap": 0,
                }
            )
        speaker = None
        index = None
        buf = []

    for line in text.splitlines():
        stripped = line.strip()
        match = header.match(stripped)
        old = old_header.match(stripped)
        if match or old:
            saw = True
            flush()
            if match:
                speaker = match.group(1).lower()
                index = int(match.group(3))
            else:
                name = old.group(1).lower()
                index = int(old.group(2))
                sound = sound_name(name) if old.group(3) is None else None
                if sound:
                    # A number is that many seconds. No number is the whole file.
                    held = old.group(4)
                    gap = SOUNDS[sound] if held is None else max(0.05, float(held))
                    blocks.append(
                        {
                            "speaker": "",
                            "index": index,
                            "beats": [],
                            "gap": gap,
                            "sound": sound,
                        }
                    )
                    speaker = None
                    index = None
                    buf = []
                    continue
                speaker = name
            buf = []
            continue
        if speaker is not None:
            buf.append(line)
    flush()
    if not saw:
        return None
    return blocks


def parse_page(text: str, engine: str = "plain", notes: list[str] | None = None):
    """Markdown chapters. `[@Name]` speaks. `[&sound 2.5]` is silence.

    None when the file is not a page, so a plain script stays one voice.
    """
    who_re = re.compile(r"^\[@([A-Za-z][A-Za-z0-9_-]*)\]\s*")
    sound_re = re.compile(
        r"^\[&([A-Za-z][A-Za-z0-9_-]*)(?:\s+([0-9]+(?:\.[0-9]+)?))?\]\s*$"
    )
    blocks = []
    index = 0
    saw = False
    for raw in re.split(r"\n\s*\n", text):
        body = raw.strip()
        if not body or body.startswith("#"):
            continue
        sound = sound_re.match(body)
        if sound:
            name = sound_name(sound.group(1))
            if name is None:
                continue
            saw = True
            held = sound.group(2)
            gap = SOUNDS[name] if held is None else max(0.05, float(held))
            blocks.append(
                {
                    "speaker": "",
                    "index": index,
                    "beats": [],
                    "gap": gap,
                    "sound": name,
                }
            )
            index += 1
            continue
        who = who_re.match(body)
        if not who:
            continue
        saw = True
        speaker = who.group(1).lower()
        said = body[who.end() :].strip()
        beats = sentences_of(said, speaker, engine, notes)
        if not beats:
            continue
        blocks.append(
            {
                "speaker": speaker,
                "index": index,
                "beats": beats,
                "gap": 0,
            }
        )
        index += 1
    if not saw:
        return None
    return blocks


def cache_dir() -> Path:
    return user_cache() / "speech"


def timbre_dir() -> Path:
    return user_cache() / "voices"


def asset_clip(speaker: str) -> Path | None:
    """A generated timbre that lives with the dolls, before the voice bank copies it."""
    roots: list[Path] = []
    env = os.environ.get("DOLL_ASSETS")
    if env:
        roots.append(Path(env))
    roots.append(ASSETS)
    roots.append(CLIENT / "assets")
    for root in roots:
        path = root / "voices" / f"{speaker}.wav"
        if path.is_file() and path.stat().st_size > 1000:
            return path
    return None


def voice_style(speaker: str) -> tuple[float, float, int, float]:
    if speaker == "rfk":
        # Low and narrow. The rasp is in the clip. Do not smooth it out here.
        return 0.45, 0.82, 30, 1.02
    if speaker == "si":
        # John DiMaggio as Bender. Stay on the clip. A loose, fast read
        # was the Klatt synth, and it does not sound like him.
        return 0.62, 0.90, 50, 1.04
    if speaker == "reaper":
        return 0.72, 0.92, 100, 1.1
    return 0.65, 0.9, 80, 1.2


def delivery_rate(speaker: str) -> float:
    if speaker == "rfk":
        return 0.92
    if speaker == "si":
        return 1.0
    if speaker == "god":
        return 0.92
    return 1.0


def at_pace(audio: np.ndarray, pace: float) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < 8 or abs(pace - 1.0) < 0.02:
        return audio
    count = max(1, int(round(audio.size / float(pace))))
    src_x = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    dst_x = np.linspace(0.0, 1.0, count, endpoint=False)
    return np.interp(dst_x, src_x, audio).astype(np.float32)


def pace_of(engine: str) -> int:
    """Seconds of speech per second of compute, against Turbo."""
    if engine == "nano":
        return 3
    if engine == "flash":
        return 2
    return 1


def cache_key(voice: Path, text: str, speaker: str = "mira", engine: str = "turbo") -> str:
    stat = voice.stat()
    head = f"{voice.resolve()}\n{stat.st_mtime_ns}\n{stat.st_size}\n{text}"
    # The level is part of the stamp, so a stored line is spoken again when it changes.
    level = f"level-{TARGET_DB:.0f}"
    if engine == "turbo":
        temp, top_p, top_k, rep = voice_style(speaker)
        pace = delivery_rate(speaker)
        stamp = f"{head}\n{temp}\n{top_p}\n{top_k}\n{rep}\n{pace}\n{speaker}\n{level}"
    elif engine == "nano":
        temp, top_p, top_k, rep = voice_style(speaker)
        stamp = f"{head}\n{speaker}\nnano\n{temp}\n{top_p}\n{top_k}\n{rep}\n{level}"
    elif engine == "flash":
        # cfg stays off on CPU. A line from the doubled batch is spoken again.
        stamp = f"{head}\n{speaker}\nflash\ncfg0\n{level}"
    else:
        stamp = f"{head}\n{speaker}\n{engine}\nloud-18\n{level}"
    return hashlib.sha256(stamp.encode("utf-8")).hexdigest()


def song_cache_key(tune: str, text: str, voice: Path | None = None, engine: str = "turbo") -> str:
    kind = (tune or "ballad").strip().lower() or "ballad"
    # The engine is the voice. A Turbo take and a Zonos take do not share a file.
    stamp = f"sing-score-6\n{engine}\n{kind}\n{text}\n24000\nlevel-{TARGET_DB:.0f}\nclean-pitch"
    if voice is not None and voice.is_file():
        stat = voice.stat()
        stamp += f"\n{voice.resolve()}\n{stat.st_mtime_ns}\n{stat.st_size}"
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


def as_audio(spoken) -> np.ndarray:
    if hasattr(spoken, "detach"):
        spoken = spoken.squeeze().detach().float().cpu().numpy()
    return np.ascontiguousarray(np.asarray(spoken, dtype=np.float32).reshape(-1))


def install_gpt2_small() -> None:
    import chatterbox.models.t3.llama_configs as configs

    if "GPT2_small" in configs.LLAMA_CONFIGS:
        return
    small = dict(configs.GPT2_MEDIUM_CONFIG)
    small["n_embd"] = 768
    small["hidden_size"] = 768
    small["n_head"] = 12
    small["n_layer"] = 12
    configs.LLAMA_CONFIGS["GPT2_small"] = small


def load_nano():
    """Chatterbox Nano on the installed Turbo package. Nano is the 110M GPT-2."""
    install_gpt2_small()
    import torch
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file
    from transformers import AutoTokenizer

    from chatterbox.models.s3gen import S3Gen
    from chatterbox.models.t3 import T3
    from chatterbox.models.t3.modules.t3_config import T3Config
    from chatterbox.models.voice_encoder import VoiceEncoder
    from chatterbox.tts_turbo import ChatterboxTurboTTS, Conditionals

    local = Path(
        snapshot_download(
            repo_id="ResembleAI/chatterbox-nano",
            allow_patterns=["*.safetensors", "*.json", "*.txt", "*.pt", "*.model"],
        )
    )
    device = "cpu"
    ve = VoiceEncoder()
    ve.load_state_dict(load_file(local / "ve.safetensors"))
    ve.to(device).eval()

    hp = T3Config(text_tokens_dict_size=50276)
    hp.llama_config_name = "GPT2_small"
    hp.speech_tokens_dict_size = 6563
    hp.input_pos_emb = None
    hp.speech_cond_prompt_len = 375
    hp.use_perceiver_resampler = False
    hp.emotion_adv = False
    t3 = T3(hp)
    state = load_file(local / "t3_nano_v1.safetensors")
    if "model" in state:
        state = state["model"][0]
    t3.load_state_dict(state)
    del t3.tfmr.wte
    t3.to(device).eval()

    s3gen = S3Gen(meanflow=True)
    s3gen.load_state_dict(load_file(local / "s3gen_meanflow.safetensors"), strict=True)
    s3gen.to(device).eval()

    tokenizer = AutoTokenizer.from_pretrained(local)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    conds = None
    builtin = local / "conds.pt"
    if builtin.exists():
        conds = Conditionals.load(builtin, map_location=torch.device("cpu")).to(device)
    return ChatterboxTurboTTS(t3, s3gen, ve, tokenizer, device, conds=conds)


def load_flash():
    import torch
    from chatterbox_flash import ChatterboxFlashTTS

    return ChatterboxFlashTTS.from_pretrained(device="cpu", dtype=torch.float32)


def zonos_paths() -> tuple[Path, Path]:
    root = CLIENT / ".tools" / "ZONOS3-Mini" / "servers" / "ggml"
    cli = Path(os.environ.get("DOLL_ZONOS") or (root / "build" / "zonos3-cli"))
    model = Path(os.environ.get("DOLL_ZONOS_MODEL") or (root / "gguf" / "backbone-ptq.gguf"))
    return cli, model


def zonos_problem() -> str | None:
    cli, model = zonos_paths()
    if not cli.is_file():
        return "Zonos3-Mini is not installed."
    missing = [
        path.name
        for path in (model, model.parent / "zac-keep2.gguf", model.parent / "spk-encoder.gguf")
        if not path.is_file()
    ]
    if missing:
        return "Zonos3-Mini is missing " + ", ".join(missing) + "."
    return None


LOAD_LABELS = {
    "turbo": "Loading Chatterbox Turbo.",
    "nano": "Loading Chatterbox Nano.",
    "flash": "Loading Chatterbox Flash.",
    "zonos": "Loading Zonos3-Mini.",
}
SERVING = False


def file_stamp(path: Path) -> tuple:
    if not path.is_file():
        return (str(path), 0, 0)
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def model_ident(engine: str) -> tuple:
    """What 'the model' is. A new file, or a new engine name, is a new model."""
    if engine != "zonos":
        return ("chatterbox", engine)
    cli, model = zonos_paths()
    files = (
        cli,
        model,
        model.parent / "zac-keep2.gguf",
        model.parent / "spk-encoder.gguf",
    )
    return ("zonos", tuple(file_stamp(path) for path in files))


def voice_stamp(path: Path) -> tuple:
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def hold_bin() -> Path | None:
    env = os.environ.get("DOLL_ZONOS_HOLD")
    if env:
        path = Path(env)
        return path if path.is_file() else None
    cli, _model = zonos_paths()
    path = cli.with_name("zonos3-hold")
    return path if path.is_file() else None


class ZonosSession:
    """The local Zonos process. One backbone, and the speaker vectors it made.

    Stopping the process is the unload. The vectors go with it.
    """

    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.ident: tuple | None = None
        self.inline = False
        self.err: list[str] = []
        self._lock = threading.Lock()

    def hot(self, ident: tuple) -> bool:
        if self.ident != ident:
            return False
        if self.inline:
            return True
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        self.ident = None
        self.inline = False
        self.err = []
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin:
                proc.stdin.write("QUIT\n")
                proc.stdin.flush()
        except Exception:
            pass
        try:
            proc.wait(timeout=2)
        except Exception:
            proc.kill()
            try:
                proc.wait(timeout=2)
            except Exception:
                pass

    def _drain(self, proc: subprocess.Popen) -> None:
        if not proc.stderr:
            return
        for line in proc.stderr:
            self.err.append(line.rstrip())
            if len(self.err) > 30:
                del self.err[:-30]

    def start(self, ident: tuple) -> None:
        if self.hot(ident):
            return
        self.stop()
        binary = hold_bin()
        if binary is None:
            # The one-shot CLI still speaks. It loads the GGUF on every line.
            self.inline = True
            self.ident = ident
            return
        _cli, model = zonos_paths()
        proc = subprocess.Popen(
            [str(binary), str(model), "--cpu"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        threading.Thread(target=self._drain, args=(proc,), daemon=True).start()
        ready = proc.stdout.readline() if proc.stdout else ""
        if ready.strip() != "READY":
            tail = " ".join(self.err[-4:]) or "Zonos3-Mini did not start."
            self.proc = proc
            self.stop()
            raise RuntimeError(tail)
        self.proc = proc
        self.ident = ident
        self.inline = False

    def _ask(self, line: str) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None or not proc.stdin or not proc.stdout:
            raise RuntimeError("Zonos3-Mini is not running.")
        proc.stdin.write(line + "\n")
        proc.stdin.flush()
        reply = proc.stdout.readline()
        if not reply:
            tail = " ".join(self.err[-4:]) or "Zonos3-Mini stopped."
            self.stop()
            raise RuntimeError(tail)
        reply = reply.strip()
        if reply == "OK":
            return
        if reply.startswith("ERR"):
            raise RuntimeError(reply[3:].strip() or "Zonos3-Mini failed.")
        raise RuntimeError(reply or "Zonos3-Mini failed.")

    def say(
        self,
        text: str,
        voice: Path,
        dest: Path,
        headroom_db: float | None,
        max_frames: int | None,
    ) -> None:
        if self.inline or self.proc is None:
            _say_cli(text, voice, dest, headroom_db, max_frames)
            return
        emb = embedding_for(voice)
        saving = not (emb.is_file() and emb.stat().st_size > 0)
        with self._lock:
            if saving:
                self._ask(f"CLONE\t{voice}\t{emb}")
            else:
                self._ask(f"EMB\t{emb}")
            loud = "-18"
            head = "-" if headroom_db is None else str(headroom_db)
            frames = "450" if max_frames is None else str(int(max_frames))
            token = base64.b64encode(text.encode("utf-8")).decode("ascii")
            clone = str(voice) if saving else "-"
            save = str(emb) if saving else "-"
            emb_arg = "-" if saving else str(emb)
            self._ask(
                f"SAY\t1\t{frames}\t{loud}\t{head}\t{dest}\t{emb_arg}\t{clone}\t{save}\t{token}"
            )


class LocalVoice:
    """The loaded speech model and the voices prepared for it.

    A new model unloads both. The same model keeps both.
    """

    def __init__(self) -> None:
        self.engine: str | None = None
        self.ident: tuple | None = None
        self.model = None
        self.rate = 24000
        self.voices: dict[tuple, object] = {}
        self.bound: tuple | None = None
        self.loads = 0
        self.threads = 4
        self.session = ZonosSession()
        self.loader = None

    def same(self, engine: str) -> bool:
        if self.ident is None or self.ident != model_ident(engine):
            return False
        if engine == "zonos":
            return self.session.hot(self.ident)
        return self.model is not None

    def unload(self) -> None:
        # The prepared voices belong to this model. They are not reused.
        self.session.stop()
        self.model = None
        self.voices.clear()
        self.bound = None
        self.engine = None
        self.ident = None
        self.rate = 24000
        gc.collect()

    def _load(self, engine: str):
        if self.loader is not None:
            return self.loader(engine)
        import torch

        self.threads = int(os.environ.get("OMP_NUM_THREADS", str(self.threads)))
        torch.set_num_threads(int(self.threads))
        if engine == "nano":
            model = load_nano()
        elif engine == "flash":
            model = load_flash()
        else:
            from chatterbox.tts_turbo import ChatterboxTurboTTS

            model = ChatterboxTurboTTS.from_pretrained(device="cpu")
        return model, int(model.sr)

    def activate(self, engine: str) -> str:
        ident = model_ident(engine)
        if self.same(engine):
            return "kept"
        if self.ident is not None:
            note("Unloading the voice model.")
            self.unload()
        note(LOAD_LABELS[engine])
        if engine == "zonos":
            problem = zonos_problem()
            if problem:
                raise RuntimeError(problem)
            self.session.start(ident)
        else:
            self.model, self.rate = self._load(engine)
        self.engine = engine
        self.ident = ident
        self.loads += 1
        if SERVING:
            print(f"HELD\t{engine}", flush=True)
        return "loaded"

    def bind(self, voice: Path) -> None:
        if self.model is None:
            return
        key = voice_stamp(voice)
        conds = self.voices.get(key)
        if conds is None:
            self.model.prepare_conditionals(str(voice))
            conds = self.model.conds
            self.voices[key] = conds
        else:
            self.model.conds = conds
        self.bound = key


HELD = LocalVoice()


def _say_cli(
    text: str,
    voice: Path,
    dest: Path,
    headroom_db: float | None,
    max_frames: int | None,
) -> None:
    cli, model = zonos_paths()
    emb = embedding_for(voice)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(cli), str(model), "--cpu", "--tts", text, str(dest), "--seed", "1", "--loudness", "-18"]
    if headroom_db is not None:
        cmd += ["--headroom-db", str(headroom_db)]
    if max_frames is not None:
        cmd += ["--max", str(int(max_frames))]
    saving = not (emb.is_file() and emb.stat().st_size > 0)
    if saving:
        cmd += ["--clone", str(voice), "--save-speaker-embedding", str(emb)]
    else:
        cmd += ["--speaker-embedding", str(emb)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dest.is_file():
        dest.unlink(missing_ok=True)
        if saving:
            emb.unlink(missing_ok=True)
        err = (proc.stderr or proc.stdout or "zonos3-cli failed").strip().splitlines()
        tail = " ".join(err[-4:]) if err else "zonos3-cli failed"
        raise RuntimeError(tail)


def embedding_for(voice: Path) -> Path:
    stat = voice.stat()
    stamp = f"{voice.resolve()}\n{stat.st_mtime_ns}\n{stat.st_size}\nzonos3-mini"
    key = hashlib.sha256(stamp.encode("utf-8")).hexdigest()
    path = cache_dir() / "zonos-emb" / f"{key}.npy"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def speak_zonos(
    text: str,
    voice: Path,
    dest: Path,
    headroom_db: float | None = None,
    max_frames: int | None = None,
) -> tuple[np.ndarray, int]:
    """Speak one line. The resident Zonos process is used when it is already up."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        session = HELD.session
        if session.hot(model_ident("zonos")) and not session.inline:
            session.say(text, voice, dest, headroom_db, max_frames)
        else:
            _say_cli(text, voice, dest, headroom_db, max_frames)
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    if not dest.is_file():
        dest.unlink(missing_ok=True)
        raise RuntimeError("zonos3-cli failed")
    return read_wav(dest)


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


def speech_token_cap(text: str) -> int:
    """Stop a line that never emits the end token.

    Turbo's default budget is 1000 speech tokens, about forty seconds, and
    each step concatenates the tokens so far. A short line that misses the
    stop walks that whole budget and the step time climbs. The show is
    chapters, so one sentence does not get the whole budget.
    """
    return max(96, min(1000, len(text) * 4))


def bound_turbo(model, text: str, **kwargs):
    """generate() with the line's token cap. Other engines pass through."""
    cap = speech_token_cap(text)
    t3 = getattr(model, "t3", None)
    original = getattr(t3, "inference_turbo", None) if t3 is not None else None
    if original is None:
        return model.generate(text, **kwargs)

    def limited(*args, **kw):
        if len(args) >= 7:
            args = list(args)
            args[6] = min(int(args[6]), cap)
        else:
            kw["max_gen_len"] = min(int(kw.get("max_gen_len", cap)), cap)
        return original(*args, **kw)

    t3.inference_turbo = limited
    try:
        return model.generate(text, **kwargs)
    finally:
        t3.inference_turbo = original


def release_speech() -> None:
    """Drop line tensors before the next chapter. The model stays loaded."""
    gc.collect()


def wav_span(path: Path) -> tuple[int, int]:
    with wave.open(str(path), "rb") as handle:
        return handle.getframerate(), handle.getnframes()


def chapter_dir() -> Path:
    path = cache_dir() / "chapters"
    path.mkdir(parents=True, exist_ok=True)
    return path


def chapter_key(engine: str, speaker: str, gap: float, sound: str, beat_keys: list[str]) -> str:
    stamp = "\n".join(
        ["chapter-1", engine, speaker, f"{gap:.3f}", sound, *beat_keys]
    )
    return hashlib.sha256(stamp.encode("utf-8")).hexdigest()


def chapter_file_ok(path: Path) -> tuple[bool, int, int]:
    if not path.is_file():
        return False, 0, 0
    try:
        if path.stat().st_size <= 44:
            return False, 0, 0
        rate, frames = wav_span(path)
    except (OSError, wave.Error):
        return False, 0, 0
    if rate <= 0 or frames <= 0:
        return False, 0, 0
    return True, rate, frames


class TakeWav:
    """A wav written one chapter at a time. The show is not held in memory."""

    def __init__(self, path: Path, rate: int) -> None:
        self.path = path
        self.rate = rate
        self.frames = 0
        self.closed = False
        self.tmp = path.with_suffix(path.suffix + ".part")
        self.tmp.parent.mkdir(parents=True, exist_ok=True)
        self.fh = self.tmp.open("wb")
        self.fh.write(b"\0" * 44)

    def append(self, audio: np.ndarray) -> None:
        pcm = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
        self.fh.write((pcm * 32767.0).astype(np.int16).tobytes())
        self.frames += int(pcm.size)

    def abort(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.fh.close()
        self.tmp.unlink(missing_ok=True)

    def close(self) -> None:
        if self.closed:
            return
        import struct

        data_bytes = self.frames * 2
        header = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF",
            36 + data_bytes,
            b"WAVE",
            b"fmt ",
            16,
            1,
            1,
            self.rate,
            self.rate * 2,
            2,
            16,
            b"data",
            data_bytes,
        )
        self.fh.seek(0)
        self.fh.write(header)
        self.fh.close()
        self.closed = True
        os.replace(self.tmp, self.path)


def merge_chapters(paths: list[Path], dest: Path, rate: int) -> None:
    sink = TakeWav(dest, rate)
    try:
        for path in paths:
            audio, file_rate = read_wav(path)
            if file_rate != rate:
                audio = fit_rate(audio, file_rate, rate)
            sink.append(audio)
            del audio
        sink.close()
    except Exception:
        sink.abort()
        raise


def fit_rate(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if src == dst or audio.size == 0 or src <= 0 or dst <= 0:
        return audio
    count = max(1, int(round(audio.size * float(dst) / float(src))))
    if count == audio.size and src == dst:
        return audio
    src_x = np.linspace(0.0, 1.0, audio.size, endpoint=False)
    dst_x = np.linspace(0.0, 1.0, count, endpoint=False)
    return np.interp(dst_x, src_x, audio).astype(np.float32)


def speak_script(args: argparse.Namespace) -> int:
    fresh = set()
    for bit in args.fresh.split(","):
        bit = bit.strip()
        if bit.lstrip("-").isdigit():
            fresh.add(int(bit))

    if not args.voice.is_file():
        print(f"ERROR\tMissing the reference voice: {args.voice}", flush=True)
        return 1
    text = args.text_file.read_text(encoding="utf-8")
    prep_notes: list[str] = []
    blocks = parse_cues(text, args.engine, prep_notes)
    if blocks is None:
        blocks = parse_page(text, args.engine, prep_notes)
    if blocks is None:
        beats = beats_from(text, args.engine, prep_notes)
        blocks = [{"speaker": "mira", "index": -1, "beats": beats, "gap": 0}] if beats else []
        timed = False
    else:
        timed = True
    flat = [(block, beat) for block in blocks for beat in block["beats"]]
    gaps = [block for block in blocks if float(block.get("gap") or 0) > 0]
    if not flat and not gaps:
        print("ERROR\tNothing to say.", flush=True)
        return 1

    voices = {"mira": args.voice}

    def take_voice(speaker: str, path: Path | None, label: str) -> None:
        ready = path is not None and path.is_file()
        needs = any(block["speaker"] == speaker for block in blocks)
        if ready:
            voices[speaker] = path
        elif needs:
            note(f"The {label} clip is missing. Using Mira's voice.")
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
        if not speaker or speaker in ("mira", "professor", "singer"):
            continue
        if speaker == "goddess":
            voices["goddess"] = voices.get("witch", args.voice)
            continue
        path = bank / f"timbre-{speaker}.wav"
        if not path.is_file():
            baked = asset_clip(speaker)
            if baked is not None:
                path = baked
        if path.is_file() and (speaker not in voices or voices[speaker] == args.voice):
            voices[speaker] = path

    store = cache_dir()
    store.mkdir(parents=True, exist_ok=True)
    plan = []
    for block, beat in flat:
        voice = voices.get(block["speaker"], args.voice)
        key = cache_key(voice, beat, block["speaker"], args.engine)
        plan.append(
            {
                "block": block,
                "beat": beat,
                "voice": voice,
                "path": store / f"{key}.wav",
            }
        )
    speech_items = plan
    chapters: list[dict] = []
    for block in blocks:
        items = [item for item in plan if item["block"] is block]
        beat_ids = [item["path"].stem for item in items]
        gap = float(block.get("gap") or 0)
        key = chapter_key(
            args.engine,
            block.get("speaker") or "",
            gap,
            str(block.get("sound") or ""),
            beat_ids,
        )
        chapters.append(
            {
                "block": block,
                "items": items,
                "path": chapter_dir() / f"{key}.wav",
                "gap": gap,
                "again": block["index"] in fresh,
            }
        )

    stored_rate = 0
    for chapter in chapters:
        if chapter["again"]:
            continue
        ok, file_rate, _frames = chapter_file_ok(chapter["path"])
        if ok:
            stored_rate = file_rate
            break

    def needs_chapter(chapter: dict) -> bool:
        if chapter["again"]:
            return True
        ok, file_rate, _frames = chapter_file_ok(chapter["path"])
        if not ok:
            return True
        return bool(stored_rate) and file_rate != stored_rate

    def needs_render(item: dict) -> bool:
        return item["block"]["index"] in fresh or not item["path"].is_file()

    speech_missing = [
        item
        for chapter in chapters
        if needs_chapter(chapter)
        for item in chapter["items"]
        if needs_render(item)
    ]
    pace = pace_of(args.engine) if speech_items else 1
    # The preprocessor bar finishes before PACE, so Audio does not move during cleanup.
    show_prep(prep_notes)
    print(f"PACE\t{pace}\t{sum(len(item['beat']) for item in plan)}", flush=True)

    model = HELD.model
    prepared = None
    rate = 24000
    engine = args.engine
    HELD.threads = int(os.environ.get("OMP_NUM_THREADS", str(HELD.threads)))
    if HELD.model is not None:
        import torch

        torch.set_num_threads(int(HELD.threads))
    # The page can be stored and still use a different model than the one in
    # memory. Drop that model, and the voices prepared for it, before the load.
    if HELD.ident is not None and not HELD.same(engine):
        note("Unloading the voice model.")
        HELD.unload()
        if SERVING:
            print("HELD\t", flush=True)

    def ensure(voice: Path) -> None:
        nonlocal model, prepared, rate
        if engine == "zonos":
            HELD.activate("zonos")
            if speech_items and rate != 44100:
                rate = 44100
        else:
            HELD.activate(engine)
            model = HELD.model
            rate = int(HELD.model.sr)
        key = voice_stamp(voice)
        if prepared == key:
            return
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
        who = "Mira"
        for speaker, label in names.items():
            if voice == voices.get(speaker) and voice != args.voice:
                who = label
                break
        note(f"Using {who}.")
        if engine != "zonos":
            HELD.bind(voice)
            model = HELD.model
        prepared = key

    if speech_missing and engine == "zonos":
        HELD.activate("zonos")
        rate = 44100
    elif speech_missing:
        ensure(speech_missing[0]["voice"])
    elif stored_rate:
        rate = stored_rate
        note("Using stored chapters.")
    elif speech_items and speech_items[0]["path"].is_file():
        note("Using stored speech.")
        _, rate = read_wav(speech_items[0]["path"])
    else:
        rate = 24000

    def speak_beat(item: dict, index: int, total: int) -> np.ndarray:
        cached = item["path"]
        again = item["block"]["index"] in fresh
        label = "body" if again or not cached.is_file() else "cache"
        speaker = item["block"]["speaker"]
        print(
            f"SPEAK\t{index}\t{total}\t{label}\t{len(item['beat'])}\t{speaker}\t{item['beat']}",
            flush=True,
        )
        if cached.is_file() and not again:
            audio, file_rate = read_wav(cached)
            if file_rate != rate:
                raise RuntimeError("stored speech rate does not match")
            return audio
        ensure(item["voice"])
        if engine == "zonos":
            audio, file_rate = speak_zonos(item["beat"], item["voice"], cached)
            if file_rate != rate:
                raise RuntimeError("stored speech rate does not match")
            audio = match_level(audio)
            write_wav(cached, audio, rate)
            return audio
        temp, top_p, top_k, rep = voice_style(speaker)
        if engine == "flash":
            # A positive cfg_scale doubles the forward batch. On CPU that spends
            # the speed Flash is for, so the guide stays off.
            spoken = model.generate(
                item["beat"],
                backend="torch",
                use_cuda_graph=False,
                temperature=temp,
                cfg_scale=0.0,
            )
        else:
            spoken = bound_turbo(
                model,
                item["beat"],
                temperature=temp,
                top_p=top_p,
                top_k=top_k,
                repetition_penalty=rep,
            )
        audio = match_level(at_pace(as_audio(spoken), delivery_rate(speaker)))
        del spoken
        write_wav(cached, audio, rate)
        return audio

    total = len(plan)
    spoken_index = 0
    cursor_frames = 0
    order: list[Path] = []
    for chapter in chapters:
        block = chapter["block"]
        path = chapter["path"]
        ok, file_rate, frames = chapter_file_ok(path)
        stale = chapter["again"] or not ok or file_rate != rate
        if stale:
            if chapter["gap"] > 0 and not chapter["items"]:
                # Raw zeros. place_line would close this gap, and the cue would vanish.
                count = max(1, int(round(chapter["gap"] * rate)))
                write_wav(path, np.zeros(count, dtype=np.float32), rate)
            else:
                pieces: list[np.ndarray] = []
                built = 0
                for item in chapter["items"]:
                    spoken_index += 1
                    audio = speak_beat(item, spoken_index, total)
                    # The model file can hold a long quiet tail. Close it here, not in the cache.
                    built = place_line(pieces, built, audio, rate)
                    del audio
                chapter_audio = (
                    np.concatenate(pieces) if pieces else np.zeros(max(1, rate // 25), dtype=np.float32)
                )
                write_wav(path, chapter_audio, rate)
                del pieces, chapter_audio
                release_speech()
            ok, file_rate, frames = chapter_file_ok(path)
            if not ok or file_rate != rate:
                raise RuntimeError(f"chapter audio was not stored: {path}")
        else:
            for item in chapter["items"]:
                spoken_index += 1
                print(
                    f"SPEAK\t{spoken_index}\t{total}\tcache\t{len(item['beat'])}\t{block.get('speaker') or ''}\t{item['beat']}",
                    flush=True,
                )
        order.append(path)
        start = cursor_frames / rate
        cursor_frames += frames
        # "-" keeps the last field from being trimmed when the path is absent.
        # The path is the chapter wav. The client keys that chapter's picture
        # segment on this file, so an edit of another chapter leaves it alone.
        who = block.get("speaker") or "-"
        print(
            f"BLOCK\t{block['index']}\t{start:.3f}\t{cursor_frames / rate:.3f}\t{who}\t{path.resolve()}",
            flush=True,
        )

    if order:
        merge_chapters(order, args.wav, rate)
    else:
        write_wav(args.wav, np.zeros(rate, dtype=np.float32), rate)
    print(f"WAV\t{args.wav}", flush=True)
    return 0


def apply_job_env(job: dict) -> None:
    if job.get("zonos"):
        os.environ["DOLL_ZONOS"] = str(job["zonos"])
    if job.get("zonos_model"):
        os.environ["DOLL_ZONOS_MODEL"] = str(job["zonos_model"])
    threads = int(job.get("threads") or os.environ.get("OMP_NUM_THREADS") or 4)
    os.environ["OMP_NUM_THREADS"] = str(threads)
    os.environ["MKL_NUM_THREADS"] = str(threads)
    os.environ["OPENBLAS_NUM_THREADS"] = str(threads)
    HELD.threads = threads


def namespace_from(job: dict) -> argparse.Namespace:
    def as_path(key: str) -> Path | None:
        value = job.get(key)
        return Path(value) if value else None

    return argparse.Namespace(
        engine=job.get("engine") or "turbo",
        text_file=Path(job["text_file"]),
        wav=Path(job["wav"]),
        voice=Path(job["voice"]),
        witch=as_path("witch"),
        trump=as_path("trump"),
        tiefling=as_path("tiefling"),
        reaper=as_path("reaper"),
        mandy=as_path("mandy"),
        kimmel=as_path("kimmel"),
        miller=as_path("miller"),
        billy=as_path("billy"),
        elon=as_path("elon"),
        desi=as_path("desi"),
        fresh=str(job.get("fresh") or ""),
    )


def serve() -> None:
    """Read jobs from stdin. The process, and the model, stay up."""
    global SERVING
    SERVING = True
    print("READY", flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        code = 1
        try:
            job = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"ERROR\t{exc}", flush=True)
            print("END\t1", flush=True)
            continue
        cmd = job.get("cmd") or "speak"
        try:
            apply_job_env(job)
            if cmd == "quit":
                HELD.unload()
                return
            if cmd == "model":
                engine = job.get("engine") or "turbo"
                if HELD.ident is not None and not HELD.same(engine):
                    HELD.unload()
                print(f"HELD\t{HELD.engine or ''}", flush=True)
                continue
            if cmd != "speak":
                print("ERROR\tUnknown voice command.", flush=True)
                print("END\t1", flush=True)
                continue
            code = speak_script(namespace_from(job))
        except Exception as exc:
            print(f"ERROR\t{exc}", flush=True)
            code = 1
        print(f"END\t{code}", flush=True)
    HELD.unload()


def check_chapters() -> None:
    """A chapter wav is the unit. The take is those files joined, and a second pass reuses them."""
    assert speech_token_cap("Hi.") == 96
    assert speech_token_cap("x" * 100) == 400
    assert speech_token_cap("x" * 500) == 1000
    same = chapter_key("turbo", "mira", 0.0, "", ["aaa"])
    assert same == chapter_key("turbo", "mira", 0.0, "", ["aaa"])
    assert same != chapter_key("turbo", "mira", 0.0, "", ["bbb"])
    page = "[@Mira] Hello.\n\n[&applause 1.25]\n\n[@Witch] There.\n"
    blocks = parse_page(page, "turbo", [])
    assert blocks is not None and len(blocks) == 3, blocks
    assert blocks[0]["speaker"] == "mira" and blocks[0]["index"] == 0 and blocks[0]["beats"]
    assert blocks[1]["gap"] == 1.25 and blocks[1]["beats"] == [] and blocks[1]["sound"] == "applause"
    assert blocks[2]["speaker"] == "witch" and blocks[2]["index"] == 2
    assert parse_page("Hello there.", "turbo", []) is None
    assert parse_cues("@mira 0\nHello.\n", "turbo", []) is not None
    root = Path(os.environ.get("TMPDIR") or "/tmp") / "doll-chapter-check"
    root.mkdir(parents=True, exist_ok=True)
    rate = 8000
    one = root / "a.wav"
    two = root / "b.wav"
    dest = root / "out.wav"
    write_wav(one, np.full(rate, 0.2, dtype=np.float32), rate)
    write_wav(two, np.zeros(rate // 2, dtype=np.float32), rate)
    merge_chapters([one, two], dest, rate)
    audio, got = read_wav(dest)
    assert got == rate and audio.size == rate + rate // 2, (got, audio.size)
    assert abs(float(audio[0]) - 0.2) < 0.02
    assert abs(float(audio[-1])) < 0.02
    merge_chapters([one, two], dest, rate)
    again, _got = read_wav(dest)
    assert again.size == audio.size
    # A show longer than one buffer still joins from the chapter files.
    long = root / "long.wav"
    parts = []
    for index in range(8):
        part = root / f"p{index}.wav"
        write_wav(part, np.full(rate * 30, 0.05, dtype=np.float32), rate)
        parts.append(part)
    merge_chapters(parts, long, rate)
    _audio, got = read_wav(long)
    assert got == rate and _audio.size == rate * 30 * 8

    # A stored chapter is joined, not spoken again. A missing gap is written beside it.
    import tempfile

    cache_root = Path(tempfile.mkdtemp(prefix="doll-resume-"))
    old_cache = os.environ.get("DOLL_CACHE")
    os.environ["DOLL_CACHE"] = str(cache_root)
    try:
        voice = cache_root / "mira.wav"
        write_wav(voice, np.full(2400, 0.1, dtype=np.float32), 24000)
        page = cache_root / "page.md"
        page.write_text("[@Mira] Hello there.\n\n[&applause 0.4]\n", encoding="utf-8")
        parsed = parse_page(page.read_text(encoding="utf-8"), "turbo", [])
        assert parsed is not None
        beat = parsed[0]["beats"][0]
        beat_key = cache_key(voice, beat, "mira", "turbo")
        stored = chapter_dir() / f"{chapter_key('turbo', 'mira', 0.0, '', [beat_key])}.wav"
        write_wav(stored, np.full(24000, 0.25, dtype=np.float32), 24000)
        out = cache_root / "take.wav"
        code = speak_script(
            argparse.Namespace(
                engine="turbo",
                text_file=page,
                wav=out,
                voice=voice,
                witch=None,
                trump=None,
                tiefling=None,
                reaper=None,
                mandy=None,
                kimmel=None,
                miller=None,
                billy=None,
                elon=None,
                desi=None,
                fresh="",
            )
        )
        assert code == 0, code
        took, took_rate = read_wav(out)
        gap_n = max(1, int(round(0.4 * 24000)))
        assert took_rate == 24000 and took.size == 24000 + gap_n, (took_rate, took.size, gap_n)
        assert abs(float(took[100]) - 0.25) < 0.02
        assert abs(float(took[-1])) < 0.02
        # The line was never generated. Only the chapter file was there.
        assert not (cache_dir() / f"{beat_key}.wav").is_file()

        # Two stored chapters. Editing the second text joins the first file as it
        # stands. The model is not loaded, and the first file is not rewritten.
        page_ab = cache_root / "ab.md"
        page_ab.write_text("[@Mira] Hello there.\n\n[@Mira] Second line.\n", encoding="utf-8")
        parsed_ab = parse_page(page_ab.read_text(encoding="utf-8"), "turbo", [])
        assert parsed_ab is not None and len(parsed_ab) == 2
        paths = []
        for block in parsed_ab:
            beat_ids = [cache_key(voice, beat, "mira", "turbo") for beat in block["beats"]]
            stored_chapter = chapter_dir() / f"{chapter_key('turbo', 'mira', 0.0, '', beat_ids)}.wav"
            level = 0.2 if block["index"] == 0 else 0.4
            write_wav(stored_chapter, np.full(24000, level, dtype=np.float32), 24000)
            paths.append(stored_chapter)
        stamps = [path.stat().st_mtime_ns for path in paths]
        out_ab = cache_root / "ab.wav"
        code = speak_script(
            argparse.Namespace(
                engine="turbo",
                text_file=page_ab,
                wav=out_ab,
                voice=voice,
                witch=None,
                trump=None,
                tiefling=None,
                reaper=None,
                mandy=None,
                kimmel=None,
                miller=None,
                billy=None,
                elon=None,
                desi=None,
                fresh="",
            )
        )
        assert code == 0, code
        assert [path.stat().st_mtime_ns for path in paths] == stamps
        took, _rate = read_wav(out_ab)
        assert took.size == 48000, took.size
        assert abs(float(took[100]) - 0.2) < 0.02
        assert abs(float(took[24000 + 100]) - 0.4) < 0.02
        page_edit = cache_root / "edit.md"
        page_edit.write_text("[@Mira] Hello there.\n\n[@Mira] Changed line.\n", encoding="utf-8")
        parsed_edit = parse_page(page_edit.read_text(encoding="utf-8"), "turbo", [])
        assert parsed_edit is not None and len(parsed_edit) == 2
        first_ids = [cache_key(voice, beat, "mira", "turbo") for beat in parsed_edit[0]["beats"]]
        assert chapter_dir() / f"{chapter_key('turbo', 'mira', 0.0, '', first_ids)}.wav" == paths[0]
        second_ids = [cache_key(voice, beat, "mira", "turbo") for beat in parsed_edit[1]["beats"]]
        edited = chapter_dir() / f"{chapter_key('turbo', 'mira', 0.0, '', second_ids)}.wav"
        assert edited != paths[1]
        write_wav(edited, np.full(12000, 0.7, dtype=np.float32), 24000)
        out_edit = cache_root / "edit.wav"
        code = speak_script(
            argparse.Namespace(
                engine="turbo",
                text_file=page_edit,
                wav=out_edit,
                voice=voice,
                witch=None,
                trump=None,
                tiefling=None,
                reaper=None,
                mandy=None,
                kimmel=None,
                miller=None,
                billy=None,
                elon=None,
                desi=None,
                fresh="",
            )
        )
        assert code == 0, code
        assert paths[0].stat().st_mtime_ns == stamps[0]
        assert paths[1].stat().st_mtime_ns == stamps[1]
        took, _rate = read_wav(out_edit)
        assert took.size == 24000 + 12000, took.size
        assert abs(float(took[100]) - 0.2) < 0.02
        assert abs(float(took[-1]) - 0.7) < 0.02
    finally:
        if old_cache is None:
            os.environ.pop("DOLL_CACHE", None)
        else:
            os.environ["DOLL_CACHE"] = old_cache
    print("chapters ok")


def check_hold() -> None:
    """The model loads once. A different model drops it and the prepared voices."""
    check_chapters()
    loads = {"n": 0}

    class Bag:
        def __init__(self) -> None:
            self.conds = None
            self.sr = 24000

        def prepare_conditionals(self, path: str) -> None:
            self.conds = ("voice", path)

    def loader(engine: str):
        loads["n"] += 1
        return Bag(), 24000

    held = LocalVoice()
    held.loader = loader
    root = Path(os.environ.get("TMPDIR") or "/tmp") / "doll-voice-hold-check"
    root.mkdir(parents=True, exist_ok=True)
    clip = root / "voice.wav"
    clip.write_bytes(b"not-a-wav")
    assert held.activate("turbo") == "loaded"
    assert loads["n"] == 1
    held.bind(clip)
    assert held.voices
    assert held.activate("turbo") == "kept"
    assert loads["n"] == 1
    assert held.voices
    clip.write_bytes(b"changed-wav")
    assert held.activate("turbo") == "kept"
    assert loads["n"] == 1
    held.bind(clip)
    assert len(held.voices) == 2
    assert held.activate("nano") == "loaded"
    assert loads["n"] == 2
    assert held.voices == {}
    assert held.engine == "nano"
    assert held.activate("nano") == "kept"
    assert loads["n"] == 2

    model = root / "backbone.gguf"
    zac = root / "zac-keep2.gguf"
    spk = root / "spk-encoder.gguf"
    cli = root / "zonos3-cli"
    for path in (model, zac, spk, cli):
        path.write_bytes(b"a")
    old_cli = os.environ.get("DOLL_ZONOS")
    old_model = os.environ.get("DOLL_ZONOS_MODEL")
    os.environ["DOLL_ZONOS"] = str(cli)
    os.environ["DOLL_ZONOS_MODEL"] = str(model)
    try:
        first = model_ident("zonos")
        model.write_bytes(b"bb")
        second = model_ident("zonos")
        assert first != second
        voice = LocalVoice()
        voice.loader = loader
        voice.engine = "zonos"
        voice.ident = first
        voice.session.inline = True
        voice.session.ident = first
        voice.voices[("old",)] = object()
        assert voice.same("zonos") is False
        voice.unload()
        assert voice.voices == {}
        assert voice.session.ident is None
        assert voice.session.inline is False
    finally:
        if old_cli is None:
            os.environ.pop("DOLL_ZONOS", None)
        else:
            os.environ["DOLL_ZONOS"] = old_cli
        if old_model is None:
            os.environ.pop("DOLL_ZONOS_MODEL", None)
        else:
            os.environ["DOLL_ZONOS_MODEL"] = old_model
    check_serve()
    print("voice hold ok")


def check_serve() -> None:
    script = Path(__file__).resolve()
    proc = subprocess.Popen(
        [sys.executable, str(script), "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None and proc.stdin is not None
    ready = proc.stdout.readline().strip()
    assert ready == "READY", ready
    job = {
        "cmd": "speak",
        "engine": "turbo",
        "text_file": "/no/such-script",
        "wav": "/tmp/doll-voice-hold-out.wav",
        "voice": "/no/such-voice.wav",
        "fresh": "",
    }

    def one() -> list[str]:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write(json.dumps(job) + "\n")
        proc.stdin.flush()
        lines = []
        while True:
            got = proc.stdout.readline()
            assert got, "voice process closed"
            lines.append(got.strip())
            if got.startswith("END"):
                break
        return lines

    try:
        first = one()
        assert proc.poll() is None
        assert any(line.startswith("ERROR") for line in first), first
        assert first[-1] == "END\t1", first
        second = one()
        assert proc.poll() is None, proc.returncode
        assert second[-1] == "END\t1", second
        proc.stdin.write(json.dumps({"cmd": "model", "engine": "nano"}) + "\n")
        proc.stdin.flush()
        held = proc.stdout.readline().rstrip("\n")
        assert held == "HELD\t", repr(held)
        assert proc.poll() is None
        proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
        proc.stdin.flush()
        code = proc.wait(timeout=10)
        assert code == 0, code
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Speak a script in a reference voice.")
    parser.add_argument("--engine", choices=("turbo", "nano", "flash", "zonos"), default="turbo")
    parser.add_argument("--text-file", type=Path)
    parser.add_argument("--wav", type=Path)
    parser.add_argument("--voice", type=Path)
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
    parser.add_argument("--fresh", default="", help="Chapter indexes to speak again, comma separated.")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--check-hold", action="store_true")
    args = parser.parse_args()
    if args.check_hold:
        check_hold()
        return
    if args.serve:
        serve()
        return
    if args.text_file is None or args.wav is None or args.voice is None:
        parser.error("the following arguments are required: --text-file, --wav, --voice")
    try:
        code = speak_script(args)
    except Exception as exc:
        print(f"ERROR\t{exc}", flush=True)
        code = 1
    sys.exit(code)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR\t{exc}", flush=True)
        sys.exit(1)
