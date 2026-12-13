# doll-engine

The doll table, the mixer, text, the region, packs, and speech. C in `src/core`. The C++ class in `include/doll/engine.hpp` only forwards.

- Do not include Qt. Do not open a window or an audio device. The caller pulls `doll_engine_mix`.
- Do not host scripts here. A `ds` call is implemented in `doll-runtime` and, when it changes the world, forwarded to a function in `doll_engine.h`.
- Chatterbox lives in `speech/`. It is the voice. Do not vendor `.venv` or Hugging Face weights. Do not move `speak.py` into `doll/scripts`. Cache goes to the launching user's home (`$DOLL_CACHE`, else `~/.cache/MiraTech/Doll`). Do not write it into this tree.
- Stage space and region space are not converted. See `../docs/frames.md`.
- `place` skips channels with a `DOLL_WROTE_*` bit. A loop that is already playing keeps its cursor.
- Caps live in `src/core/engine_internal.h`. Change one in the header, the README table, and a test together.
- Shaders in `shaders/` are the Vulkan contract. `make test` does not compile them.
- The body is the Bento skeleton in `src/core/skeleton.c`. 133 deform joints and 26 fitted-mesh volumes, public Second Life names. 49 attachment points. `doll_engine_doll_attach` stores the joint on the worn row. Do not replace that table with a short name list, and do not add a second joint array when the mesh returns.
- The mesh, the pose, and `src/vk` land as readers of this table and of `skeleton.c`. They do not grow a second doll array. Attachment, which hands a piece claims, the planted hand targets, and the pose lean live on that same row.

`make test` is the check.
