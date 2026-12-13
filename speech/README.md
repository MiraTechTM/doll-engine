# Speech

The engine's voice. Python 3.10 or newer. The same scripts run wherever that interpreter runs.

The studio starts `speak.py --serve` and leaves the process up. The model stays loaded. A different model unloads it. Stdout is the protocol the studio reads:

```
NOTE <text>
PREP <index> <total> <description>
PREP done
PACE <factor> <chars>
SPEAK <index> <total> <label> <chars> <speaker> <text>
BLOCK <index> <start> <end> <speaker>
WAV <path>
ERROR <text>
READY
```

`PACE` is how many seconds of speech the model writes per second of compute, against Chatterbox Turbo. Turbo and Zonos3-Mini are 1. Flash is 2. Nano is 3.

A cue file is paragraphs that start with `@name` and a chapter index. `@` is the speaker. A markdown page is the same chapters: `[@Name]` then the words, and `[&sound seconds]` is silence. A line `&sound index` is silence for that audience cue. The studio plays the wav on that window. A plain script is one voice.

A stored line is spoken again only when its text or the reference clip changes. The stored clip is the bare speech. Assembly closes the holes, so a pause the model left in the file does not play. Each chapter is stored as its own wav when that chapter is spoken. The take is those files joined. A stored chapter is not spoken again and is not written again. Editing one chapter changes that chapter's key. The other chapter files stay and are joined into the take. `BLOCK`'s last field is the chapter wav path. The client builds that chapter's picture segment from it. A long page continues from the last finished chapter.

## Install

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

An install that already exists can be linked instead of copied. A virtualenv is not source, and copying one breaks the paths inside it.

```
ln -s ~/chatterbox-tts/venv .venv
```

Chatterbox Turbo, the original Chatterbox weights, and Chatterbox Flash download from Hugging Face the first time they speak. The weights are not in this tree. `DOLL_PYTHON` points the studio at another interpreter. When it is unset, the studio uses `.venv/bin/python` here.

## Files

| File | What it does |
| --- | --- |
| `speak.py` | The server the studio talks to. Chatterbox Turbo, Nano, Flash, and Zonos3-Mini. |
| `voice_text.py` | Cleans a line before it is spoken. |
| `audio_level.py` | Puts each line at the same loudness. |
| `sing.py` | The old song scorer. The page no longer calls it. |
| `voice_bank.py` | Builds `timbre-<id>.wav` and `sample-<id>.wav` under `~/.cache/MiraTech/Doll/voices/`. |
| `xtts.py` | The older Coqui XTTS path. It is not what Generate uses. |
| `generic_voices.py` | espeak-ng lines for the generated dolls. |
| `background_loops.py` | Writes rain, hearth, night, and cafe into `doll-assets/loops`. |
| `audience_sounds.py` | Writes applause, cheers, boos, laugh, drumroll, and rimshot into `doll-assets/sounds`. |
| `places.py` | Finds the client, the assets, and Zonos from this directory. |

Zonos3-Mini stays with the studio, in `doll/.tools/ZONOS3-Mini`. `DOLL_ZONOS` and `DOLL_ZONOS_MODEL` override that. Preview always uses Zonos. Generate uses the model chosen in Settings.

`DOLL_CACHE` moves the speech cache. The default is `$XDG_CACHE_HOME/MiraTech/Doll`, else `~/.cache/MiraTech/Doll`. `DOLL_ASSETS` is the asset pack. The default is the sibling `doll-assets` directory. Reference clips are `doll-assets/voices/<id>.wav`.

## License

This package is MIT, with the rest of Doll Engine. Chatterbox is Resemble AI's MIT program, installed from PyPI, and it is not vendored here.
