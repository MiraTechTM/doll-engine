"""Turn chat on the page into words and reactions a voice can perform.

LOL is a laugh, not the letters L O L. IMHO is the phrase. A smile is a
small reaction. Chatterbox Turbo and Nano perform [laugh] and [chuckle].
Flash has its own set. Zonos3-Mini speaks the reaction in words.
"""

import re

_LAUGH = re.compile(
    r"(?i)(?<![A-Za-z])(roflmao|lmfao|rofl|lmao|lulz|lol|ha(?:ha)+|he(?:he)+|l\.o\.l\.?|l\.m\.a\.o\.?)(?![A-Za-z])"
)

# Longer phrases first. IMO must not eat the start of a word already replaced.
_PHRASES = (
    ("imho", "in my humble opinion"),
    ("imo", "in my opinion"),
    ("tbh", "to be honest"),
    ("btw", "by the way"),
    ("idk", "I do not know"),
    ("iirc", "if I recall correctly"),
    ("afaik", "as far as I know"),
    ("fyi", "for your information"),
    ("brb", "be right back"),
    ("afk", "away from keyboard"),
    ("omfg", "oh my god"),
    ("omg", "oh my god"),
    ("smh", "shaking my head"),
    ("tl;dr", "too long, did not read"),
    ("tldr", "too long, did not read"),
    ("nsfw", "not safe for work"),
    ("icymi", "in case you missed it"),
    ("nvm", "never mind"),
    ("thx", "thanks"),
    ("pls", "please"),
    ("plz", "please"),
    ("asap", "as soon as possible"),
    ("faq", "frequently asked questions"),
    ("diy", "do it yourself"),
    ("eli5", "explain like I am five"),
    ("ymmv", "your mileage may vary"),
    ("wtf", "what the heck"),
)

_FACE = re.compile(
    r"(?<![A-Za-z0-9])("
    r":-\]|:\]|:-\)|:\)|:-\(|:\(|:-D|:D|:-P|:-p|:P|:p|:-O|:-o|:O|:o|:-\||:\||:-/|:/|:-\]|:\[|:-\[|"
    r";-\)|;\)|;-\(|;\(|"
    r"=\)|=D|"
    r"[xX]D"
    r")(?![A-Za-z0-9])"
)

_TAG = re.compile(
    r":(laugh|joy|lol|haha|smile|sad|cry|angry|wink|think|whisper|heart|love|smirk|scream):",
    re.IGNORECASE,
)

_EMOJI = {
    "😀": "smile",
    "😁": "smile",
    "😂": "big",
    "🤣": "big",
    "😊": "smile",
    "🙂": "smile",
    "😉": "wink",
    "😍": "heart",
    "😘": "heart",
    "😢": "cry",
    "😭": "cry",
    "😡": "angry",
    "😠": "angry",
    "😱": "scream",
    "🤔": "think",
    "😮": "gasp",
    "😯": "gasp",
    "❤": "heart",
    "💕": "heart",
    "😏": "smile",
}

# Tags the speech models were trained to perform. Anything else is spoken as words.
_HELD = re.compile(
    r"\[(?:laugh|chuckle|laughter|giggle|guffaw|sigh|crying|cry|gasp|whispering|whisper|happy|angry|surprised|groan)\]"
)


def _cues(engine: str) -> dict:
    if engine == "flash":
        return {
            "smile": "[giggle]",
            "laugh": "[laughter]",
            "big": "[guffaw]",
            "sad": "[sigh]",
            "cry": "[cry]",
            "wink": "[giggle]",
            "angry": "[groan]",
            "scream": "[gasp]",
            "whisper": "[whisper]",
            "think": "hmm",
            "heart": "[giggle]",
            "gasp": "[gasp]",
        }
    if engine in ("turbo", "nano"):
        return {
            "smile": "[chuckle]",
            "laugh": "[laugh]",
            "big": "[laugh]",
            "sad": "[sigh]",
            "cry": "[crying]",
            "wink": "[chuckle]",
            "angry": "[angry]",
            "scream": "[gasp]",
            "whisper": "[whispering]",
            "think": "hmm",
            "heart": "[happy]",
            "gasp": "[surprised]",
        }
    return {
        "smile": "heh",
        "laugh": "ha ha",
        "big": "ha ha ha",
        "sad": "oh",
        "cry": "oh",
        "wink": "heh",
        "angry": "ah",
        "scream": "ah",
        "whisper": "",
        "think": "hmm",
        "heart": "aw",
        "gasp": "oh",
    }


def _kind_laugh(word: str) -> str:
    bare = re.sub(r"[^a-z]", "", word.lower())
    if bare in {"lmao", "lmfao", "rofl", "roflmao", "lulz"}:
        return "big"
    if bare.startswith("lmao"):
        return "big"
    if bare.count("ha") >= 3 or bare.count("he") >= 3:
        return "big"
    return "laugh"


def _kind_face(face: str) -> str:
    token = face.lower()
    if token in {":d", ":-d", "xd", "=d"}:
        return "laugh"
    if token in {":(", ":-(", ":[", ":-[", ";(", ";-("}:
        return "sad"
    if token in {":o", ":-o", ":/", ":-/"}:
        return "gasp"
    if token in {":|", ":-|"}:
        return "think"
    if "wink" in token or token.startswith(";"):
        return "wink"
    return "smile"


def _kind_tag(name: str) -> str:
    name = name.lower()
    if name in {"laugh", "lol", "haha", "joy"}:
        return "big" if name == "joy" else "laugh"
    if name in {"smile", "smirk"}:
        return "smile"
    if name in {"sad", "cry"}:
        return "cry" if name == "cry" else "sad"
    if name == "wink":
        return "wink"
    if name in {"angry", "scream"}:
        return "scream" if name == "scream" else "angry"
    if name == "whisper":
        return "whisper"
    if name == "think":
        return "think"
    if name in {"heart", "love"}:
        return "heart"
    return "smile"


def _add(notes: list[str] | None, src: str, dest: str) -> None:
    if notes is None:
        return
    src = " ".join(src.split())
    dest = " ".join(dest.split())
    if not src or not dest or src == dest or src.lower() == dest.lower() and src == dest:
        return
    if src.lower() == dest.lower():
        return
    label = f"{src} → {dest}"
    if label not in notes and len(notes) < 24:
        notes.append(label)


_CONTRACTIONS = {
    "don't": "do not",
    "dont": "do not",
    "dontt": "do not",
    "can't": "cannot",
    "won't": "will not",
    "didn't": "did not",
    "didnt": "did not",
    "doesn't": "does not",
    "doesnt": "does not",
    "isn't": "is not",
    "isnt": "is not",
    "aren't": "are not",
    "wasn't": "was not",
    "weren't": "were not",
    "haven't": "have not",
    "hasn't": "has not",
    "hadn't": "had not",
    "wouldn't": "would not",
    "shouldn't": "should not",
    "couldn't": "could not",
    "mustn't": "must not",
    "i'm": "I am",
    "i've": "I have",
    "i'll": "I will",
    "i'd": "I would",
    "we're": "we are",
    "we've": "we have",
    "we'll": "we will",
    "they're": "they are",
    "they've": "they have",
    "they'll": "they will",
    "you're": "you are",
    "you've": "you have",
    "you'll": "you will",
    "he's": "he is",
    "she's": "she is",
    "it's": "it is",
    "that's": "that is",
    "there's": "there is",
    "here's": "here is",
    "what's": "what is",
    "who's": "who is",
    "let's": "let us",
}


def _apply_case(src: str, dest: str) -> str:
    if src.isupper() and dest.isalpha():
        return dest.upper()
    if src[:1].isupper():
        return dest[0].upper() + dest[1:]
    return dest


def _languages(text: str, notes: list[str] | None) -> str:
    def plus_plus(match: re.Match) -> str:
        dest = f"{match.group(1)} plus plus"
        _add(notes, re.sub(r"\s+", "", match.group(0)), dest)
        return dest

    def plus_one(match: re.Match) -> str:
        dest = f"{match.group(1)} plus"
        _add(notes, re.sub(r"\s+", "", match.group(0)), dest)
        return dest

    def sharp(match: re.Match) -> str:
        dest = f"{match.group(1)} sharp"
        _add(notes, re.sub(r"\s+", "", match.group(0)), dest)
        return dest

    text = re.sub(r"\b([Cc])\s*\+\s*\+", plus_plus, text)
    text = re.sub(r"\b([Cc])\s*\+(?!\s*\+)", plus_one, text)
    text = re.sub(r"\b([A-Ga-g])\s*#(?![A-Za-z])", sharp, text)
    return text


def _contractions(text: str, notes: list[str] | None) -> str:
    keys = sorted(_CONTRACTIONS, key=len, reverse=True)
    pattern = re.compile("(?<![A-Za-z])(" + "|".join(re.escape(key) for key in keys) + ")(?![A-Za-z])", re.IGNORECASE)

    def repl(match: re.Match) -> str:
        src = match.group(0)
        dest = _apply_case(src, _CONTRACTIONS[src.lower()])
        _add(notes, src, dest)
        return dest

    return pattern.sub(repl, text)


def _hyphens(text: str, notes: list[str] | None) -> str:
    def num(match: re.Match) -> str:
        dest = f"{match.group(1)} to {match.group(2)}"
        _add(notes, match.group(0), dest)
        return dest

    text = re.sub(r"\b(\d+)\s*-\s*(\d+)\b", num, text)

    def word(match: re.Match) -> str:
        token = match.group(0)
        poss = token.endswith("'s") or token.endswith("'S")
        body = token[:-2] if poss else token
        parts = [part for part in body.split("-") if part]
        if not parts:
            return token
        if poss:
            parts[-1] = parts[-1] + "s"
        dest = " ".join(parts)
        _add(notes, token, dest)
        return dest

    return re.sub(r"\b[A-Za-z]+(?:-[A-Za-z]+)+(?:'s|'S)?\b", word, text)


_FACEBOOK = re.compile(r"(?i)(?<![A-Za-z])face(?:[ \t\-]*book)(?:['\u2019]s|s)?(?![A-Za-z])")


def _facebook(text: str, notes: list[str] | None) -> str:
    """One word. face-book and Facebook's must not split into a gap."""

    def repl(match: re.Match) -> str:
        src = match.group(0)
        letters = re.sub(r"[^A-Za-z]", "", src)
        word = "facebooks" if letters.lower().endswith("s") else "facebook"
        dest = _apply_case(src, word)
        _add(notes, src, dest)
        return dest

    return _FACEBOOK.sub(repl, text)


def _possessives(text: str, notes: list[str] | None) -> str:
    def repl(match: re.Match) -> str:
        dest = match.group(1) + "s"
        _add(notes, match.group(0), dest)
        return dest

    return re.sub(r"\b([A-Za-z]+)'s\b", repl, text)


def react(text: str, engine: str = "plain", notes: list[str] | None = None) -> str:
    """Replace smiles and spelled-out chat with a reaction or a phrase."""
    cues = _cues(engine)
    text = text.replace("\ufe0f", "")

    def emoji_pass(src: str) -> str:
        out = []
        for ch in src:
            kind = _EMOJI.get(ch)
            if not kind:
                out.append(ch)
                continue
            spoken = cues.get(kind, "")
            _add(notes, ch, spoken if spoken else ch)
            out.append(f" {spoken} " if spoken else " ")
        return "".join(out)

    def tagged(match: re.Match) -> str:
        dest = cues.get(_kind_tag(match.group(1)), "")
        _add(notes, match.group(0), dest if dest else match.group(0))
        return " " + dest + " "

    def faced(match: re.Match) -> str:
        dest = cues.get(_kind_face(match.group(1)), "")
        _add(notes, match.group(0), dest if dest else match.group(0))
        return " " + dest + " "

    def laughed(match: re.Match) -> str:
        dest = cues.get(_kind_laugh(match.group(1)), match.group(0))
        _add(notes, match.group(0), dest)
        return dest

    text = emoji_pass(text)
    text = _TAG.sub(tagged, text)
    text = _FACE.sub(faced, text)
    text = _LAUGH.sub(laughed, text)
    for raw, phrase in _PHRASES:
        def phrase_sub(match: re.Match, phrase: str = phrase) -> str:
            _add(notes, match.group(0), phrase)
            return phrase

        text = re.sub(rf"(?i)(?<![A-Za-z]){re.escape(raw)}(?![A-Za-z])", phrase_sub, text)
    text = re.sub(r" {2,}", " ", text).strip()
    return text


def _plain(text: str) -> str:
    """Curly marks become the letters the contraction list knows.

    A typeset apostrophe in "it's" is not in the keep set, so it used to
    become a space and the model said "it s".
    """
    return (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u02bc", "'")
        .replace("\u201c", "")
        .replace("\u201d", "")
        .replace("\u2014", ", ")
        .replace("\u2013", ", ")
        .replace("\u2026", ".")
    )


def prepare(text: str, engine: str = "plain") -> tuple[str, list[str]]:
    """Clean a line for the voice and list each rewrite, in order."""
    notes: list[str] = []
    text = _plain(text)
    text = react(text, engine, notes)
    text = _languages(text, notes)
    text = _contractions(text, notes)
    text = _facebook(text, notes)
    text = _hyphens(text, notes)
    text = _possessives(text, notes)
    kept = []

    def hold(match: re.Match) -> str:
        kept.append(match.group(0))
        return f" tag{len(kept) - 1}tag "

    text = _HELD.sub(hold, text)
    cleaned = []
    for ch in text:
        if ch.isalnum() or ch.isspace() or ch in ".,!?'-:;":
            cleaned.append(ch)
        else:
            cleaned.append(" ")
    text = "".join(cleaned)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)
    for i, tag in enumerate(kept):
        text = text.replace(f"tag{i}tag", tag)
    return text, notes


def for_voice(text: str, engine: str = "plain") -> str:
    """Reaction pass, then drop marks the model would spell one by one."""
    text, _notes = prepare(text, engine)
    return text


def _check() -> None:
    assert for_voice("LOL", "turbo") == "[laugh]"
    assert for_voice("lmao", "turbo") == "[laugh]"
    assert for_voice("LOL", "zonos") == "ha ha"
    assert for_voice("LMAO!", "zonos") == "ha ha ha!"
    assert for_voice("IMHO", "turbo") == "in my humble opinion"
    assert for_voice("imho, this is fine", "plain") == "in my humble opinion, this is fine"
    assert for_voice("lollipop", "turbo") == "lollipop"
    assert for_voice("Hello :)", "turbo") == "Hello [chuckle]"
    assert for_voice("Hi :]", "flash") == "Hi [giggle]"
    assert for_voice(":smile:", "zonos") == "heh"
    assert for_voice(":lol:", "turbo") == "[laugh]"
    assert for_voice(":cry:", "nano") == "[crying]"
    assert for_voice("WTF", "zonos") == "what the heck"
    assert for_voice("See LOL IMHO", "plain") == "See ha ha in my humble opinion"
    assert "L" != for_voice("LOL", "zonos")
    assert for_voice("[laugh]", "turbo") == "[laugh]"
    assert for_voice(for_voice("LOL", "turbo"), "turbo") == "[laugh]"
    assert for_voice("haha", "flash") == "[laughter]"
    assert for_voice("hahaha", "flash") == "[guffaw]"
    assert for_voice("hahaha", "turbo") == "[laugh]"
    assert for_voice("hehehe", "zonos") == "ha ha ha"
    assert for_voice("hahaa", "turbo") == "hahaa"
    assert for_voice("C#", "turbo") == "C sharp"
    assert for_voice("C++", "turbo") == "C plus plus"
    assert for_voice("C+", "turbo") == "C plus"
    assert for_voice("don't", "turbo") == "do not"
    assert for_voice("don’t", "turbo") == "do not"
    assert for_voice("it’s", "turbo") == "it is"
    assert for_voice("I’m", "turbo") == "I am"
    assert for_voice("we’re late", "plain") == "we are late"
    assert "it s" not in for_voice("it’s late", "turbo")
    assert for_voice("dontt", "plain") == "do not"
    assert for_voice("face-book", "turbo") == "facebook"
    assert for_voice("Facebook's", "turbo") == "Facebooks"
    assert for_voice("face-book's page", "turbo") == "facebooks page"
    assert "face book" not in for_voice("facebook's face-book", "turbo")
    assert for_voice("I don't know LOL", "plain") == "I do not know ha ha"
    cleaned, notes = prepare("Use C# and don't ship face-book.", "turbo")
    assert cleaned == "Use C sharp and do not ship facebook."
    assert notes[0].startswith("C#")
    assert any("don't" in note for note in notes)
    assert any("face-book" in note for note in notes)
    assert for_voice(for_voice("don't", "turbo"), "turbo") == "do not"


if __name__ == "__main__":
    _check()
    print("voice text ok")
