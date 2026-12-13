# speech

Python voice for the engine. Chatterbox lives in this directory. It is the voice. The studio starts `speak.py --serve` and reads the lines in `README.md`.

- Do not vendor `.venv` or Hugging Face weights. Chatterbox comes from pip (`requirements.txt`). The venv is `doll-engine/speech/.venv`, or `$DOLL_PYTHON`. Do not point that venv at another user's home. `/home/andreas/chatterbox-tts/venv` is not readable here. Do not symlink to it.
- Do not move these scripts into `doll/scripts`.
- Preview is Zonos3-Mini. Generate is the model the client picked. Pace stays turbo 1×, flash 2×, nano 3×, zonos 1× unless a measured run changes this README and the site together.
- A new backend prints the same protocol: `NOTE`, `PREP`, `PACE`, `SPEAK`, `BLOCK`, `WAV`, `ERROR`, `READY`. `BLOCK`'s last field is the chapter wav path.
- A chapter is one wav under `$DOLL_CACHE/speech/chapters/`. The take is those files joined. A stored chapter is not spoken again and is not written again. Editing one chapter changes that chapter's key. The other files stay. `fresh` is the indexes to speak again when the words did not change. Do not join the page by holding every sample in one array. Do not drop the chapter files to simplify a take.
- Reference clips are `doll-assets/voices`. They are not cleared for redistribution. See `doll-assets/NOTICE`.
