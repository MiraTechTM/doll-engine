#!/usr/bin/env python3
"""Build the cast voices.

Each doll has two files under the user cache voices/ directory
(~/.cache/MiraTech/Doll/voices/, or $XDG_CACHE_HOME / $DOLL_CACHE):

  timbre-<id>.wav   the real voice, used to speak the page
  sample-<id>.wav   one neutral line in that voice, used by Play

Play used to speak the reference clip itself. Mira's clip talks about a Holy
Water release. That line was only there to capture a voice. The sample says
the same neutral sentence for every doll, and every sample is the same
loudness. The witch uses that clip as recorded. Slowing it dropped the
formants with the pitch, and she stopped sounding like Mira.

A DOLL_*_VOICE override replaces that doll's timbre source. The sample is
still the neutral line.
"""

import os
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

import numpy as np

from audio_level import TARGET_DB, match_level
from places import ASSETS, CLIENT, user_cache

STAMP = "neutral-v1"
LINE = "Hello world. I am a doll, and I will narrate your text."
LOUDNESS = "-18"
IDS = (
    "mira",
    "witch",
    "trump",
    "tiefling",
    "reaper",
    "mandy",
    "kimmel",
    "miller",
    "billy",
    "elon",
    "desi",
    "colbert",
    "meyers",
    "obama",
    "aoc",
    "bernie",
    "stewart",
    "putin",
    "zelensky",
    "fella",
    "russian",
    "oliver",
    "rfk",
    "maren",
    "grant",
    "si",
    "jesus",
    "god",
)

UA = "Doll/1.0 (local narrator)"


def cache_dir() -> Path:
    path = user_cache() / "voices"
    path.mkdir(parents=True, exist_ok=True)
    (path / "src").mkdir(parents=True, exist_ok=True)
    return path


def zonos_cli() -> Path:
    env = os.environ.get("DOLL_ZONOS")
    if env:
        return Path(env)
    return CLIENT / ".tools" / "ZONOS3-Mini" / "servers" / "ggml" / "build" / "zonos3-cli"


def zonos_model() -> Path:
    env = os.environ.get("DOLL_ZONOS_MODEL")
    if env:
        return Path(env)
    return CLIENT / ".tools" / "ZONOS3-Mini" / "servers" / "ggml" / "gguf" / "backbone-ptq.gguf"


def first_file(paths: list[Path]) -> Path | None:
    for path in paths:
        if path.is_file() and path.stat().st_size > 1000:
            return path
    return None


def assets_root() -> Path:
    env = os.environ.get("DOLL_ASSETS")
    if env and Path(env).is_dir():
        return Path(env)
    if ASSETS.is_dir():
        return ASSETS
    return CLIENT / "assets"


def mira_source() -> Path | None:
    env = os.environ.get("DOLL_VOICE") or os.environ.get("MIRATALKS_VOICE")
    if env and Path(env).is_file():
        return Path(env)
    return first_file(
        [
            assets_root() / "voices" / "mira.wav",
            CLIENT / "assets" / "voices" / "mira.wav",
        ]
    )


def override(name: str) -> Path | None:
    env = os.environ.get(name)
    if env and Path(env).is_file():
        return Path(env)
    return None


def run(cmd: list[str], timeout: int = 180) -> None:
    env = os.environ.copy()
    lib = CLIENT / ".tools" / "ZONOS3-Mini" / "servers" / "ggml" / "build" / "ggml" / "src"
    if lib.is_dir():
        prev = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = str(lib) + (":" + prev if prev else "")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "command failed").strip().splitlines()
        raise RuntimeError(" ".join(tail[-6:]) if tail else "command failed")


def pull_http(url: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 1000:
        return
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as incoming, dest.open("wb") as out:
        while True:
            chunk = incoming.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    if not dest.is_file() or dest.stat().st_size < 1000:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"could not fetch {url}")


def pull_youtube(url: str, dest: Path, section: str | None = None) -> None:
    if dest.is_file() and dest.stat().st_size > 1000:
        return
    dest.unlink(missing_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--extractor-args",
        "youtube:player_client=android",
        "-f",
        "ba/b",
        "--no-playlist",
        "-o",
        str(dest),
        url,
    ]
    if section:
        cmd = [
            sys.executable,
            "-m",
            "yt_dlp",
            "--extractor-args",
            "youtube:player_client=android",
            "--download-sections",
            section,
            "-f",
            "ba/b",
            "--no-playlist",
            "-o",
            str(dest),
            url,
        ]
    run(cmd, timeout=240)
    if not dest.is_file() or dest.stat().st_size < 1000:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"yt-dlp did not write {dest.name}")


def to_wav(src: Path, dest: Path, start: str | None, seconds: str | None, af: str | None) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if start:
        cmd += ["-ss", start]
    if seconds:
        cmd += ["-t", seconds]
    cmd += ["-i", str(src), "-vn", "-ac", "1", "-ar", "24000"]
    if af:
        cmd += ["-af", af]
    cmd.append(str(dest))
    run(cmd, timeout=180)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if width != 2:
        raise RuntimeError(f"not 16-bit: {path}")
    pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return np.ascontiguousarray(pcm.reshape(-1)), rate


def write_wav(path: Path, audio: np.ndarray, rate: int = 24000) -> None:
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def resample(audio: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate or audio.size < 2:
        return audio.astype(np.float32)
    count = max(2, int(round(audio.size * dst_rate / src_rate)))
    pos = np.linspace(0, audio.size - 1, count, dtype=np.float64)
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, audio.size - 1)
    mix = (pos - i0).astype(np.float32)
    return (audio[i0] * (1.0 - mix) + audio[i1] * mix).astype(np.float32)


def fade(audio: np.ndarray, rate: int) -> np.ndarray:
    n = min(int(rate * 0.02), audio.size // 4)
    if n < 2:
        return audio
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    audio = audio.copy()
    audio[:n] *= ramp
    audio[-n:] *= ramp[::-1]
    return audio


def fingerprint(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "-"
    stat = path.stat()
    return f"{path.resolve()}\n{stat.st_size}\n{stat.st_mtime_ns}"


def key_text(doll: str, kind: str, recipe: str, source: Path | None) -> str:
    return f"{STAMP}\n{doll}\n{kind}\n{recipe}\n{fingerprint(source)}\n{LINE}\n{TARGET_DB}\n"


def fresh(path: Path, text: str) -> bool:
    side = Path(str(path) + ".key")
    return path.is_file() and path.stat().st_size > 1000 and side.is_file() and side.read_text() == text


def save_key(path: Path, text: str) -> None:
    Path(str(path) + ".key").write_text(text)


# Light denoise. The character clips are already speech, and a heavy pass
# takes the voice out of them.
CLEAN = "highpass=f=80,afftdn=nr=8:nf=-32"
QUIET = "highpass=f=70,afftdn=nr=12:nf=-30"


def materialize(doll: str, store: Path) -> tuple[Path, str, Path | None]:
    """Return a 24 kHz wav of the real voice, a recipe token, and the file the key tracks."""
    src = store / "src"
    raw = src / f"{doll}-raw.wav"
    if doll == "mira":
        chosen = override("DOLL_VOICE") or override("MIRATALKS_VOICE") or mira_source()
        if chosen is None:
            raise RuntimeError("Mira's voice clip is missing")
        to_wav(chosen, raw, None, None, "highpass=f=70")
        return raw, "mira-local", chosen
    if doll == "witch":
        chosen = override("DOLL_WITCH_VOICE") or first_file(
            [
                assets_root() / "voices" / "witch.wav",
                Path("/mnt/storage/MiraTalks/assets/voices/witch.wav"),
                Path("/home/andreas/Projects/Miratalks2D/assets/voices/witch.wav"),
                Path("/media/Archiv/home/whitewitch/Projects/Miratalks2D/assets/voices/witch.wav"),
            ]
        )
        if chosen is None:
            chosen = mira_source()
            if chosen is None:
                raise RuntimeError("the witch voice is missing")
        to_wav(chosen, raw, None, None, "highpass=f=70")
        return raw, "witch-young", chosen
    if doll == "tiefling":
        chosen = override("DOLL_TIEFLING_VOICE") or first_file(
            [
                assets_root() / "voices" / "tiefling.wav",
                Path("/mnt/storage/MiraTalks/assets/voices/tiefling.wav"),
                Path("/home/andreas/Projects/Miratalks2D/assets/voices/tiefling.wav"),
                Path("/media/Archiv/home/whitewitch/Projects/Miratalks2D/assets/voices/tiefling.wav"),
            ]
        )
        if chosen is None:
            chosen = mira_source()
            if chosen is None:
                raise RuntimeError("the tiefling voice is missing")
        to_wav(chosen, raw, None, None, "highpass=f=70")
        return raw, "tiefling-local", chosen
    if doll == "trump":
        chosen = override("DOLL_TRUMP_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "trump-override", chosen
        webm = src / "trump-acosta.webm"
        # C-SPAN, 7 November 2018. He turns on Jim Acosta: "I'll tell you what,
        # CNN should be ashamed..." through "you shouldn't treat people that way."
        # Acosta's "I think that's" sits between the two stretches, so it is left out.
        # A 60 Minutes answer is a ramble. Speeding that ramble broke the voice.
        pull_youtube("https://www.youtube.com/watch?v=4BZ8ck_7cqk", webm)
        part_a = src / "trump-a.wav"
        part_b = src / "trump-b.wav"
        to_wav(webm, part_a, "112.2", "9.8", None)
        to_wav(webm, part_b, "125.15", "7.0", None)
        run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(part_a),
                "-i",
                str(part_b),
                "-filter_complex",
                f"[0:a][1:a]acrossfade=d=0.04:c1=tri:c2=tri,{CLEAN}",
                "-ac",
                "1",
                "-ar",
                "24000",
                str(raw),
            ]
        )
        return raw, "trump-acosta-2018-11-07-rant", webm
    if doll == "miller":
        chosen = override("DOLL_MILLER_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "miller-override", chosen
        url = (
            "https://upload.wikimedia.org/wikipedia/commons/6/6d/"
            "%F0%9F%94%A5Deputy_Chief_of_Staff_for_Policy_and_Homeland_Security_Advisor_"
            "Stephen_Miller_DESTROYS_the_media-.wav"
        )
        got = src / "miller-pd.wav"
        pull_http(url, got)
        # A clean stretch of the White House remarks. Later in the file he
        # describes a crime. That part is not the voice sample.
        to_wav(got, raw, "20", "16", CLEAN)
        return raw, "miller-wh-2025-05-01", got
    if doll == "elon":
        chosen = override("DOLL_ELON_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "elon-override", chosen
        url = (
            "https://upload.wikimedia.org/wikipedia/commons/9/9d/"
            "Elon_Musk_on_his_departure_from_the_Department_of_Government_Efficiency.wav"
        )
        got = src / "elon-pd.wav"
        pull_http(url, got)
        to_wav(got, raw, "8", "16", "highpass=f=80,afftdn=nr=10:nf=-28")
        return raw, "elon-doge-pd", got
    if doll == "desi":
        chosen = override("DOLL_DESI_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "desi-override", chosen
        webm = src / "desi-hsl.webm"
        pull_youtube("https://www.youtube.com/watch?v=-WleTDmfRVU", webm)
        part_a = src / "desi-a.wav"
        part_b = src / "desi-b.wav"
        to_wav(webm, part_a, "348.88", "2.47", None)
        to_wav(webm, part_b, "365.76", "8.71", None)
        run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(part_a),
                "-i",
                str(part_b),
                "-filter_complex",
                f"[0:a][1:a]concat=n=2:v=0:a=1,{CLEAN}",
                "-ac",
                "1",
                "-ar",
                "24000",
                str(raw),
            ]
        )
        return raw, "desi-hsl-cc-by-3", webm
    if doll == "colbert":
        chosen = override("DOLL_COLBERT_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "colbert-override", chosen
        webm = src / "colbert-no-audience.webm"
        # The Late Show, 12 March 2020, the first monologue with nobody in the seats.
        # The fetch starts on the previous keyframe, which is him asking the staff
        # how the show is going. Skip that and keep the explanation. No band, no crowd.
        pull_youtube("https://www.youtube.com/watch?v=aKhPbVN_Rbw", webm, "*1:23-1:39")
        to_wav(webm, raw, "3.2", "15.5", QUIET)
        return raw, "colbert-no-audience-2020-03-12-explain", webm
    if doll == "meyers":
        chosen = override("DOLL_MEYERS_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "meyers-override", chosen
        webm = src / "meyers-manifest.webm"
        # Late Night, the open of "Seth Manifests a Better World".
        # He talks straight through. The applause does not start until 0:26.
        pull_youtube("https://www.youtube.com/watch?v=6Cu5MlneEJk", webm, "*0:05-0:21")
        to_wav(webm, raw, None, None, QUIET)
        return raw, "meyers-manifest-2024-02-16", webm
    if doll == "obama":
        chosen = override("DOLL_OBAMA_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "obama-override", chosen
        webm = src / "obama-weekly-2009-01-31.webm"
        # The Obama White House weekly address of 31 January 2009. Public domain.
        pull_youtube("https://www.youtube.com/watch?v=mTrp-GKG9Bo", webm, "*0:00-0:20")
        to_wav(webm, raw, None, "16", CLEAN)
        return raw, "obama-weekly-2009-01-31", webm
    if doll == "aoc":
        chosen = override("DOLL_AOC_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "aoc-override", chosen
        webm = src / "aoc-house-floor-2019.webm"
        # First House floor speech, C-SPAN, 16 January 2019. Public domain.
        # Skip the yield and keep her open.
        pull_youtube("https://www.youtube.com/watch?v=a5FBWkbAjEI", webm, "*0:20-0:38")
        to_wav(webm, raw, None, "16", CLEAN)
        return raw, "aoc-house-floor-2019-01-16", webm
    if doll == "bernie":
        chosen = override("DOLL_BERNIE_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "bernie-override", chosen
        webm = src / "bernie-15-hour.webm"
        # Official rally clip, 23 March 2016, CC. The Commons extract starts at 0:10.
        pull_youtube("https://www.youtube.com/watch?v=M9Tj_Qi_m5A", webm, "*0:10-0:27")
        to_wav(webm, raw, None, "16", CLEAN)
        return raw, "bernie-15-hour-2016-03-23", webm
    if doll == "stewart":
        chosen = override("DOLL_STEWART_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "stewart-override", chosen
        webm = src / "stewart-house.webm"
        # PBS NewsHour, House Judiciary, 11 June 2019. He speaks the opening
        # in his own register, on a close mic, with nobody else in the take.
        # The Daily Show short of 1 July 2025 is a performed story voice.
        # It climbs, and a clone of it does not sound like him.
        pull_youtube("https://www.youtube.com/watch?v=HT5FTrIZN-E", webm, "*0:01-0:21")
        to_wav(webm, raw, None, None, CLEAN)
        return raw, "stewart-house-2019-06-11", webm
    if doll == "putin":
        chosen = override("DOLL_PUTIN_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "putin-override", chosen
        webm = src / "putin-tucker.webm"
        # Kremlin upload of the Tucker Carlson interview. Original Russian, no English dub.
        pull_youtube("https://www.youtube.com/watch?v=hYfByTcY49k", webm, "*2:10-2:28")
        to_wav(webm, raw, None, None, CLEAN)
        return raw, "putin-tucker-2024-02-russian", webm
    if doll == "zelensky":
        chosen = override("DOLL_ZELENSKY_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "zelensky-override", chosen
        webm = src / "zelensky-congress.webm"
        # English address to Congress, NBC, 22 December 2022. Skip the opening applause.
        pull_youtube("https://www.youtube.com/watch?v=7gjwlCe5T6M", webm, "*0:40-0:58")
        to_wav(webm, raw, None, None, CLEAN)
        return raw, "zelensky-congress-2022-12-22", webm
    if doll == "fella":
        chosen = override("DOLL_FELLA_VOICE") or first_file(
            [
                assets_root() / "voices" / "fella.wav",
                CLIENT / "assets" / "voices" / "fella.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError("fella voice is missing")
        # Local voice note, 13 December 2026. One man. Not a public clip.
        to_wav(chosen, raw, None, None, "highpass=f=80")
        return raw, "fella-voice-note-2026-12-13", chosen
    if doll == "russian":
        chosen = override("DOLL_RUSSIAN_VOICE") or first_file(
            [
                assets_root() / "voices" / "russian.wav",
                CLIENT / "assets" / "voices" / "russian.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError("russian voice is missing")
        # Stop a Douchebag, "Bad Temper". The driver's turn in the sidewalk scrap.
        # https://www.youtube.com/watch?v=Q9u0xZQLXdI from 1:05 to 1:21.
        to_wav(chosen, raw, None, None, "highpass=f=80")
        return raw, "russian-bad-temper-2022-06-driver", chosen
    if doll == "oliver":
        chosen = override("DOLL_OLIVER_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "oliver-override", chosen
        webm = src / "oliver-lwt.webm"
        # Last Week Tonight, the main story on Alligator Alcatraz.
        # He opens in the host voice and talks straight through before the news clip.
        # A stand-up bit stays British and does not sound like that show.
        # From the start of the upload, so the cut is the monologue and not a keyframe guess.
        pull_youtube("https://www.youtube.com/watch?v=dtKt6BiTfFk", webm, "*0:00-0:36")
        to_wav(webm, raw, "4.9", "15.5", QUIET)
        return raw, "oliver-lwt-main-story", webm
    if doll == "rfk":
        chosen = override("DOLL_RFK_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "rfk-override", chosen
        webm = src / "rfk-townhall.webm"
        # NewsNation, 29 June 2023. This cut is the answer, so the host stays out.
        # He is explaining the rasp. Light denoise leaves the tremor in the voice.
        pull_youtube("https://www.youtube.com/watch?v=H3L_kCXZpXQ", webm, "*0:01-0:20")
        # A highpass only. afftdn takes the rasp out, and the rasp is the voice.
        to_wav(webm, raw, None, None, "highpass=f=70")
        return raw, "rfk-newsnation-2023-06-29-rasp", webm
    if doll == "kimmel":
        chosen = override("DOLL_KIMMEL_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "kimmel-override", chosen
        webm = src / "kimmel.webm"
        # Quarantine monologue from his house: dry voice, no house band.
        # He opens with "It's me, Jimmy."
        pull_youtube("https://www.youtube.com/watch?v=HVkykOOhFOo", webm, "*0:02-0:22")
        to_wav(webm, raw, None, None, QUIET)
        return raw, "kimmel-home-yt", webm
    if doll == "reaper":
        chosen = override("DOLL_REAPER_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "reaper-override", chosen
        webm = src / "grim.webm"
        # Greg Eagles as Grim, isolated game lines. The opening is the voice.
        pull_youtube("https://www.youtube.com/watch?v=7zmjFZGiLvM", webm, "*0:00-0:16")
        to_wav(webm, raw, None, None, "highpass=f=70,afftdn=nr=6:nf=-32")
        return raw, "grim-yt-lines", webm
    if doll == "mandy":
        chosen = override("DOLL_MANDY_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "mandy-override", chosen
        webm = src / "mandy.webm"
        pull_youtube("https://www.youtube.com/watch?v=pfEIE50-AT8", webm, "*0:00-0:16")
        to_wav(webm, raw, None, None, "highpass=f=90,afftdn=nr=6:nf=-32")
        return raw, "mandy-yt-lines", webm
    if doll == "billy":
        chosen = override("DOLL_BILLY_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "billy-override", chosen
        webm = src / "billy.webm"
        # Richard Steven Horvitz performs Billy. This is that performance,
        # not a recording of a child.
        pull_youtube("https://www.youtube.com/watch?v=wtGFLjgXOiE", webm, "*0:00-0:16")
        to_wav(webm, raw, None, None, "highpass=f=80,afftdn=nr=6:nf=-32")
        return raw, "billy-yt-lines", webm
    if doll == "epstein":
        chosen = override("DOLL_EPSTEIN_VOICE")
        if chosen is not None:
            to_wav(chosen, raw, None, None, None)
            return raw, "epstein-override", chosen
        webm = src / "epstein-2003-money.webm"
        # Bloomberg Television, 14 August 2019, the whole 2:17 piece.
        # He answers the money question at 0:21. The question stays off.
        pull_youtube("https://www.youtube.com/watch?v=zXAHEbdtxOw", webm)
        to_wav(webm, raw, "21", "16", CLEAN)
        return raw, "epstein-2003-money-bloomberg", webm
    if doll == "si":
        chosen = override("DOLL_SI_VOICE") or first_file(
            [
                assets_root() / "voices" / "si.wav",
                CLIENT / "assets" / "voices" / "si.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError("si voice is missing")
        # John DiMaggio performing Bender, Vanity Fair, 17 April 2020,
        # from the open through "one in ten chance", before the impressions.
        # https://www.youtube.com/watch?v=8QpnSzuBTh4
        # A Klatt synth with a phaser is not that voice. Do not rebuild it.
        to_wav(chosen, raw, None, None, None)
        return raw, "si-dimaggio-bender", chosen
    if doll == "jesus":
        chosen = override("DOLL_JESUS_VOICE") or first_file(
            [
                assets_root() / "voices" / "jesus.wav",
                CLIENT / "assets" / "voices" / "jesus.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError("jesus voice is missing")
        # Gerald Johnson as Jesus, Adult Swim, Black Jesus, "Love Thy Enemy".
        # https://www.youtube.com/watch?v=uXjK_6PwIIc
        # Two stretches where he is the one talking. Do not pull the scene again.
        to_wav(chosen, raw, None, None, "highpass=f=80")
        return raw, "jesus-slink-black-jesus", chosen
    if doll == "god":
        chosen = override("DOLL_GOD_VOICE") or first_file(
            [
                assets_root() / "voices" / "god.wav",
                CLIENT / "assets" / "voices" / "god.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError("god voice is missing")
        # Katey Sagal as Leela, pitched down and set in a hall.
        # The lines are hers from the Hulu cut of Fry and Leela.
        # https://www.youtube.com/watch?v=vpKFbZ4xOT4
        # The processing is already in this wav. Do not pitch it again.
        to_wav(chosen, raw, None, None, None)
        return raw, "god-leela-hall", chosen
    if doll in ("maren", "grant"):
        env_name = {"maren": "DOLL_MAREN_VOICE", "grant": "DOLL_GRANT_VOICE"}[doll]
        chosen = override(env_name) or first_file(
            [
                assets_root() / "voices" / f"{doll}.wav",
                CLIENT / "assets" / "voices" / f"{doll}.wav",
            ]
        )
        if chosen is None:
            raise RuntimeError(f"{doll} voice is missing")
        to_wav(chosen, raw, None, None, None)
        return raw, f"{doll}-generated", chosen
    raise RuntimeError(f"unknown doll {doll}")


def speak_line(timbre: Path, dest: Path) -> None:
    cli = zonos_cli()
    model = zonos_model()
    if not cli.is_file() or not model.is_file():
        raise RuntimeError("Zonos3-Mini is not installed")
    run(
        [
            str(cli),
            str(model),
            "--cpu",
            "--tts",
            LINE,
            str(dest),
            "--clone",
            str(timbre),
            "--loudness",
            LOUDNESS,
            "--seed",
            "1",
            "--headroom-db",
            "1",
        ],
        timeout=180,
    )


def build_one(doll: str, store: Path) -> None:
    timbre_path = store / f"timbre-{doll}.wav"
    sample_path = store / f"sample-{doll}.wav"
    raw, recipe, tracked = materialize(doll, store)
    timbre_key = key_text(doll, "timbre", recipe, tracked)
    sample_key = key_text(doll, "sample", recipe, tracked)
    if not fresh(timbre_path, timbre_key):
        audio, rate = read_wav(raw)
        audio = resample(audio, rate, 24000)
        audio = match_level(audio)
        if audio.size < 24000 * 2:
            raise RuntimeError(f"{doll} timbre is too short")
        write_wav(timbre_path, audio, 24000)
        save_key(timbre_path, timbre_key)
        sample_path.unlink(missing_ok=True)
    if fresh(sample_path, sample_key):
        print(f"ready\t{doll}", flush=True)
        return
    spoken = store / "src" / f"{doll}-zonos.wav"
    speak_line(timbre_path, spoken)
    audio, rate = read_wav(spoken)
    audio = resample(audio, rate, 24000)
    audio = fade(match_level(audio), 24000)
    if audio.size < 24000:
        raise RuntimeError(f"{doll} sample is too short")
    write_wav(sample_path, audio, 24000)
    save_key(sample_path, sample_key)
    print(f"built\t{doll}\t{audio.size / 24000:.2f}s", flush=True)


def main() -> None:
    which = "all"
    doll = ""
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] == "--all":
            which = "all"
        elif args[i] == "--id" and i + 1 < len(args):
            doll = args[i + 1]
            which = "one"
            i += 1
        i += 1
    store = cache_dir()
    targets = IDS if which == "all" else (doll,)
    failed = []
    for name in targets:
        if name not in IDS and not (which == "one" and name == "epstein"):
            print(f"ERROR\tunknown voice {name}", file=sys.stderr)
            sys.exit(1)
        try:
            build_one(name, store)
        except Exception as exc:
            failed.append(f"{name}: {exc}")
            print(f"ERROR\t{name}\t{exc}", file=sys.stderr, flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
