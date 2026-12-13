# speech

Python voice for the engine. Chatterbox lives in this directory. It is the voice, the same place it lived in Doll_org. The studio starts `speak.py --serve` and reads the lines in `README.md`.

- Do not vendor `.venv` or Hugging Face weights. Chatterbox comes from pip (`requirements.txt`). The venv is `doll-engine/speech/.venv`, or `$DOLL_PYTHON`. Doll_org's `.venv` is a symlink to `/home/andreas/chatterbox-tts/venv`. This user cannot read that directory. Do not reuse the symlink.
- Do not move these scripts into `doll/scripts`.
- Preview is Zonos3-Mini. Generate is the model the client picked. Pace stays turbo 1×, flash 2×, nano 3×, zonos 1× unless a measured run changes this README and the site together.
- A new backend prints the same protocol: `NOTE`, `PREP`, `PACE`, `SPEAK`, `BLOCK`, `WAV`, `ERROR`, `READY`.
- Reference clips are `doll-assets/voices`. They are not cleared for redistribution. See `doll-assets/NOTICE`.
