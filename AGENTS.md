# doll-engine

The doll table, the mixer, text, the region, packs, and speech. C in `src/core`. The C++ class in `include/doll/engine.hpp` only forwards.

- Do not include Qt. Do not open a window or an audio device. The caller pulls `doll_engine_mix`.
- Do not host scripts here. A `ds` call is implemented in `doll-runtime` and, when it changes the world, forwarded to a function in `doll_engine.h`.
- Chatterbox lives in `speech/`. It is the voice, the same place it lived in Doll_org. Do not vendor `.venv` or Hugging Face weights. Do not move `speak.py` into `doll/scripts`. Cache goes to the launching user's home (`$DOLL_CACHE`, else `~/.cache/MiraTech/Doll`). Do not write it into this tree.
- Stage space and region space are not converted. See `../docs/frames.md`.
- `place` skips channels with a `DOLL_WROTE_*` bit. A loop that is already playing keeps its cursor.
- Caps live in `src/core/engine_internal.h`. Change one in the header, the README table, and a test together.
- Shaders in `shaders/` are the Vulkan contract. `make test` does not compile them.
- The rig and `src/vk` return from `Doll_org/doll-engine/src/` as readers of this table. They do not grow a second doll array.

`make test` is the check.
