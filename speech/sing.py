#!/usr/bin/env python3
"""Sing the lyrics in a cloned voice, on a generated band.

`[&tune @Name]` names the song type and the singer. `[end]` stops the song.
`&` is the type. `@` is the singer. The words between those marks are one
lyric, read through before the first note.
The tune is ballad, shanty, waltz, march, or dirge. Those numbers match
DollHost::tuneBpm and tuneMeter. The band counts those beats. One sentence
is one breath. A weak syllable is a pickup, a strong one lands on the beat,
and the last word of a sentence holds and resolves. The words stay joined:
each syllable is time-fit onto its note, then the pitch moves and the
formants stay.

The band is a General MIDI score rendered with FluidSynth on the CPU. The
notes follow the lyric grid and the tune. The vocal is the normal voice
model, the same one that speaks a line. A hard autotune then locks that
pitch to the tune's minor scale, one note at a time. The words keep the
shape the voice model gave them. With no voice clip, a formant tone takes
the notes. ComfyUI is not involved.

Stdout when run as a program:
  NOTE <text>
  WAV <path>
  ERROR <text>
"""

import argparse
import ctypes
import hashlib
import math
import os
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from places import user_cache

RATE = 24000

# bpm, beats per bar, vocal root midi, scale (minor), chord names per bar.
TUNES = {
    "ballad": {
        "bpm": 76,
        "meter": 4,
        "root": 57,
        "degrees": [0, 2, 3, 4, 3, 2, 0, 4, 3, 1],
        "chords": ["Am", "F", "C", "G"],
    },
    "shanty": {
        "bpm": 104,
        "meter": 4,
        "root": 50,
        "degrees": [0, 0, 4, 3, 2, 4, 3, 0],
        "chords": ["Dm", "Bb", "F", "C"],
    },
    "waltz": {
        "bpm": 96,
        "meter": 3,
        "root": 57,
        "degrees": [0, 2, 4, 3, 2, 0],
        "chords": ["Am", "E", "Am", "Dm"],
    },
    "march": {
        "bpm": 112,
        "meter": 4,
        "root": 52,
        "degrees": [0, 4, 0, 3, 0, 4, 2, 0],
        "chords": ["Em", "D", "C", "B"],
    },
    "dirge": {
        "bpm": 60,
        "meter": 4,
        "root": 50,
        "degrees": [0, -1, 0, 2, 1, 0],
        "chords": ["Dm", "Gm", "Bb", "A"],
    },
}

# Guitar voicings, low to high, as MIDI.
CHORDS = {
    "Am": [45, 52, 57, 60, 64, 69],
    "F": [41, 48, 53, 57, 60, 65],
    "C": [48, 52, 55, 60, 64, 67],
    "G": [43, 50, 55, 59, 62, 67],
    "Dm": [50, 57, 62, 65, 69, 74],
    "Bb": [46, 53, 58, 62, 65, 70],
    "E": [40, 47, 52, 56, 59, 64],
    "Em": [40, 47, 52, 55, 59, 64],
    "D": [50, 57, 62, 66, 69, 74],
    "B": [47, 54, 59, 63, 66, 71],
    "Gm": [43, 50, 55, 58, 62, 67],
    "A": [45, 52, 57, 61, 64, 69],
}

MINOR = [0, 2, 3, 5, 7, 8, 10]
DIPH = ("ei", "ie", "au", "äu", "eu", "ai", "ey", "ay", "äu")
ONSETS = (
    "sch", "scr", "str", "spr", "shr", "thr", "squ", "chr",
    "ch", "ck", "pf", "ph", "st", "sp", "qu", "th", "wh",
    "br", "bl", "cr", "cl", "dr", "dw", "fl", "fr", "gl", "gr", "kl", "kn", "kr",
    "pl", "pr", "sc", "sk", "sl", "sm", "sn", "sw", "tr", "tw", "wr", "zw",
    "b", "c", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "q", "r", "s", "t",
    "v", "w", "x", "z", "ß",
)

# Woman's formants, Hz. Singer is Mira.
FORMANTS = {
    "a": (800, 1200, 2700),
    "e": (450, 2100, 2900),
    "i": (320, 2400, 3200),
    "o": (500, 900, 2600),
    "u": (350, 750, 2400),
    "ä": (700, 1750, 2600),
    "ö": (450, 1550, 2500),
    "ü": (340, 1750, 2400),
    "y": (340, 1900, 2500),
    "@": (500, 1500, 2600),
}


def tune_of(name: str) -> dict:
    key = (name or "ballad").strip().lower()
    return TUNES.get(key, TUNES["ballad"])


def midi_hz(note: float) -> float:
    return 440.0 * 2.0 ** ((note - 69.0) / 12.0)


def is_vowel(ch: str) -> bool:
    return ch in "aeiouäöüy"


def split_nuclei(raw: str, nuclei: list[tuple[int, int]]) -> list[str]:
    if not nuclei:
        return [raw] if raw else []
    lower = raw.lower()
    cuts = []
    for n in range(len(nuclei) - 1):
        left = nuclei[n][1]
        right = nuclei[n + 1][0]
        gap = lower[left:right]
        onset = ""
        for cand in ONSETS:
            if gap.endswith(cand) and len(cand) > len(onset):
                onset = cand
        if not onset and gap:
            onset = gap[-1]
        cuts.append(max(left, right - len(onset)))
    parts = []
    start = 0
    for cut in cuts:
        if cut > start:
            parts.append(raw[start:cut])
            start = cut
    if start < len(raw):
        parts.append(raw[start:])
    return [part for part in parts if part]


def syllables_de(word: str) -> list[str]:
    raw = word.strip()
    if not raw:
        return []
    lower = raw.lower()
    nuclei = []
    i = 0
    while i < len(lower):
        pair = lower[i : i + 2]
        if pair in DIPH and is_vowel(pair[0]):
            nuclei.append((i, i + 2))
            i += 2
        elif is_vowel(lower[i]):
            nuclei.append((i, i + 1))
            i += 1
        else:
            i += 1
    return merge_dry(split_nuclei(raw, nuclei))


# English vowel teams. German keeps the old splitter, one vowel per syllable.
EN_TEAMS = (
    "eau", "iou", "ee", "ea", "oo", "oa", "ou", "ow", "oi", "oy",
    "ai", "ay", "au", "aw", "ew", "ie", "ei", "ey", "ue",
)


def syllables_en(word: str) -> list[str]:
    """English counts. A silent e is not a note, and 'you' is one syllable."""
    raw = word.strip()
    if not raw:
        return []
    lower = raw.lower().replace("’", "'")
    # All-caps initials are spoken as letters: RFK, US.
    bare = "".join(ch for ch in lower if ch != "'")
    if bare.isalpha() and raw.isupper() and 2 <= len(bare) <= 5 and not any(ch in "aeiouy" for ch in bare[1:]):
        return list(raw)
    if bare.isalpha() and raw.isupper() and 2 <= len(bare) <= 4:
        return list(raw)
    letters = [(i, ch) for i, ch in enumerate(lower) if ch != "'"]
    if not letters:
        return [raw]
    skip = set()
    if letters[0][1] == "y" and len(letters) > 1 and letters[1][1] in "aeiou":
        skip.add(letters[0][0])
    # "qu" is the onset of question, not its own syllable.
    nuclei = []
    i = 0
    while i < len(letters):
        idx, ch = letters[i]
        prev_ch = letters[i - 1][1] if i else ""
        if idx in skip or ch not in "aeiouy" or (ch == "u" and prev_ch == "q"):
            i += 1
            continue
        team = 1
        for length in (3, 2):
            if i + length <= len(letters):
                chunk = "".join(letters[i + k][1] for k in range(length))
                nxt = letters[i + length][1] if i + length < len(letters) else ""
                nxt2 = letters[i + length + 1][1] if i + length + 1 < len(letters) else ""
                # doing, going: the i belongs to -ing, not to a diphthong.
                if chunk in ("oi", "ai") and nxt == "n" and nxt2 == "g":
                    continue
                if chunk in EN_TEAMS:
                    team = length
                    break
        end = letters[i + team - 1][0] + 1
        nuclei.append((idx, end))
        i += team
    # "ion" is one syllable, including optional and questions.
    if len(nuclei) >= 2:
        merged = []
        n_i = 0
        while n_i < len(nuclei):
            if n_i + 1 < len(nuclei):
                a, b = nuclei[n_i], nuclei[n_i + 1]
                followed = "".join(ch for idx, ch in letters if idx >= b[1])
                between = "".join(ch for idx, ch in letters if a[1] <= idx < b[0])
                if (
                    between == ""
                    and lower[a[0] : a[1]] == "i"
                    and lower[b[0] : b[1]] == "o"
                    and followed.startswith("n")
                ):
                    merged.append((a[0], b[1]))
                    n_i += 2
                    continue
            merged.append(nuclei[n_i])
            n_i += 1
        nuclei = merged
    if len(nuclei) >= 2:
        kept = []
        for n_i, (start, end) in enumerate(nuclei):
            if lower[start:end] != "e":
                kept.append((start, end))
                continue
            prev = ""
            for idx, ch in reversed(letters):
                if idx < start:
                    prev = ch
                    break
            tail = "".join(ch for idx, ch in letters if idx >= end)
            body = "".join(ch for _, ch in letters)
            syllabic_le = (
                (body.endswith("le") or body.endswith("les"))
                and len(body) >= 4
                and body[-3 if body.endswith("le") else -4] not in "aeiouy"
                and n_i == len(nuclei) - 1
            )
            suffix = any(tail == suf or tail.startswith(suf) for suf in (
                "ment", "ness", "ly", "ful", "less", "times", "thing", "one",
                "body", "where", "back", "yard",
            ))
            # -ed is its own syllable only after t or d. hundred keeps its e.
            quiet_ed = tail == "d" and prev not in "aeiouytdr"
            quiet_end = tail in ("", "s") and prev not in "aeiouyszx"
            # graveyard: the e of grave is silent in front of yard.
            quiet_end = quiet_end or (tail.startswith("y") and len(tail) > 1 and tail[1] in "aeiou")
            if syllabic_le:
                kept.append((start, end))
            elif n_i > 0 and (suffix or quiet_ed or quiet_end):
                continue
            else:
                kept.append((start, end))
        nuclei = kept
    body = "".join(ch for _, ch in letters)
    if body == "people":
        return [raw[:3], raw[3:]] if len(raw) >= 6 else ["peo", "ple"]
    if body == "graveyard":
        return [raw[:5], raw[5:]]
    if body in ("hour", "hours"):
        cut = 3 if raw.lower().startswith("hou") else max(1, len(raw) - 1)
        return [raw[:cut], raw[cut:]]
    parts = split_nuclei(raw, nuclei) if nuclei else [raw]
    # rhythm: the final m is a syllable of its own. algorithm already has a vowel.
    if body.endswith("thm") and parts:
        last = "".join(ch for ch in parts[-1].lower() if ch.isalpha())
        if last.endswith("thm") and not any(ch in "aeiouy" for ch in last[:-1]) and len(parts[-1]) > 1:
            parts = parts[:-1] + [parts[-1][:-1], parts[-1][-1]]
    plain = body
    if (
        plain.endswith("nt")
        and len(parts) == 1
        and len(plain) > 4
        and plain not in ("want", "rent", "sent", "went", "tent", "cent", "hunt", "grant")
    ):
        curly = "'" in raw or "’" in raw or "‘" in raw
        # wasn't -> was | n't. A straight cut on the curly mark left the t alone.
        cut = max(1, len(raw) - 3) if curly else max(1, len(raw) - 2)
        parts = [raw[:cut], raw[cut:]]
    return merge_dry(parts)


def merge_dry(parts: list[str]) -> list[str]:
    """A piece with no vowel is the tail of the syllable before it, not a note."""
    out = []
    for part in parts:
        if not part:
            continue
        letters = "".join(ch for ch in part.lower() if ch.isalpha())
        dry = bool(letters) and not any(ch in "aeiouy" for ch in letters)
        if out and dry:
            out[-1] += part
        else:
            out.append(part)
    return out


def line_is_german(line: str) -> bool:
    low = line.lower()
    if any(ch in low for ch in "äöüß"):
        return True
    words = set(re.findall(r"[a-zäöü]+", low))
    hints = {
        "der", "die", "das", "und", "nicht", "ein", "eine", "ist", "den",
        "dem", "des", "mit", "auf", "für", "von", "ich", "sie", "wir",
        "auch", "wenn", "dass", "im", "zum", "zur", "bei", "nach", "doch",
        "nur", "noch", "aus", "sich", "wer", "wo", "über",
    }
    return len(words & hints) >= 2


def syllables(word: str, german: bool | None = None) -> list[str]:
    raw = word.strip()
    if not raw:
        return []
    if german is None:
        german = any(ch in raw.lower() for ch in "äöüß")
    if german:
        return syllables_de(raw)
    return syllables_en(raw)


def vowel_of(text: str) -> str:
    lower = text.lower()
    for pair in ("ei", "ie", "au", "äu", "eu", "ai"):
        if pair in lower:
            return {"ei": "a", "ie": "i", "au": "a", "äu": "o", "eu": "o", "ai": "a"}[pair]
    for ch in lower:
        if ch in FORMANTS:
            return ch
    return "@"


# Unstressed words. They take a half beat and a passing tone.
FUNCTION = {
    "a", "an", "the", "to", "of", "and", "or", "but", "in", "on", "at", "for",
    "from", "with", "by", "as", "is", "it", "be", "if", "so", "we", "you",
    "they", "that", "this", "was", "were", "are", "not", "just", "like",
    "while", "their", "his", "her", "its", "my", "your", "our", "me", "him",
    "them", "than", "then", "into", "over", "out", "up", "off", "about",
    "when", "what", "who", "how", "why", "do", "did", "does", "have", "has",
    "had", "can", "could", "would", "should", "will", "also", "too", "very",
    "here", "there", "now", "yeah", "ok", "okay", "i", "i'm", "i've", "i'd",
    "we're", "they're", "you're", "it's", "that's", "there's", "don't",
    "didn't", "won't", "can't", "let",
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einem",
    "einen", "und", "oder", "aber", "im", "zu", "zum", "zur", "von", "mit",
    "auf", "für", "ist", "es", "sie", "wir", "ich", "nicht", "auch", "wie",
    "wenn", "dass", "am", "an", "doch", "nur", "noch", "man", "wer", "was",
    "wo", "bei", "nach", "vor", "über", "um", "aus", "sich",
}

# Phrase shape in scale degrees. The last strong note resolves on its own.
CONTOUR = {
    "shanty": [0, 0, 4, 3, 2, 4, 2, 0],
    "ballad": [0, 2, 3, 4, 3, 2, 0],
    "waltz": [0, 2, 4, 3, 2, 0],
    "march": [0, 4, 2, 4, 3, 0],
    "dirge": [2, 1, 0, 2, 1, 0],
}

WORD = re.compile(r"[0-9A-Za-zÄÖÜäöüß'’]+|[.,;:!?…—–\-]+")


def degree_semi(degree: int) -> int:
    degree = int(degree)
    octave = 0
    while degree < 0:
        degree += 7
        octave -= 1
    while degree > 6:
        degree -= 7
        octave += 1
    return MINOR[degree] + 12 * octave


def tune_name_of(tune: dict) -> str:
    for name, spec in TUNES.items():
        if (
            spec["bpm"] == tune.get("bpm")
            and spec["root"] == tune.get("root")
            and spec["meter"] == tune.get("meter")
        ):
            return name
    return "ballad"


def sample_contour(shape: list[int], pos: float) -> int:
    if len(shape) <= 1:
        return int(shape[0]) if shape else 0
    x = float(np.clip(pos, 0.0, 1.0)) * (len(shape) - 1)
    lo = int(math.floor(x))
    hi = min(lo + 1, len(shape) - 1)
    frac = x - lo
    return int(round(shape[lo] * (1.0 - frac) + shape[hi] * frac))


# Content words whose tune sits on the second syllable, not the first.
SECOND_STRESS = {
    "about", "above", "across", "again", "against", "ahead", "allow", "along",
    "already", "among", "another", "apart", "apparently", "around", "arrive",
    "away", "because", "become", "before", "behind", "beside", "besides",
    "between", "consider", "considered", "conspiracy", "depend", "depending",
    "disease", "diseases", "elective", "electives", "enough", "enjoy", "exactly",
    "explain", "instead", "invented", "prevent", "preventable", "pretend",
    "recall", "remain", "remember", "remembered", "report", "result", "results",
    "return", "reunion", "subscribe", "today", "tonight", "undoing", "unless",
    "until", "upon", "vaccine", "vaccines", "without",
}

# A few compounds the second-syllable rule does not cover.
STRESS_AT = {
    "rediscover": 2,
    "rediscovered": 2,
}


def stress_at(word: str, parts: list[str]) -> int:
    """Which syllable carries the tune."""
    n = len(parts)
    if n <= 1:
        return 0
    bare = word.lower().replace("’", "'").replace("'", "")
    bare = "".join(ch for ch in bare if ch.isalpha())
    pinned = STRESS_AT.get(bare)
    if pinned is not None:
        return min(pinned, n - 1)
    # -tion is one syllable here. -ity and -logy are two, so the stress sits one earlier.
    if bare.endswith(("tion", "sion")) and n >= 3:
        return n - 2
    if bare.endswith("ity") and n >= 4:
        return n - 3
    if bare.endswith(("logy", "graphy", "nomy")) and n >= 4:
        return n - 3
    if bare in SECOND_STRESS:
        return 1
    return 0


def is_function(token: str) -> bool:
    bare = token.lower().replace("’", "'")
    if bare in FUNCTION:
        return True
    if bare.endswith("'s") and bare[:-2] in FUNCTION:
        return True
    return len(bare) <= 2 and bare.isalpha()


def breath_beats(mark: str) -> float:
    if any(ch in mark for ch in ".!?"):
        return 0.75
    if "…" in mark:
        return 0.5
    return 0.25


def number_words(token: str) -> list[str] | None:
    """How a voice reads a numeral, so the notes match the spoken syllables."""
    if not token.isdigit():
        return None
    value = int(token)
    if value > 9999:
        return None
    ones = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
            "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
            "seventeen", "eighteen", "nineteen"]
    tens = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
    if value < 20:
        return syllables_en(ones[value])
    if value < 100:
        word = tens[value // 10]
        if value % 10:
            word = f"{word} {ones[value % 10]}"
        parts = []
        for bit in word.split():
            parts.extend(syllables_en(bit))
        return parts
    if value < 1000:
        head = f"{ones[value // 100]} hundred"
        rest = number_words(str(value % 100)) if value % 100 else []
        parts = []
        for bit in head.split():
            parts.extend(syllables_en(bit))
        return parts + (rest or [])
    head = number_words(str(value // 1000)) or []
    rest = number_words(str(value % 1000)) if value % 1000 else []
    return head + syllables_en("thousand") + rest


def phrase_notes(line: str, tune_name: str) -> list[dict]:
    """One sung phrase. Strong syllables sit on the beat and carry the tune."""
    question = line.rstrip().endswith("?")
    german = line_is_german(line)
    raw = []
    for tok in WORD.findall(line):
        if re.match(r"^[.,;:!?…—–\-]+$", tok):
            if raw:
                raw[-1]["tail"] = max(float(raw[-1]["tail"]), breath_beats(tok))
            continue
        spoken = None if german else number_words(tok)
        parts = spoken if spoken else syllables(tok.replace("’", "'"), german)
        function = is_function(tok)
        accent = 0 if function else stress_at(tok, parts)
        for index, part in enumerate(parts):
            strong = (not function) and index == accent
            raw.append({
                "syl": part,
                "strong": strong,
                "tail": 0.0,
                "beats": 1.0 if strong else 0.5,
            })
    if not raw:
        return []
    cadence_at = 0
    for index in range(len(raw) - 1, -1, -1):
        if raw[index]["strong"]:
            cadence_at = index
            break
    raw[cadence_at]["beats"] = 1.5 if question else 2.0
    raw[cadence_at]["cadence"] = True
    raw[cadence_at]["strong"] = True
    cursor = 0.0
    for index, note in enumerate(raw):
        # A stress starts on a beat. The weak syllables in front of it wait.
        if note["strong"] and index > 0 and not raw[index - 1].get("cadence"):
            frac = cursor - math.floor(cursor + 1e-6)
            if frac > 0.20:
                need = 1.0 - frac
                run = []
                j = index - 1
                while j >= 0 and not raw[j]["strong"]:
                    run.append(j)
                    j -= 1
                if not run:
                    run = [index - 1]
                share = need / float(len(run))
                for j in run:
                    raw[j]["beats"] += share
                cursor += need
        note["beats"] = max(0.5, float(note["beats"]))
        cursor += note["beats"]
    shape = CONTOUR.get(tune_name, CONTOUR["ballad"])
    strong_at = [index for index, note in enumerate(raw) if note["strong"]]
    degrees = [0] * len(raw)
    count = len(strong_at)
    for k, index in enumerate(strong_at):
        pos = 0.0 if count <= 1 else k / (count - 1)
        degrees[index] = sample_contour(shape, pos)
    if strong_at:
        degrees[strong_at[-1]] = 4 if question else 0
    for index, note in enumerate(raw):
        if note["strong"]:
            continue
        prev = 0
        for j in range(index - 1, -1, -1):
            if raw[j]["strong"]:
                prev = degrees[j]
                break
        nxt = prev
        for j in range(index + 1, len(raw)):
            if raw[j]["strong"]:
                nxt = degrees[j]
                break
        if nxt > prev:
            degrees[index] = prev + 1
        elif nxt < prev:
            degrees[index] = prev - 1
        else:
            degrees[index] = prev
    for index, note in enumerate(raw):
        note["degree"] = degrees[index]
        note["vowel"] = vowel_of(note["syl"])
    return raw


def cleaned_text(text: str) -> str:
    text = re.sub(r"\[[@&!][^\]]*\]", " ", text)
    text = re.sub(r"(?m)^#{1,6}\s+.*$", "", text)
    text = re.sub(r"[*_`]+", "", text)
    return text


def lyric_lines(text: str) -> list[str]:
    """One sung phrase per sentence. A blank row is a rest, kept as ''."""
    raw = cleaned_text(text).splitlines()
    if not raw:
        raw = [cleaned_text(text)]
    lines = []
    for line in raw:
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            lines.append("")
            continue
        bits = re.split(r"(?<=[.!?])\s+", line)
        lines.extend(bit.strip() for bit in bits if bit.strip())
    while lines and not lines[-1]:
        lines.pop()
    return lines


def schedule_groups(text: str, tune: dict, start: float = 0.0) -> tuple[list[list[dict]], float]:
    """Notes grouped by lyric line. A blank line is an empty group and one beat."""
    beat = 60.0 / float(tune["bpm"])
    cursor = float(start)
    groups = []
    root = int(tune["root"]) + 12
    name = tune_name_of(tune)
    lines = lyric_lines(text)
    if not any(lines):
        lines = []
    for line in lines:
        if not line:
            cursor += beat
            groups.append([])
            continue
        notes = []
        for item in phrase_notes(line, name):
            notes.append({
                "syl": item["syl"],
                "vowel": item["vowel"],
                "start": cursor,
                "dur": float(item["beats"]) * beat * 0.985,
                "midi": root + degree_semi(int(item["degree"])),
                "tonic": int(tune["root"]) % 12,
                "strong": bool(item["strong"]),
                "cadence": bool(item.get("cadence")),
            })
            cursor += float(item["beats"]) * beat
            if item["tail"]:
                cursor += float(item["tail"]) * beat
        if notes:
            notes[0]["phrase"] = line
        groups.append(notes)
    return groups, cursor


def schedule(text: str, tune: dict) -> list[dict]:
    notes = []
    groups, _end = schedule_groups(text, tune)
    for group in groups:
        notes.extend(group)
    return notes


def formant_gain(freq: float, center: float) -> float:
    q = 8.0
    ratio = freq / max(center, 40.0)
    return 1.0 / np.sqrt((1.0 - ratio * ratio) ** 2 + (ratio / q) ** 2)


def sing_slice(note: dict, rate: int, rng: np.random.Generator) -> tuple[int, np.ndarray]:
    start = int(note["start"] * rate)
    length = max(8, int(note["dur"] * rate))
    t = np.arange(length, dtype=np.float64) / rate
    f0 = midi_hz(note["midi"])
    vib = 0.018 * np.sin(2.0 * np.pi * 5.2 * t)
    scoop = np.exp(-t * 18.0) * -0.04
    freq = f0 * (1.0 + vib + scoop)
    phase = np.cumsum(freq) / rate * 2.0 * np.pi
    centers = FORMANTS.get(note["vowel"], FORMANTS["@"])
    voice = np.zeros(length, dtype=np.float64)
    for k in range(1, 22):
        fk = f0 * k
        if fk > 4200:
            break
        amp = 0.0
        for center in centers:
            amp += formant_gain(fk, center)
        amp *= 0.55 / k
        voice += amp * np.sin(k * phase)
    # A few cents sharp, quieter, so it is a voice and not a beep.
    voice += 0.35 * np.sin(phase * 1.008) * (voice.std() + 1e-6) / (np.std(np.sin(phase)) + 1e-6)
    env = np.ones(length)
    attack = max(1, int(0.045 * rate))
    release = max(1, int(0.09 * rate))
    env[:attack] = np.linspace(0.0, 1.0, attack)
    if release < length:
        env[-release:] *= np.linspace(1.0, 0.0, release)
    voice *= env
    onset = note["syl"].lower()
    lead = min(int(0.07 * rate), length // 3)
    if lead > 8:
        noise = rng.normal(0.0, 1.0, lead)
        if onset[0] in "szfvß":
            color = noise - np.concatenate([[0.0], noise[:-1]])
            voice[:lead] += color * 0.22 * env[:lead]
        elif onset[0] in "ptkbdg":
            burst = max(1, lead // 5)
            voice[:burst] += rng.normal(0.0, 0.35, burst)
        elif onset[0] in "mnlr":
            hum = np.sin(2.0 * np.pi * (f0 * 0.5) * t[:lead])
            voice[:lead] += hum * 0.2
        elif onset[0] == "h":
            voice[:lead] += noise * 0.12
    peak = np.max(np.abs(voice)) + 1e-8
    voice = (voice / peak) * 0.72
    return start, voice.astype(np.float32)


def pluck(freq: float, length: int, rate: int, bright: float) -> np.ndarray:
    if length <= 0 or freq < 30:
        return np.zeros(max(length, 0), dtype=np.float32)
    t = np.arange(length, dtype=np.float64) / rate
    y = np.zeros(length, dtype=np.float64)
    for k, amp in enumerate((1.0, 0.52, 0.28, 0.16, 0.08, 0.04), start=1):
        y += amp * np.sin(2.0 * np.pi * freq * k * t) * np.exp(-t * (2.4 + k * bright))
    y *= np.exp(-t * 1.6)
    return y.astype(np.float32)


def strum(chord: str, length: int, rate: int, rng: np.random.Generator, strong: bool, bass: bool) -> np.ndarray:
    notes = CHORDS.get(chord, CHORDS["Am"])
    if bass:
        chosen = notes[:2]
    elif strong:
        chosen = notes
    else:
        chosen = notes[2:]
    y = np.zeros(length, dtype=np.float32)
    gap = int(0.011 * rate)
    for i, midi in enumerate(chosen):
        skip = i * gap
        if skip >= length:
            break
        tone = pluck(midi_hz(midi), length - skip, rate, 1.15 if strong else 1.6)
        y[skip:] += tone * (0.22 if strong else 0.14)
    thump = int(0.04 * rate)
    if strong and thump < length:
        t = np.arange(thump) / rate
        y[:thump] += (0.18 * np.sin(2.0 * np.pi * 95.0 * t) * np.exp(-t * 40.0)).astype(np.float32)
    return y


def say(text: str) -> None:
    print(f"NOTE\t{text}", flush=True)


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        width = handle.getsampwidth()
        channels = handle.getnchannels()
        frames = handle.readframes(handle.getnframes())
    if width != 2 or channels < 1:
        raise RuntimeError(f"not 16-bit: {path}")
    pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    return np.ascontiguousarray(pcm.reshape(-1)), rate


def write_pcm(path: Path, audio: np.ndarray, rate: int) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def resample_to(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if src == dst or audio.size < 2 or src <= 0 or dst <= 0:
        return audio
    if dst < src:
        win = max(1, int(round(src / dst)))
        if win > 1:
            kernel = np.ones(win, dtype=np.float32) / float(win)
            audio = np.convolve(audio, kernel, mode="same")
    count = max(2, int(round(audio.size * float(dst) / float(src))))
    pos = np.linspace(0.0, audio.size - 1, count, dtype=np.float64)
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, audio.size - 1)
    mix = (pos - i0).astype(np.float32)
    return (audio[i0] * (1.0 - mix) + audio[i1] * mix).astype(np.float32)


def estimate_f0(audio: np.ndarray, rate: int, lo: float = 75.0, hi: float = 480.0) -> float | None:
    x = np.asarray(audio, dtype=np.float64).reshape(-1)
    if x.size < int(rate * 0.03):
        return None
    x = x - float(np.mean(x))
    win = int(0.06 * rate)
    if x.size > win:
        power = np.convolve(x * x, np.ones(win), mode="valid")
        at = int(np.argmax(power))
        x = x[at : at + win]
    if float(np.dot(x, x)) < 1e-6:
        return None
    x = x * np.hanning(x.size)
    corr = np.correlate(x, x, mode="full")
    corr = corr[corr.size // 2 :]
    if corr[0] <= 1e-8:
        return None
    min_lag = max(1, int(rate / hi))
    max_lag = min(corr.size - 1, int(rate / lo))
    if max_lag <= min_lag:
        return None
    lag = min_lag + int(np.argmax(corr[min_lag : max_lag + 1]))
    if corr[lag] < 0.32 * corr[0]:
        return None
    if 0 < lag < corr.size - 1:
        a, b, c = float(corr[lag - 1]), float(corr[lag]), float(corr[lag + 1])
        denom = a - 2.0 * b + c
        if abs(denom) > 1e-9:
            lag = lag + 0.5 * (a - c) / denom
    if lag <= 1:
        return None
    return float(rate / lag)


def median_f0(audio: np.ndarray, rate: int) -> float | None:
    hop = max(1, int(0.02 * rate))
    win = max(hop * 2, int(0.05 * rate))
    found = []
    for at in range(0, max(1, audio.size - win), hop):
        f0 = estimate_f0(audio[at : at + win], rate)
        if f0 is not None:
            found.append(f0)
    if not found:
        return None
    return float(np.median(np.asarray(found)))


def fit_octave(notes: list[dict], spoken_f0: float) -> None:
    """Keep the written tune in a singing register, above her speaking pitch.

    Formants stay hers, so a sixth or an octave up still reads as her voice.
    One shift for the whole song, so the contour does not flip octaves.
    """
    if not notes or spoken_f0 < 60.0:
        return
    spoken_midi = 69.0 + 12.0 * np.log2(spoken_f0 / 440.0)
    median_midi = float(np.median([item["midi"] for item in notes]))
    best_shift = 0
    best_score = 1e9
    for shift in range(-36, 37, 12):
        delta = median_midi + shift - spoken_midi
        # A third above her speaking pitch. A sixth up was leaving the words behind.
        if 2.0 <= delta <= 9.0:
            score = abs(delta - 4.0)
        else:
            score = 80.0 + abs(delta - 4.0)
        if score < best_score:
            best_score = score
            best_shift = shift
    if best_shift == 0:
        return
    for item in notes:
        item["midi"] = float(item["midi"]) + best_shift


def frame_rms(audio: np.ndarray, hop: int) -> np.ndarray:
    count = max(1, audio.size // hop)
    frames = audio[: count * hop].reshape(count, hop)
    return np.sqrt(np.mean(frames * frames, axis=1) + 1e-12).astype(np.float64)


def split_syllables(audio: np.ndarray, rate: int, syls: list[str]) -> list[np.ndarray]:
    """One piece per syllable, cut at the valley between energy peaks."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    n = len(syls)
    if n <= 1:
        return [audio]
    if audio.size < n * 8:
        step = audio.size // n
        return [audio[i * step : (i + 1) * step if i < n - 1 else audio.size].copy() for i in range(n)]
    hop = max(1, int(0.005 * rate))
    env = frame_rms(audio, hop)
    kernel = np.hanning(9)
    kernel /= float(np.sum(kernel))
    env = np.convolve(env, kernel, mode="same")
    min_dist = max(2, int(0.07 * rate / hop))
    # A higher gate keeps one peak per sung vowel. Extra peaks are the ones
    # closest together, and those are the ones merged away below.
    thresh = max(float(np.median(env)) * 2.0, float(np.max(env)) * 0.25)
    peaks: list[int] = []
    for i in range(1, env.size - 1):
        if env[i] < thresh or env[i] < env[i - 1] or env[i] < env[i + 1]:
            continue
        if peaks and i - peaks[-1] < min_dist:
            if env[i] > env[peaks[-1]]:
                peaks[-1] = i
            continue
        peaks.append(i)
    if not peaks:
        peaks = [int(np.argmax(env))]
    while len(peaks) > n:
        gaps = np.diff(peaks)
        pair = int(np.argmin(gaps))
        drop = pair if env[peaks[pair]] < env[peaks[pair + 1]] else pair + 1
        peaks.pop(drop)
    while len(peaks) < n:
        bounds = [0, *peaks, env.size - 1]
        spans = np.diff(bounds)
        widest = int(np.argmax(spans))
        left = int(bounds[widest])
        right = int(bounds[widest + 1])
        if right - left < 2:
            break
        peaks.append((left + right) // 2)
        peaks.sort()
    peaks = peaks[:n]
    cuts = [0]
    for left, right in zip(peaks, peaks[1:]):
        if right <= left:
            continue
        valley = left + int(np.argmin(env[left : right + 1]))
        cuts.append(int(valley) * hop)
    cuts.append(audio.size)
    min_gap = max(hop, int(0.03 * rate))
    fixed = [0]
    for cut in cuts[1:-1]:
        fixed.append(max(fixed[-1] + min_gap, min(int(cut), audio.size - min_gap * (n - len(fixed)))))
    fixed.append(audio.size)
    fixed = fixed[: n + 1]
    while len(fixed) < n + 1:
        fixed.insert(-1, fixed[-2] + min_gap)
    return [audio[fixed[i] : fixed[i + 1]].copy() for i in range(n)]


def trim_edge(audio: np.ndarray, rate: int) -> np.ndarray:
    if audio.size < 8:
        return audio
    hop = max(1, int(0.01 * rate))
    env = frame_rms(audio, hop)
    peak = float(np.max(env))
    if peak < 1e-4:
        return audio
    live = np.nonzero(env > peak * 0.08)[0]
    if live.size == 0:
        return audio
    pad = int(0.02 * rate)
    start = max(0, int(live[0]) * hop - pad)
    stop = min(audio.size, int(live[-1] + 1) * hop + pad)
    if stop - start < int(0.04 * rate):
        return audio
    return audio[start:stop].copy()


def vowel_onset(audio: np.ndarray, rate: int) -> int:
    hop = max(1, int(0.008 * rate))
    win = max(hop * 2, int(0.04 * rate))
    floor = int(0.028 * rate)
    for at in range(floor, max(floor + 1, audio.size - win), hop):
        if estimate_f0(audio[at : at + win], rate) is not None:
            return at
    return min(audio.size // 3, int(0.06 * rate))


def ffmpeg_filter(src: Path, dst: Path, filt: str, rate: int) -> np.ndarray:
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-af",
        filt,
        "-ar",
        str(rate),
        "-ac",
        "1",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dst.is_file():
        tail = (proc.stderr or proc.stdout or "ffmpeg failed").strip().splitlines()
        raise RuntimeError(tail[-1] if tail else "ffmpeg failed")
    audio, _ = read_wav(dst)
    return audio


def fit_length(audio: np.ndarray, count: int) -> np.ndarray:
    count = max(1, int(count))
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size == count:
        return audio
    if audio.size < 2:
        return np.zeros(count, dtype=np.float32)
    pos = np.linspace(0.0, audio.size - 1, count, dtype=np.float64)
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, audio.size - 1)
    mix = (pos - i0).astype(np.float32)
    return (audio[i0] * (1.0 - mix) + audio[i1] * mix).astype(np.float32)


def sustain_vowel(tail: np.ndarray, rate: int, target_len: int, f0: float) -> np.ndarray:
    """Repeat two pitch periods so a short vowel can fill the note."""
    period = int(round(rate / max(f0, 70.0)))
    period = max(20, min(period, max(20, tail.size // 6)))
    span = period * 2
    if tail.size < span * 2:
        return fit_length(tail, target_len)
    energy = np.convolve(tail.astype(np.float64) ** 2, np.ones(span), mode="valid")
    start = int(np.argmax(energy))
    # Sit the grain on a peak so the loop is one glottal cycle, twice.
    hunt = tail[start : start + period]
    if hunt.size:
        start = min(start + int(np.argmax(np.abs(hunt))), tail.size - span)
    grain = tail[start : start + span].astype(np.float32).copy()
    grain *= np.hanning(span).astype(np.float32)
    out = np.zeros(target_len + span, dtype=np.float32)
    pos = 0
    while pos < target_len:
        stop = min(out.size, pos + span)
        out[pos:stop] += grain[: stop - pos]
        pos += period
    return out[:target_len]


def apply_vibrato(audio: np.ndarray, rate: int) -> np.ndarray:
    """A late, narrow wobble. The length and the average pitch stay put."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < int(0.28 * rate):
        return audio
    t = np.arange(audio.size, dtype=np.float64) / rate
    depth = 0.012
    env = np.clip((t - 0.08) / 0.12, 0.0, 1.0)
    env *= np.clip((t[-1] - t) / 0.07, 0.0, 1.0)
    scoop = -0.018 * np.exp(-t * 16.0)
    ratio = (1.0 + scoop) * (1.0 + depth * np.sin(2.0 * np.pi * 5.1 * t) * env)
    pos = np.cumsum(ratio)
    pos *= (audio.size - 1) / max(pos[-1], 1e-8)
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, audio.size - 1)
    mix = (pos - i0).astype(np.float32)
    return (audio[i0] * (1.0 - mix) + audio[i1] * mix).astype(np.float32)


def tune_slice(
    audio: np.ndarray,
    rate: int,
    target_hz: float,
    target_len: int,
    scratch: Path,
    line_f0: float,
    edge: str = "breath",
) -> np.ndarray:
    """Hold the vowel and move the pitch. The consonant stays near speech."""
    audio = trim_edge(np.asarray(audio, dtype=np.float32), rate)
    # A cut that swallowed a pause must not be squeezed into one note.
    if audio.size > int(target_len * 1.55) and target_len > 8:
        keep = int(target_len * 1.35)
        hop = max(1, int(0.008 * rate))
        env = frame_rms(audio, hop)
        win = max(1, keep // hop)
        if env.size > win:
            energy = np.convolve(env.astype(np.float64), np.ones(win), mode="valid")
            at = int(np.argmax(energy)) * hop
            audio = audio[at : at + keep]
    if audio.size < 8 or target_len < 8:
        return np.zeros(max(target_len, 1), dtype=np.float32)
    local = median_f0(audio, rate) or estimate_f0(audio, rate) or line_f0 or 196.0
    if line_f0 > 60.0 and abs(np.log2(max(local, 1.0) / line_f0)) > 7.0 / 12.0:
        local = line_f0
    ratio = float(np.clip(target_hz / max(local, 1.0), 0.6, 1.9))
    # A full shift on a /t/ or an /s/ turns the word into noise.
    head_ratio = float(1.0 + (ratio - 1.0) * 0.35)
    onset = vowel_onset(audio, rate)
    head = audio[:onset]
    tail = audio[onset:]
    if tail.size < int(0.04 * rate):
        head = np.zeros(0, dtype=np.float32)
        tail = audio
    tail_len = target_len - head.size
    if tail_len < int(0.05 * rate):
        head = np.zeros(0, dtype=np.float32)
        tail = audio
        tail_len = target_len
    src = scratch / "in.wav"
    dst = scratch / "out.wav"
    stretch = tail_len / max(tail.size, 1)
    voiced = median_f0(tail, rate) is not None
    if stretch > 1.7 and voiced and tail.size > int(0.05 * rate):
        tail = sustain_vowel(tail, rate, tail_len, local)
        tempo = 1.0
    else:
        tempo = float(np.clip(tail.size / float(tail_len), 0.35, 2.8))
    write_pcm(src, tail, rate)
    filt = (
        f"rubberband=pitch={ratio:.5f}:tempo={tempo:.5f}:"
        "formant=preserved:pitchq=quality:transients=smooth"
    )
    pitched = ffmpeg_filter(src, dst, filt, rate)
    pitched = fit_length(pitched, tail_len)
    if tail_len > int(0.34 * rate):
        pitched = apply_vibrato(pitched, rate)
    if head.size:
        write_pcm(src, head, rate)
        head_filt = (
            f"rubberband=pitch={head_ratio:.5f}:tempo=1:"
            "formant=preserved:pitchq=quality:transients=crisp"
        )
        head = ffmpeg_filter(src, dst, head_filt, rate)
        head = fit_length(head, onset)
        join = min(int(0.012 * rate), head.size // 2, pitched.size // 2)
        if join > 2:
            head = head.copy()
            pitched = pitched.copy()
            head[-join:] *= np.linspace(1.0, 0.0, join, dtype=np.float32)
            pitched[:join] *= np.linspace(0.0, 1.0, join, dtype=np.float32)
        pitched = np.concatenate([head, pitched]).astype(np.float32)
        pitched = fit_length(pitched, target_len)
    pitched = pitched.copy()
    attack = min(int(0.01 * rate), pitched.size // 5)
    if attack > 1 and edge != "join":
        pitched[:attack] *= np.linspace(0.0, 1.0, attack, dtype=np.float32)
    if edge == "breath":
        release = min(int(0.05 * rate), pitched.size // 3)
        if release > 1:
            pitched[-release:] *= np.linspace(1.0, 0.0, release, dtype=np.float32)
    elif edge == "phrase":
        release = min(int(0.04 * rate), pitched.size // 4)
        if release > 1:
            pitched[-release:] *= np.linspace(1.0, 0.0, release, dtype=np.float32)
    return np.clip(pitched, -1.0, 1.0).astype(np.float32)


def lyric_cache(voice: Path, text: str) -> Path:
    base = user_cache()
    stat = voice.stat()
    stamp = f"lyric-v1\n{voice.resolve()}\n{stat.st_mtime_ns}\n{stat.st_size}\n{text}"
    key = hashlib.sha256(stamp.encode("utf-8")).hexdigest()
    path = base / "speech" / "sung" / f"{key}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def speak_lyric(text: str, voice: Path, rate: int) -> np.ndarray:
    cached = lyric_cache(voice, text)
    if cached.is_file() and cached.stat().st_size > 1000:
        audio, file_rate = read_wav(cached)
        return resample_to(audio, file_rate, rate)
    from speak import speak_zonos, zonos_problem

    problem = zonos_problem()
    if problem:
        raise RuntimeError(problem)
    # The resident model speaks this line. A one-shot CLI is the fallback.
    audio, file_rate = speak_zonos(text, voice, cached, headroom_db=1.0, max_frames=800)
    audio = resample_to(audio, file_rate, rate)
    if float(np.sqrt(np.mean(audio * audio) + 1e-12)) < 1e-4:
        cached.unlink(missing_ok=True)
        raise RuntimeError("The spoken line came out silent.")
    return audio


SOUNDFONTS = (
    "/usr/share/sounds/sf2/TimGM6mb.sf2",
    "/usr/share/sounds/sf2/default-GM.sf2",
    "/usr/share/sounds/sf3/default-GM.sf3",
)

# GM program numbers. Channel 9 is the drum kit.
PROGRAMS = {
    "piano": 0,
    "guitar": 25,
    "bass": 32,
    "strings": 48,
    "brass": 61,
}


def soundfont_path() -> Path | None:
    env = os.environ.get("DOLL_SOUNDFONT", "").strip()
    if env and Path(env).is_file():
        return Path(env)
    for cand in SOUNDFONTS:
        path = Path(cand)
        if path.is_file():
            return path
    return None


def soulx_bin() -> Path | None:
    """SXSEditor sings with SoulX-Singer. A CLI is optional and off unless set."""
    env = os.environ.get("DOLL_SOULX", "").strip()
    if not env:
        return None
    path = Path(env)
    return path if path.is_file() else None


class FluidBand:
    """CPU General MIDI. The score is written from the lyric grid."""

    def __init__(self, rate: int):
        self.rate = rate
        self.ok = False
        self.lib = None
        self.settings = None
        self.synth = None
        font = soundfont_path()
        if font is None:
            return
        try:
            lib = ctypes.CDLL("libfluidsynth.so.3")
        except OSError:
            return
        lib.new_fluid_settings.restype = ctypes.c_void_p
        lib.new_fluid_synth.argtypes = [ctypes.c_void_p]
        lib.new_fluid_synth.restype = ctypes.c_void_p
        lib.fluid_settings_setnum.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_double]
        lib.fluid_settings_setint.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.fluid_synth_sfload.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.fluid_synth_sfload.restype = ctypes.c_int
        lib.fluid_synth_program_change.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.fluid_synth_noteon.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        lib.fluid_synth_noteoff.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        lib.fluid_synth_write_float.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_float),
            ctypes.c_int,
            ctypes.c_int,
        ]
        lib.fluid_synth_write_float.restype = ctypes.c_int
        lib.delete_fluid_synth.argtypes = [ctypes.c_void_p]
        lib.delete_fluid_settings.argtypes = [ctypes.c_void_p]
        settings = lib.new_fluid_settings()
        if not settings:
            return
        lib.fluid_settings_setnum(settings, b"synth.sample-rate", float(rate))
        lib.fluid_settings_setnum(settings, b"synth.gain", 0.55)
        lib.fluid_settings_setint(settings, b"synth.polyphony", 256)
        lib.fluid_settings_setint(settings, b"synth.midi-channels", 16)
        synth = lib.new_fluid_synth(settings)
        if not synth or lib.fluid_synth_sfload(synth, str(font).encode(), 1) < 0:
            if synth:
                lib.delete_fluid_synth(synth)
            lib.delete_fluid_settings(settings)
            return
        self.lib = lib
        self.settings = settings
        self.synth = synth
        self.ok = True
        for chan, program in ((0, PROGRAMS["guitar"]), (1, PROGRAMS["bass"]), (2, PROGRAMS["piano"]), (3, PROGRAMS["strings"]), (4, PROGRAMS["brass"])):
            lib.fluid_synth_program_change(synth, chan, program)

    def close(self) -> None:
        if self.lib is None:
            return
        if self.synth:
            self.lib.delete_fluid_synth(self.synth)
        if self.settings:
            self.lib.delete_fluid_settings(self.settings)
        self.synth = None
        self.settings = None

    def render(self, events: list[tuple], seconds: float) -> np.ndarray:
        """events are (start_sec, dur_sec, channel, midi, velocity)."""
        total = max(1, int(seconds * self.rate))
        if not self.ok or not events:
            return np.zeros(total, dtype=np.float32)
        ons = sorted((int(start * self.rate), chan, int(midi), int(vel)) for start, _dur, chan, midi, vel in events)
        offs = sorted((int((start + dur) * self.rate), chan, int(midi)) for start, dur, chan, midi, _vel in events)
        left = (ctypes.c_float * 512)()
        right = (ctypes.c_float * 512)()
        out = np.zeros(total, dtype=np.float32)
        at = 0
        ion = 0
        ioff = 0
        lib = self.lib
        synth = self.synth
        while at < total:
            count = min(512, total - at)
            limit = at + count
            while ion < len(ons) and ons[ion][0] < limit:
                _when, chan, midi, vel = ons[ion]
                lib.fluid_synth_noteon(synth, chan, midi, max(1, min(127, vel)))
                ion += 1
            wrote = lib.fluid_synth_write_float(synth, count, left, 0, 1, right, 0, 1)
            if wrote != 0:
                break
            block = np.ctypeslib.as_array(left)[:count].astype(np.float32, copy=True)
            block += np.ctypeslib.as_array(right)[:count]
            out[at:limit] = block * np.float32(0.5)
            at = limit
            while ioff < len(offs) and offs[ioff][0] <= at:
                _when, chan, midi = offs[ioff]
                lib.fluid_synth_noteoff(synth, chan, midi)
                ioff += 1
        return out


def band_events(sections: list[dict], seed: int) -> list[tuple]:
    """One arrangement. sections are {tune, start, end} in seconds."""
    rng = np.random.default_rng(seed)
    events = []
    for section in sections:
        tune = tune_of(section["tune"])
        beat = 60.0 / float(tune["bpm"])
        meter = int(tune["meter"])
        chords = tune["chords"]
        name = section["tune"]
        step = 0
        t = float(section["start"])
        stop = float(section["end"])
        while t < stop - 0.01:
            bar = step // meter
            place = step % meter
            chord = CHORDS.get(chords[bar % len(chords)], CHORDS["Am"])
            root = chord[0]
            fifth = root + 7
            vel = int(rng.integers(68, 96))
            if name == "waltz":
                if place == 0:
                    events.append((t, beat * 0.95, 1, root, vel))
                    events.append((t, beat * meter * 0.92, 3, root + 12, max(40, vel - 28)))
                else:
                    for midi in chord[2:5]:
                        events.append((t, beat * 0.85, 2, midi, vel - 18))
            elif name == "dirge":
                if place == 0:
                    events.append((t, beat * meter * 0.95, 1, root - 12, vel - 10))
                    for midi in chord[1:4]:
                        events.append((t, beat * meter * 0.9, 2, midi, vel - 16))
                        events.append((t, beat * meter * 0.9, 3, midi + 12, max(36, vel - 30)))
                if place == 2:
                    events.append((t, beat * 0.5, 9, 42, 40))
            elif name == "march":
                events.append((t, 0.12, 9, 38 if place % 2 else 36, 100 if place % 2 == 0 else 84))
                events.append((t, 0.05, 9, 42, 60))
                if place % 2 == 0:
                    events.append((t, beat * 0.9, 1, root if place == 0 else fifth, vel))
                    for midi in chord[2:5]:
                        events.append((t, beat * 0.4, 4, midi, vel - 8))
            elif name == "ballad":
                events.append((t, 0.06, 9, 42, 48 if place % 2 else 70))
                if place % 2 == 0:
                    events.append((t, beat * 1.4, 1, root if place == 0 else fifth, vel - 6))
                note = chord[1 + (place % max(1, len(chord) - 1))]
                events.append((t, beat * 0.8, 2, note, vel - 10))
                if place == 0:
                    for midi in chord[2:]:
                        events.append((t + 0.02, beat * 1.6, 0, midi, vel - 20))
            else:
                # shanty: guitar on the beat, bass on one and three. The drums stay behind the vocal.
                # Hats and the kick stay under the voice. The guitar carries the bar.
                events.append((t, 0.05, 9, 42, 18 if place % 2 == 0 else 12))
                if place % 2 == 0:
                    events.append((t, 0.12, 9, 36, 40 if place == 0 else 28))
                    events.append((t, beat * 0.95, 1, root if place == 0 else fifth, vel))
                else:
                    events.append((t, 0.14, 9, 38, 30))
                chosen = chord if place == 0 else chord[2:]
                gap = 0.012
                for i, midi in enumerate(chosen):
                    events.append((t + i * gap, beat * (1.15 if place == 0 else 0.7), 0, midi, vel - (0 if place == 0 else 12)))
                if place == 0:
                    events.append((t, beat * meter * 0.5, 3, chord[2], max(34, vel - 34)))
            t += beat
            step += 1
    return events


def render_band(sections: list[dict], seconds: float, rate: int, seed: int) -> np.ndarray | None:
    band = FluidBand(rate)
    if not band.ok:
        band.close()
        return None
    try:
        audio = band.render(band_events(sections, seed), seconds)
    finally:
        band.close()
    if audio.size == 0 or float(np.max(np.abs(audio))) < 1e-4:
        return None
    return audio


def fit_rms(audio: np.ndarray, target: float) -> np.ndarray:
    loud = float(np.sqrt(np.mean(audio * audio) + 1e-12))
    if loud < 1e-6:
        return audio
    gain = target / loud
    return np.clip(audio * np.float32(min(gain, 12.0)), -1.0, 1.0).astype(np.float32)


def place(mix: np.ndarray, audio: np.ndarray, at: int) -> None:
    if audio.size == 0 or at >= mix.size:
        return
    if at < 0:
        audio = audio[-at:]
        at = 0
    stop = min(mix.size, at + audio.size)
    if stop <= at:
        return
    mix[at:stop] += audio[: stop - at]


def wsola_fit(audio: np.ndarray, rate: int, out_len: int) -> np.ndarray:
    """Fit `audio` to `out_len` without changing its pitch.

    A long note repeats the vowel at the glottal period. It does not loop
    one windowed grain, which is what made the cadence buzz.
    """
    audio = np.ascontiguousarray(np.asarray(audio, dtype=np.float32).reshape(-1))
    out_len = int(max(8, out_len))
    if audio.size < 8:
        return np.zeros(out_len, dtype=np.float32)
    if abs(audio.size - out_len) <= max(8, int(0.008 * rate)):
        return fit_length(audio, out_len)
    win = int(0.026 * rate)
    if win % 2:
        win += 1
    win = min(win, max(32, audio.size // 2))
    if win % 2:
        win -= 1
    hop = max(1, win // 2)
    if audio.size < win + 4 or out_len < hop * 2:
        return fit_length(audio, out_len)
    window = np.maximum(np.hanning(win), 1e-3).astype(np.float32)
    delta = max(hop // 2, int(0.014 * rate))
    out = np.zeros(out_len + win, dtype=np.float32)
    norm = np.zeros(out_len + win, dtype=np.float32)
    span_in = float(max(1, audio.size - win))
    span_out = float(max(1, out_len - hop))

    def seek(pos: int) -> int:
        return int(span_in * min(1.0, max(0.0, pos / span_out)))

    def place(pos_out: int, pos_in: int) -> None:
        pos_in = int(max(0, min(pos_in, audio.size - win)))
        grain = audio[pos_in : pos_in + win] * window
        stop = pos_out + win
        if stop > out.size:
            return
        out[pos_out:stop] += grain
        norm[pos_out:stop] += window

    place(0, 0)
    prev = 0
    pos = 0
    while pos + hop < out_len:
        pos += hop
        ideal = seek(pos)
        start = max(0, ideal - delta)
        stop = min(audio.size - win, ideal + delta)
        template = audio[prev + hop : prev + win]
        if stop <= start or template.size != hop or float(np.dot(template, template)) < 1e-8:
            best = int(max(0, min(ideal, audio.size - win)))
        else:
            count = stop - start
            stride = audio.strides[0]
            view = np.lib.stride_tricks.as_strided(
                audio[start:], shape=(count, hop), strides=(stride, stride)
            )
            dots = view @ template
            energy = np.einsum("ij,ij->i", view, view) + 1e-8
            best = start + int(np.argmax(dots / np.sqrt(energy)))
        place(pos, best)
        prev = int(max(0, min(best, audio.size - win)))
    gained = norm[:out_len]
    result = out[:out_len]
    live = gained > 1e-3
    result[live] /= gained[live]
    if not np.isfinite(result).all():
        return fit_length(audio, out_len)
    peak = max(float(np.max(np.abs(audio))), 1e-4)
    return np.clip(result, -peak * 1.8, peak * 1.8).astype(np.float32)


def fill_note(audio: np.ndarray, rate: int, length: int) -> np.ndarray:
    """Pull a quiet head or tail out, then fit the vowel to the whole note."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    hop = max(1, int(0.01 * rate))
    env = frame_rms(audio, hop)
    if env.size < 4:
        return audio
    peak = float(np.max(env))
    if peak < 1e-4:
        return audio
    live = np.nonzero(env > peak * 0.22)[0]
    if live.size == 0:
        return audio
    a = max(0, int(live[0]) * hop - int(0.02 * rate))
    b = min(audio.size, int(live[-1] + 1) * hop + int(0.035 * rate))
    if a < int(0.035 * rate) and audio.size - b < int(0.035 * rate):
        return audio
    body = audio[a:b]
    if body.size < int(0.04 * rate):
        return audio
    return wsola_fit(body, rate, length)


def analysis_marks(audio: np.ndarray, rate: int) -> list[int]:
    """One mark per glottal pulse, on the positive peak."""
    marks = []
    pos = int(0.012 * rate)
    limit = audio.size - int(0.02 * rate)
    steps = 0
    while pos < limit and steps < audio.size:
        steps += 1
        win = int(0.05 * rate)
        f0 = estimate_f0(audio[pos : pos + win], rate)
        if f0 is None:
            pos += int(0.012 * rate)
            continue
        period = max(8, int(round(rate / f0)))
        hi = min(audio.size, pos + period)
        if hi - pos < 4:
            break
        peak = pos + int(np.argmax(audio[pos:hi]))
        if marks and peak <= marks[-1]:
            peak = marks[-1] + period
        marks.append(int(min(peak, audio.size - 1)))
        pos = peak + int(period * 0.55)
    return marks


def psola_flatten(audio: np.ndarray, rate: int) -> np.ndarray:
    """Hold one pitch across the note. The speech fall is what made the cadence sag."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < int(0.09 * rate):
        return audio
    med = median_f0(audio, rate)
    if med is None or med < 70.0:
        return audio
    marks = analysis_marks(audio, rate)
    if len(marks) < 4:
        return audio
    gaps = np.diff(np.asarray(marks, dtype=np.float64))
    gaps = gaps[gaps > 1]
    if gaps.size < 3:
        return audio
    if float(np.percentile(gaps, 90)) < float(np.percentile(gaps, 10)) * 1.14:
        return audio
    target = float(rate / med)
    out = np.zeros(audio.size + int(target * 2) + 8, dtype=np.float32)
    norm = np.zeros_like(out)
    mark_at = 0
    sp = float(marks[0])
    guard = 0
    while sp < audio.size - 2 and guard < audio.size:
        guard += 1
        while mark_at + 1 < len(marks) and abs(marks[mark_at + 1] - sp) < abs(marks[mark_at] - sp):
            mark_at += 1
        center = marks[mark_at]
        if mark_at + 1 < len(marks):
            period = marks[mark_at + 1] - center
        elif mark_at > 0:
            period = center - marks[mark_at - 1]
        else:
            period = int(target)
        period = max(8, int(period))
        half = int(min(period, target * 1.7))
        a = max(0, center - half)
        b = min(audio.size, center + half)
        grain = audio[a:b]
        if grain.size < 4:
            sp += target
            continue
        window = np.hanning(grain.size).astype(np.float32)
        shaped = grain * window
        dest = int(sp) - (center - a)
        if dest < 0:
            shaped = shaped[-dest:]
            window = window[-dest:]
            dest = 0
        stop = dest + shaped.size
        if stop > out.size:
            shaped = shaped[: out.size - dest]
            window = window[: out.size - dest]
            stop = out.size
        if shaped.size:
            out[dest:stop] += shaped
            norm[dest:stop] += window
        sp += target
    result = out[: audio.size]
    gained = norm[: audio.size]
    live = gained > 1e-3
    result[live] /= gained[live]
    if not np.isfinite(result).all():
        return audio
    peak = max(float(np.max(np.abs(audio))), 1e-4)
    return np.clip(result, -peak * 1.9, peak * 1.9).astype(np.float32)


def rubber_pitch(audio: np.ndarray, rate: int, ratio: float, scratch: Path, tag: str) -> np.ndarray:
    """Move the pitch. Rubber Band keeps the formants, so the voice stays hers."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    ratio = float(ratio)
    if audio.size < int(0.06 * rate) or abs(ratio - 1.0) < 0.012:
        return audio
    src = scratch / f"p-{tag}-in.wav"
    dst = scratch / f"p-{tag}-out.wav"
    write_pcm(src, audio, rate)
    filt = (
        f"rubberband=pitch={ratio:.5f}:tempo=1:"
        "formant=preserved:pitchq=quality:transients=smooth"
    )
    try:
        pitched = ffmpeg_filter(src, dst, filt, rate)
    except RuntimeError:
        return audio
    return fit_length(pitched, audio.size)


def repair_pieces(pieces: list[np.ndarray], rate: int) -> list[np.ndarray]:
    """A silent sliver is the gap before the vowel, not the vowel."""
    pieces = [np.asarray(piece, dtype=np.float32).reshape(-1).copy() for piece in pieces]
    if len(pieces) < 2:
        return pieces

    def level(piece: np.ndarray) -> float:
        return float(np.sqrt(np.mean(piece * piece) + 1e-12))

    levels = [level(piece) for piece in pieces]
    med = float(np.median(levels)) if levels else 0.0
    floor = int(0.08 * rate)
    for i in range(len(pieces)):
        if pieces[i].size >= floor and levels[i] >= med * 0.35:
            continue
        left = levels[i - 1] if i else -1.0
        right = levels[i + 1] if i + 1 < len(pieces) else -1.0
        if right >= left and i + 1 < len(pieces) and pieces[i + 1].size > floor * 2:
            take = min(pieces[i + 1].size // 2, int(0.12 * rate))
            if take > 4:
                pieces[i] = np.concatenate([pieces[i], pieces[i + 1][:take]])
                pieces[i + 1] = pieces[i + 1][take:]
                levels[i] = level(pieces[i])
                levels[i + 1] = level(pieces[i + 1])
        elif i and pieces[i - 1].size > floor * 2:
            take = min(pieces[i - 1].size // 2, int(0.12 * rate))
            if take > 4:
                pieces[i] = np.concatenate([pieces[i - 1][-take:], pieces[i]])
                pieces[i - 1] = pieces[i - 1][:-take]
                levels[i] = level(pieces[i])
                levels[i - 1] = level(pieces[i - 1])
    return pieces


def squeeze_pause(audio: np.ndarray, rate: int) -> np.ndarray:
    """Drop a breath inside the line. A stretched pause was becoming a silent note."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    hop = max(1, int(0.008 * rate))
    env = frame_rms(audio, hop)
    if env.size < 8:
        return audio
    peak = float(np.max(env))
    if peak < 1e-4:
        return audio
    quiet = env < peak * 0.10
    keep_n = max(2, int(0.045 / (hop / float(rate))))
    limit_n = max(keep_n + 2, int(0.12 / (hop / float(rate))))
    keep = np.ones(env.size, dtype=bool)
    i = 1
    while i < quiet.size - 1:
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < quiet.size - 1 and quiet[j]:
            j += 1
        if j - i >= limit_n:
            keep[i:j] = False
            mid = (i + j) // 2
            a = max(i, mid - keep_n // 2)
            keep[a : a + keep_n] = True
        i = max(j, i + 1)
    if bool(np.all(keep)):
        return audio
    fade = int(0.006 * rate)
    chunks = []
    frame = 0
    while frame < keep.size:
        if not keep[frame]:
            frame += 1
            continue
        nxt = frame
        while nxt < keep.size and keep[nxt]:
            nxt += 1
        chunk = audio[frame * hop : min(audio.size, nxt * hop)]
        if chunks and fade > 2 and chunk.size > fade and chunks[-1].size > fade:
            chunks[-1] = chunks[-1].copy()
            chunks[-1][-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
            chunk = chunk.copy()
            chunk[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        if chunk.size:
            chunks.append(chunk)
        frame = nxt
    if not chunks:
        return audio
    return np.concatenate(chunks).astype(np.float32)


def note_hz(notes: list[dict], sec: float) -> float:
    """The melody at this second, with a short slide and a late vibrato."""
    if not notes:
        return 196.0
    slide = 0.045
    if sec <= float(notes[0]["start"]):
        return midi_hz(float(notes[0]["midi"]))
    for index, item in enumerate(notes):
        start = float(item["start"])
        end = start + float(item["dur"])
        if sec < start:
            break
        if sec < end or index + 1 == len(notes):
            target = midi_hz(float(item["midi"]))
            if index and sec < start + slide:
                prev = midi_hz(float(notes[index - 1]["midi"]))
                mix = max(0.0, (sec - start) / slide)
                target = prev * ((target / max(prev, 1.0)) ** mix)
            elif float(item["dur"]) > 0.45 and sec > start + 0.12:
                target *= 1.0 + 0.012 * math.sin(2.0 * math.pi * 5.1 * (sec - start))
            return float(target)
    return midi_hz(float(notes[-1]["midi"]))


def psola_melody(audio: np.ndarray, rate: int, notes: list[dict], origin: float) -> np.ndarray:
    """One phrase, one pitch curve. Vowels sit on the note. Consonants stay speech."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    count = audio.size
    if count < int(0.08 * rate) or not notes:
        return audio
    marks = analysis_marks(audio, rate)
    if len(marks) < 4:
        return audio
    marks_a = np.asarray(marks, dtype=np.int32)
    out = np.zeros(count + int(0.08 * rate), dtype=np.float32)
    norm = np.zeros_like(out)
    cursor = 0.0
    guard = 0
    while cursor < count - 4 and guard < count * 2:
        guard += 1
        hz = float(np.clip(note_hz(notes, origin + cursor / rate), 90.0, 620.0))
        hop = rate / hz
        pos = int(min(max(cursor, 0.0), count - 1))
        at = int(np.searchsorted(marks_a, pos))
        if at >= marks_a.size:
            at = marks_a.size - 1
        elif at > 0 and abs(int(marks_a[at - 1]) - pos) <= abs(int(marks_a[at]) - pos):
            at -= 1
        center = int(marks_a[at])
        if at + 1 < marks_a.size:
            period = int(marks_a[at + 1] - marks_a[at])
        elif at > 0:
            period = int(marks_a[at] - marks_a[at - 1])
        else:
            period = int(hop)
        period = max(8, period)
        hop_n = max(8, int(hop))
        if abs(center - pos) > max(period, int(0.03 * rate)):
            stop_in = min(count, pos + hop_n)
            chunk = audio[pos:stop_in]
            if chunk.size:
                window = np.hanning(chunk.size).astype(np.float32)
                dest = int(cursor)
                stop = min(out.size, dest + chunk.size)
                use = stop - dest
                if use > 0:
                    out[dest:stop] += chunk[:use] * window[:use]
                    norm[dest:stop] += window[:use]
            cursor += hop
            continue
        half = max(8, int(min(period, hop * 1.8)))
        start = max(0, center - half)
        stop_in = min(count, center + half)
        grain = audio[start:stop_in]
        if grain.size < 4:
            cursor += hop
            continue
        window = np.hanning(grain.size).astype(np.float32)
        shaped = grain * window
        dest = int(cursor) - (center - start)
        if dest < 0:
            cut = -dest
            shaped = shaped[cut:]
            window = window[cut:]
            dest = 0
        stop = dest + shaped.size
        if stop > out.size:
            shaped = shaped[: out.size - dest]
            window = window[: out.size - dest]
            stop = out.size
        if shaped.size:
            out[dest:stop] += shaped
            norm[dest:stop] += window
        cursor += hop
    result = out[:count]
    gained = norm[:count]
    live = gained > 1e-3
    result[live] /= gained[live]
    hole = ~live
    if np.any(hole):
        result[hole] = audio[hole]
    if not np.isfinite(result).all():
        return audio
    peak = max(float(np.max(np.abs(audio))), 1e-4)
    return np.clip(result, -peak * 2.2, peak * 2.2).astype(np.float32)


def lift_phrase(audio: np.ndarray, rate: int) -> np.ndarray:
    """Hold the vowel. A spoken dip was reading as a hole between notes."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    hop = max(1, int(0.012 * rate))
    env = frame_rms(audio, hop)
    if env.size < 4:
        return audio
    loud = float(np.percentile(env, 72))
    if loud < 1e-4:
        return audio
    gain = np.ones(env.size, dtype=np.float64)
    quiet = env < loud
    gain[quiet] = np.clip(loud / np.maximum(env[quiet], 1e-5), 1.0, 2.2) ** 0.55
    kernel = np.hanning(7)
    kernel /= float(np.sum(kernel))
    gain = np.convolve(gain, kernel, mode="same")
    index = np.minimum((np.arange(audio.size) / hop).astype(np.int32), gain.size - 1)
    return (audio * gain[index].astype(np.float32)).astype(np.float32)


_RUBBER = None
_RUBBER_TRIED = False
_FLOAT_PTR = ctypes.POINTER(ctypes.c_float)


def rubber_lib():
    """Rubber Band's offline engine. None when the library is not installed."""
    global _RUBBER, _RUBBER_TRIED
    if _RUBBER_TRIED:
        return _RUBBER
    _RUBBER_TRIED = True
    try:
        lib = ctypes.CDLL("librubberband.so.2")
    except OSError:
        return None
    lib.rubberband_new.restype = ctypes.c_void_p
    lib.rubberband_new.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_double, ctypes.c_double]
    lib.rubberband_delete.argtypes = [ctypes.c_void_p]
    lib.rubberband_set_expected_input_duration.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    lib.rubberband_set_max_process_size.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    lib.rubberband_study.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FLOAT_PTR), ctypes.c_uint, ctypes.c_int]
    lib.rubberband_process.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FLOAT_PTR), ctypes.c_uint, ctypes.c_int]
    lib.rubberband_available.restype = ctypes.c_int
    lib.rubberband_available.argtypes = [ctypes.c_void_p]
    lib.rubberband_retrieve.restype = ctypes.c_uint
    lib.rubberband_retrieve.argtypes = [ctypes.c_void_p, ctypes.POINTER(_FLOAT_PTR), ctypes.c_uint]
    _RUBBER = lib
    return lib


def rubber_render(audio: np.ndarray, rate: int, time_ratio: float, pitch: float) -> np.ndarray | None:
    """One offline Rubber Band pass. Time ratio is output length over input length."""
    lib = rubber_lib()
    if lib is None:
        return None
    audio = np.ascontiguousarray(np.asarray(audio, dtype=np.float32).reshape(-1))
    if audio.size < 16:
        return None
    # Smooth transients, formants kept, high quality, no extra threads.
    opts = 0x00000200 | 0x01000000 | 0x02000000 | 0x00010000
    state = lib.rubberband_new(int(rate), 1, opts, float(time_ratio), float(pitch))
    if not state:
        return None
    try:
        lib.rubberband_set_expected_input_duration(state, int(audio.size))
        lib.rubberband_set_max_process_size(state, max(int(audio.size), 64))
        channels = (_FLOAT_PTR * 1)()
        channels[0] = audio.ctypes.data_as(_FLOAT_PTR)
        lib.rubberband_study(state, channels, int(audio.size), 1)
        lib.rubberband_process(state, channels, int(audio.size), 1)
        chunks = []
        avail = int(lib.rubberband_available(state))
        # One note is one pass. A short retrieve cap drops the tail and the
        # length fit then smears what is left.
        guard = 0
        while avail > 0 and guard < 100000:
            guard += 1
            take = min(avail, audio.size * 2 + 8192)
            buf = np.zeros(take, dtype=np.float32)
            out = (_FLOAT_PTR * 1)()
            out[0] = buf.ctypes.data_as(_FLOAT_PTR)
            got = int(lib.rubberband_retrieve(state, out, take))
            if got <= 0:
                break
            chunks.append(buf[:got].copy())
            avail = int(lib.rubberband_available(state))
    finally:
        lib.rubberband_delete(state)
    if not chunks:
        return None
    rendered = np.concatenate(chunks)
    target = max(8, int(round(audio.size * float(time_ratio))))
    rendered = fit_length(rendered, target)
    src = float(np.sqrt(np.mean(audio * audio) + 1e-12))
    dst = float(np.sqrt(np.mean(rendered * rendered) + 1e-12))
    if dst < src * 0.05:
        return None
    if dst > 1e-6:
        rendered = rendered * np.float32(min(src / dst, 4.0))
    return rendered.astype(np.float32)


def pitch_block(audio: np.ndarray, rate: int, ratio: float) -> np.ndarray:
    """Move one short block onto a note. A ratio near 1 is left alone."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    ratio = float(ratio)
    if audio.size < 16 or abs(ratio - 1.0) < 0.004:
        return audio
    shifted = rubber_render(audio, rate, 1.0, ratio)
    if shifted is not None and shifted.size == audio.size:
        return shifted
    # No Rubber Band. Resample the pitch, then put the length back.
    count = max(2, int(round(audio.size / ratio)))
    pos = np.linspace(0.0, audio.size - 1, count, dtype=np.float64)
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, audio.size - 1)
    mix = (pos - i0).astype(np.float32)
    short = (audio[i0] * (1.0 - mix) + audio[i1] * mix).astype(np.float32)
    return wsola_fit(short, rate, audio.size)


def track_f0(audio: np.ndarray, rate: int) -> np.ndarray:
    """A pitch every few milliseconds. An octave slip is pulled back to the running pitch."""
    hop = max(1, int(0.008 * rate))
    win = int(0.045 * rate)
    f0 = np.zeros(audio.size, dtype=np.float64)
    at = 0
    last = 0.0
    while at + win <= audio.size:
        found = estimate_f0(audio[at : at + win], rate)
        if found and last > 70.0:
            if found > last * 1.7 or found < last * 0.58:
                alt = found * 2.0 if found < last else found * 0.5
                if 70.0 < alt < 520.0 and abs(math.log2(alt / last)) < abs(math.log2(found / last)):
                    found = alt
        if found:
            f0[at : at + hop] = found
            last = found
        at += hop
    # A short hole inside a vowel is still that vowel.
    voiced = f0 > 0
    limit = int(0.04 * rate)
    i = 0
    while i < f0.size:
        if voiced[i]:
            i += 1
            continue
        j = i
        while j < f0.size and not voiced[j]:
            j += 1
        if 0 < i and j < f0.size and j - i <= limit:
            f0[i:j] = f0[i - 1]
        i = max(j, i + 1)
    return f0


def snap_scale(f0: np.ndarray, tonic: int) -> np.ndarray:
    """Hard snap to the minor scale. The note holds until the pitch has clearly left it."""
    scale = np.asarray([midi for midi in range(36, 96) if (midi - tonic) % 12 in MINOR], dtype=np.float64)
    notes = np.full(f0.shape, -1, dtype=np.int16)
    held = None
    for i, hz in enumerate(f0):
        if hz < 70.0:
            held = None
            continue
        midi = 69.0 + 12.0 * math.log2(float(hz) / 440.0)
        nearest = int(scale[int(np.argmin(np.abs(scale - midi)))])
        if held is None:
            held = nearest
        else:
            cents = abs(midi - held) * 100.0
            half = abs(nearest - held) * 50.0
            if nearest != held and cents > half + 15.0:
                held = nearest
        notes[i] = held
    return notes


def hold_notes(notes: np.ndarray, rate: int) -> np.ndarray:
    """A note shorter than a vowel is the note beside it, not a new pitch."""
    held = np.asarray(notes, dtype=np.int16).copy()
    win = max(3, int(0.05 * rate))
    i = 0
    n = held.size
    while i < n:
        if held[i] < 0:
            i += 1
            continue
        j = i + 1
        while j < n and held[j] == held[i]:
            j += 1
        if j - i < win:
            left = int(held[i - 1]) if i else -1
            right = int(held[j]) if j < n else -1
            fill = left if left >= 0 else right
            if fill >= 0:
                held[i:j] = fill
        i = j
    return held


def _too_rough(original: np.ndarray, shifted: np.ndarray) -> bool:
    """A pitch move that adds a click is worse than the spoken pitch."""
    if original.size < 8 or shifted.size < 8:
        return True
    d0 = float(np.max(np.abs(np.diff(original))))
    d1 = float(np.max(np.abs(np.diff(shifted))))
    return d1 > max(0.35, d0 * 2.5)


def autotune(audio: np.ndarray, rate: int, tonic: int) -> np.ndarray:
    """Lock the spoken pitch to the scale. One shift for the whole note.

    The note is one Rubber Band pass, not a row of 45 ms slices. Slices
    restart the phase every slice and the joins flip the waveform. The
    shift stays inside a tone and a half. A note that would click stays
    spoken. A bad octave from the tracker must not throw the voice.
    """
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < int(0.06 * rate):
        return audio
    f0 = track_f0(audio, rate)
    notes = hold_notes(snap_scale(f0, int(tonic) % 12), rate)
    out = audio.copy()
    fade = int(0.018 * rate)
    i = 0
    n = audio.size
    while i < n:
        note = int(notes[i])
        j = i + 1
        while j < n and int(notes[j]) == note:
            j += 1
        span = j - i
        if note < 0 or span < int(0.05 * rate):
            i = j
            continue
        target = 440.0 * 2.0 ** ((note - 69.0) / 12.0)
        voiced = f0[i:j]
        voiced = voiced[voiced > 70.0]
        block = audio[i:j]
        if voiced.size >= 8 and block.size >= int(0.05 * rate):
            hz = float(np.median(voiced))
            ratio = float(np.clip(target / max(hz, 1.0), 2.0 ** (-1.5 / 12.0), 2.0 ** (1.5 / 12.0)))
            if abs(ratio - 1.0) >= 0.006:
                shifted = pitch_block(block, rate, ratio)
                if shifted.size != block.size:
                    shifted = fit_length(shifted, block.size)
                probe = min(shifted.size, block.size, max(fade * 2, 32))
                if probe >= 16 and float(np.dot(block[:probe], shifted[:probe])) < 0.0:
                    shifted = -shifted
                if not _too_rough(block, shifted):
                    width = min(fade, shifted.size // 4, i)
                    if width > 1:
                        ramp = np.linspace(0.0, 1.0, width, dtype=np.float32)
                        out[i : i + width] = out[i : i + width] * (1.0 - ramp) + shifted[:width] * ramp
                        out[i + width : i + shifted.size] = shifted[width:]
                    else:
                        out[i : i + shifted.size] = shifted
                    # The next gap may stay spoken. Fade back to it or the
                    # join is a click, which is the distortion.
                    if fade > 1 and shifted.size > fade * 2 and i + shifted.size <= n:
                        ramp = np.linspace(1.0, 0.0, fade, dtype=np.float32)
                        at = i + shifted.size - fade
                        out[at : at + fade] = shifted[-fade:] * ramp + audio[at : at + fade] * (1.0 - ramp)
        i = j
    return out


def fit_line(audio: np.ndarray, rate: int, slot: int) -> np.ndarray:
    """One tempo for the whole line, so it sits on the bar without chopping words."""
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size < 8 or slot < 8:
        return audio
    ratio = float(np.clip(slot / float(audio.size), 0.75, 1.55))
    if abs(ratio - 1.0) < 0.04:
        return audio
    stretched = rubber_render(audio, rate, ratio, 1.0)
    if stretched is None:
        return audio
    return fit_length(stretched, max(8, int(round(audio.size * ratio))))


def sing_notes(
    vocal: np.ndarray,
    notes: list[dict],
    audio: np.ndarray,
    rate: int,
    limit: float | None = None,
) -> None:
    """One breath, in the voice model, with the pitch locked to the scale."""
    if not notes:
        return
    audio = trim_edge(np.asarray(audio, dtype=np.float32), rate)
    if audio.size < int(0.05 * rate):
        return
    origin = float(notes[0]["start"])
    end = float(notes[-1]["start"] + notes[-1]["dur"])
    if limit is None:
        limit = end + 0.2
    slot = max(int(0.08 * rate), int((end - origin) * rate))
    fitted = fit_line(audio, rate, slot)
    tonic = int(notes[0].get("tonic", 9)) % 12
    tuned = autotune(fitted, rate, tonic)
    ceiling = int((float(limit) - origin) * rate)
    if 8 < ceiling < tuned.size:
        fade = min(int(0.05 * rate), max(1, tuned.size - ceiling), ceiling)
        tuned = tuned[: ceiling + fade].copy()
        if fade > 1:
            tuned[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    else:
        tuned = tuned.copy()
        release = min(int(0.02 * rate), tuned.size // 5)
        if release > 1:
            tuned[-release:] *= np.linspace(1.0, 0.0, release, dtype=np.float32)
    attack = min(int(0.01 * rate), tuned.size // 6)
    if attack > 1:
        tuned[:attack] *= np.linspace(0.0, 1.0, attack, dtype=np.float32)
    place(vocal, tuned.astype(np.float32), int(origin * rate))


def formant_notes(vocal: np.ndarray, notes: list[dict], rate: int, rng: np.random.Generator) -> None:
    for note in notes:
        at, tone = sing_slice(note, rate, rng)
        stop = min(vocal.size, at + len(tone))
        if at < vocal.size:
            vocal[at:stop] += tone[: stop - at] * np.float32(0.62)


def seat_vocal(vocal: np.ndarray) -> np.ndarray:
    """The voice leads. A later peak limit must not hand the song to the drums."""
    peak = float(np.max(np.abs(vocal))) if vocal.size else 0.0
    if peak < 1e-5:
        return vocal
    return (vocal * np.float32(min(0.78 / peak, 6.0))).astype(np.float32)


def lay_band(
    mix: np.ndarray,
    sections: list[dict],
    end: float,
    rate: int,
    seed_text: str,
    tune_name: str,
    vocal: np.ndarray | None = None,
) -> None:
    seed = int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    band = render_band(sections, end, rate, seed)
    if band is None:
        say("The soundfont is missing. The guitar is the band.")
        tune = tune_of(tune_name)
        add_guitar(mix, tune, tune_name, end, rate, seed_text, gain=0.35)
        return
    band = fit_rms(band[: mix.size], 0.030)
    if vocal is not None and vocal.size:
        heard = np.abs(vocal[: band.size]).astype(np.float32)
        win = max(1, int(0.04 * rate))
        kernel = np.ones(win, dtype=np.float32) / float(win)
        heard = np.convolve(heard, kernel, mode="same")
        hot = float(np.percentile(heard, 90)) if heard.size else 0.0
        if hot > 1e-4:
            duck = np.clip(heard / hot, 0.0, 1.0).astype(np.float32)
            band *= 1.0 - 0.62 * duck
    peak = float(np.max(np.abs(band))) if band.size else 0.0
    if peak > 0.2:
        band *= np.float32(0.2 / peak)
    mix[: band.size] += band


def split_weighted(audio: np.ndarray, rate: int, weights: list[int]) -> list[np.ndarray]:
    """Cut one performance into pieces sized by syllable weight.

    The cut sits on the quietest frame near the proportional mark, so a
    verse spoken in one breath still lands on its lines.
    """
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    weights = [max(1, int(weight)) for weight in weights]
    count = len(weights)
    if count <= 1:
        return [audio]
    if audio.size < count * 8:
        step = max(1, audio.size // count)
        return [audio[i * step : (i + 1) * step if i < count - 1 else audio.size].copy() for i in range(count)]
    hop = max(1, int(0.01 * rate))
    env = frame_rms(audio, hop)
    total = float(sum(weights))
    window = max(2, int(0.18 * rate / hop))
    cuts = [0]
    acc = 0
    for weight in weights[:-1]:
        acc += weight
        target = int(round((env.size - 1) * acc / total))
        start = max(cuts[-1] // hop + 1, target - window)
        stop = min(env.size - 1, target + window)
        if stop <= start:
            valley = min(env.size - 1, max(start, target))
        else:
            valley = start + int(np.argmin(env[start : stop + 1]))
        cut = int(valley) * hop
        cut = max(cuts[-1] + hop, min(cut, audio.size - hop))
        cuts.append(cut)
    cuts.append(audio.size)
    return [audio[cuts[i] : cuts[i + 1]].copy() for i in range(count)]


def _phrase_list(groups: list[list[dict]]) -> list[tuple[str, list[dict]]]:
    phrases = []
    for notes in groups:
        if not notes:
            continue
        phrase = str(notes[0].get("phrase") or "").strip()
        if not phrase:
            phrase = " ".join(item["syl"] for item in notes)
        phrases.append((phrase, notes))
    return phrases


def _sing_phrases(
    vocal: np.ndarray,
    phrases: list[tuple[str, list[dict]]],
    voice: Path,
    speaker: str,
    rate: int,
    progress,
    line_total: int,
    speak=None,
) -> None:
    """Speak the lyric, then lay each line on its notes.

    `speak(text, voice, speaker)` is the normal voice model. Without it, the
    line is read with Zonos3-Mini.
    """
    if not phrases:
        return
    if speak is not None:
        say("Speaking the lyric, then locking the pitch.")
        rendered: list[tuple[list[dict], np.ndarray]] = []
        for index, (line, notes) in enumerate(phrases, start=1):
            if progress is not None:
                progress(speaker, index, max(line_total, 1), line, False)
            piece = np.asarray(speak(line, voice, speaker), dtype=np.float32).reshape(-1)
            if piece.size < int(0.04 * rate):
                continue
            rendered.append((notes, piece))
        for index, (notes, piece) in enumerate(rendered):
            limit = None
            if index + 1 < len(rendered) and rendered[index + 1][0]:
                limit = float(rendered[index + 1][0][0]["start"])
            sing_notes(vocal, notes, piece, rate, limit)
        return
    full = "\n".join(line for line, _notes in phrases)
    cached = lyric_cache(voice, full).is_file()
    if progress is not None:
        progress(speaker, 1, 1, full, cached)
    say(f"Reading {len(phrases)} lyric lines before the first note.")
    audio = speak_lyric(full, voice, rate)
    weights = [max(1, len(notes)) for _line, notes in phrases]
    slices = split_weighted(audio, rate, weights)

    def weak(piece: np.ndarray) -> bool:
        if piece.size < int(0.04 * rate):
            return True
        rms = float(np.sqrt(np.mean(piece * piece) + 1e-12))
        return rms < 1e-4

    rendered: list[tuple[list[dict], np.ndarray]] = []
    if sum(1 for piece in slices if weak(piece)) > max(1, len(slices) // 3):
        say("The whole lyric did not split cleanly. Singing line by line.")
        for index, (line, notes) in enumerate(phrases, start=1):
            if progress is not None:
                progress(speaker, index, max(line_total, 1), line, lyric_cache(voice, line).is_file())
            piece = speak_lyric(line, voice, rate)
            rendered.append((notes, piece))
    else:
        for (_line, notes), piece in zip(phrases, slices):
            rendered.append((notes, piece))
    for index, (notes, piece) in enumerate(rendered):
        limit = None
        if index + 1 < len(rendered) and rendered[index + 1][0]:
            limit = float(rendered[index + 1][0][0]["start"])
        sing_notes(vocal, notes, piece, rate, limit)


def render_verses(
    parts: list[dict],
    rate: int = RATE,
    progress=None,
    speak=None,
) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """One score for several `[&Name]` verses. Each part has text, tune, voice, speaker.

    The returned spans are seconds, one per part, and they cover the intro and the outro.
    """
    if not parts:
        raise RuntimeError("Nothing to sing.")
    first = tune_of(parts[0].get("tune") or "ballad")
    beat0 = 60.0 / float(first["bpm"])
    intro = beat0 * int(first["meter"])
    cursor = intro
    spans: list[tuple[float, float]] = []
    packed = []
    sections = [{"tune": parts[0].get("tune") or "ballad", "start": 0.0, "end": intro}]
    for part in parts:
        tune_name = (part.get("tune") or "ballad").strip().lower() or "ballad"
        tune = tune_of(tune_name)
        start = cursor
        groups, cursor = schedule_groups(str(part.get("text") or ""), tune, cursor)
        if cursor <= start:
            cursor = start + 60.0 / float(tune["bpm"])
        spans.append((start, cursor))
        packed.append((part, tune_name, groups))
        sections.append({"tune": tune_name, "start": start, "end": cursor})
    last = tune_of(packed[-1][1])
    outro = (60.0 / float(last["bpm"])) * int(last["meter"])
    end = cursor + outro
    spans[0] = (0.0, spans[0][1])
    spans[-1] = (spans[-1][0], end)
    sections[0]["end"] = intro
    sections[-1]["end"] = end
    names = []
    for part, tune_name, _groups in packed:
        who = str(part.get("speaker") or "mira")
        names.append(f"{who} {tune_name}")
    say("Scoring the lyrics. " + ", ".join(names) + ".")
    say("Autotune. The voice speaks the line, then the pitch locks to the scale.")
    total = int(end * rate) + 8
    vocal = np.zeros(total, dtype=np.float32)
    line_total = sum(1 for _part, _tune, groups in packed for notes in groups if notes)
    say(f"The lyric is {line_total} lines, read from the sing mark through the end.")
    queued: list[tuple[dict, Path, list]] = []
    for part, _tune_name, groups in packed:
        voice_path = part.get("voice")
        voice = Path(voice_path) if voice_path else None
        phrases = _phrase_list(groups)
        if voice is None or not voice.is_file():
            seed = int(hashlib.sha256(str(part.get("text") or "").encode("utf-8")).hexdigest()[:8], 16)
            formant_notes(
                vocal,
                [item for _line, notes in phrases for item in notes],
                rate,
                np.random.default_rng(seed),
            )
            continue
        queued.append((part, voice, phrases))
    buckets: list[tuple[Path, list]] = []
    for part, voice, phrases in queued:
        if buckets and buckets[-1][0] == voice:
            buckets[-1][1].append((part, phrases))
        else:
            buckets.append((voice, [(part, phrases)]))
    for voice, chunks in buckets:
        # The score already used every line. Each verse is one breath of that lyric.
        for part, phrases in chunks:
            _sing_phrases(
                vocal,
                phrases,
                voice,
                str(part.get("speaker") or "mira"),
                rate,
                progress,
                line_total,
                speak,
            )
    vocal = seat_vocal(vocal)
    mix = vocal.copy()
    seed_text = "\n".join(f"{part.get('speaker')}\n{part.get('tune')}\n{part.get('text')}" for part, _tune, _groups in packed)
    lay_band(mix, sections, end, rate, seed_text, packed[0][1], vocal)
    return finish(mix, rate), spans


def render_cloned(text: str, tune_name: str, rate: int, voice: Path) -> np.ndarray:
    audio, _spans = render_verses(
        [{"text": text, "tune": tune_name, "voice": voice, "speaker": "mira"}],
        rate,
    )
    return audio


def add_guitar(mix: np.ndarray, tune: dict, tune_name: str, end: float, rate: int, text: str, gain: float) -> None:
    beat = 60.0 / float(tune["bpm"])
    meter = int(tune["meter"])
    chords = tune["chords"]
    beats = int(end / beat) + 1
    total = mix.size
    seed = int(hashlib.sha256(f"{tune_name}\n{text}".encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    for step in range(beats):
        at = int(step * beat * rate)
        if at >= total:
            break
        bar = step // meter
        place_in_bar = step % meter
        chord = chords[bar % len(chords)]
        strong = place_in_bar == 0
        bass = tune_name == "waltz" and place_in_bar == 0
        tone = strum(chord, min(int(beat * rate * 1.35), total - at), rate, rng, strong, bass)
        stop = min(total, at + len(tone))
        mix[at:stop] += tone[: stop - at] * (gain if strong else gain * 0.8)


def finish(mix: np.ndarray, rate: int) -> np.ndarray:
    """Peak the mix. No short delay: 18 ms is a comb, and it grits the voice."""
    total = mix.size
    fade = int(0.03 * rate)
    if fade > 1 and fade * 2 < total:
        mix[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        mix[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 1e-6:
        mix *= np.float32(min(0.92 / peak, 8.0))
    return np.clip(mix, -1.0, 1.0).astype(np.float32)


def render_song(
    text: str,
    tune_name: str = "ballad",
    rate: int = RATE,
    voice: Path | None = None,
) -> np.ndarray:
    if voice is not None:
        path = Path(voice)
        if not path.is_file():
            raise RuntimeError(f"Missing the voice clip: {path}")
        return render_cloned(text, tune_name, rate, path)
    return render_formant(text, tune_name, rate)


def render_formant(text: str, tune_name: str = "ballad", rate: int = RATE) -> np.ndarray:
    tune = tune_of(tune_name)
    notes = schedule(text, tune)
    if not notes:
        return np.zeros(rate, dtype=np.float32)
    end = max(note["start"] + note["dur"] for note in notes) + 0.35
    total = int(end * rate) + 8
    seed = int(hashlib.sha256(f"{tune_name}\n{text}".encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    mix = np.zeros(total, dtype=np.float32)
    for note in notes:
        at, voice = sing_slice(note, rate, rng)
        stop = min(total, at + len(voice))
        if at < total:
            mix[at:stop] += voice[: stop - at] * 0.62
    lay_band(mix, [{"tune": tune_name, "start": 0.0, "end": end}], end, rate, f"{tune_name}\n{text}", tune_name)
    delay = int(0.018 * rate)
    if delay > 8 and delay < total:
        mix[delay:] += mix[:-delay] * 0.16
    fade = int(0.03 * rate)
    if fade > 1 and fade * 2 < total:
        mix[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)
        mix[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    if peak > 1e-6:
        mix *= min(0.92 / peak, 8.0)
    return np.clip(mix, -1.0, 1.0).astype(np.float32)


def write_wav(path: Path, audio: np.ndarray, rate: int) -> None:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype(np.int16)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a tune with guitar and a sung vocal.")
    parser.add_argument("--text", default="")
    parser.add_argument("--text-file", type=Path, default=None)
    parser.add_argument("--tune", default="ballad")
    parser.add_argument("--voice", type=Path, default=None)
    parser.add_argument("--wav", type=Path, required=True)
    args = parser.parse_args()
    if args.text_file is not None:
        text = args.text_file.read_text(encoding="utf-8")
    else:
        text = args.text
    if not text.strip():
        print("ERROR\tNothing to sing.", flush=True)
        raise SystemExit(1)
    tune = tune_of(args.tune)
    if args.voice is None:
        print(f"NOTE\tScoring {args.tune} at {tune['bpm']} bpm.", flush=True)
    audio = render_song(text, args.tune, RATE, voice=args.voice)
    write_wav(args.wav, audio, RATE)
    seconds = len(audio) / RATE
    rms = float(np.sqrt(np.mean(audio * audio) + 1e-12))
    print(f"NOTE\t{seconds:.1f}s  rms {rms:.3f}", flush=True)
    print(f"WAV\t{args.wav}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR\t{exc}", flush=True)
        raise SystemExit(1)
