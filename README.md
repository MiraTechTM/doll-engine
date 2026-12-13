# Doll engine

The core. C, with a thin C++ face. No window, no Qt, no audio device.

It owns dolls, the mixer, on-screen and world text, one region, parcels, a chat ring, a camera, and appearance packs. Speech is the Python package in [speech/](speech). A caller pulls `doll_engine_mix`. Scripts do not store the dolls. The runtime does not store them either.

```
make
make test
```

`make test` runs `test_doll`, `test_scene` against `../doll-assets/packs/mira`, and `test_cpp`. Expected lines: `doll ok`, `scene ok`, `cpp ok`.

Headers:

| Header | Who includes it |
| --- | --- |
| `include/doll_engine.h` | C and C++ callers |
| `include/doll/engine.hpp` | C++ callers that want `doll::Engine` |
| `src/core/engine_internal.h` | The `.c` files in this package |

## Layout

| File | Job |
| --- | --- |
| `src/core/engine.c` | Create, destroy, the lock |
| `src/core/doll.c` | Doll table, wrote-bits, animation |
| `src/core/sound.c` | WAV load, voices, mix |
| `src/core/text.c` | Screen and world text |
| `src/core/world.c` | Region, parcels, camera, chat |
| `src/core/pack.c` | Wearable XML and starter-pack directories |
| `shaders/` | The Vulkan contract. Not compiled by `make test` |
| `speech/` | Chatterbox and Zonos. See [speech/README.md](speech/README.md) |

The public functions return `0` on success and a non-zero code on failure, except the `void` calls (`destroy`, `stop`, `mix`, `despawn`, `text_clear`).

## Caps

Named in `engine_internal.h`. Raise one only with a test that needs the new number, and update this table.

| Constant | Value | Meaning |
| --- | --- | --- |
| `DOLL_RATE` | 48000 | Mix rate, Hz |
| `DOLL_VOICES` | 16 | Simultaneous clips |
| `DOLL_MAX` | 64 | Dolls |
| `DOLL_NAME` | 64 | Name buffer, including the NUL |
| `DOLL_WAV_MAX` | 64 MiB | One loaded clip |
| `DOLL_TEXT_MAX` | 64 | Text items |
| `DOLL_TEXT_LEN` | 1024 | Text body |
| `DOLL_CHAT_MAX` | 32 | Chat ring |
| `DOLL_CHAT_LEN` | 240 | One chat line |
| `DOLL_PARCEL_MAX` | 16 | Parcels |
| `DOLL_PARAMS` | 256 | Wearable params on one doll |
| `DOLL_REGION_METERS` | 256 | OpenSim region size |

Names are tokens of `[A-Za-z0-9_.-]`, such as `mira` or `mira.coffee`. Spawn of a name that is already there keeps that doll and returns success.

## Dolls

Stage space is this table. The numbers scripts already use stay as they are. Region space is the 256 m sim. Those two frames are not converted here. See [../docs/frames.md](../docs/frames.md).

| Call | Effect |
| --- | --- |
| `doll_engine_doll_spawn` / `despawn` | Add or remove a row |
| `doll_engine_doll_set_pos` / `set_rot` / `set_scale` / `set_stance` | Script write. Sets the matching `DOLL_WROTE_*` bit |
| `doll_engine_doll_place` | Stage write. Skips every channel whose bit is set |
| `doll_engine_doll_get` / `doll_stance` / `doll_wrote` | Read back. Null outs are skipped |
| `doll_engine_anim_set` | Higher priority keeps the clip. Equal priority replaces it. Unset priority is `-1`. System stand is `0`. Returns success when a higher clip holds |
| `doll_engine_anim_get` | Clip name and priority |

Wrote-bits: `DOLL_WROTE_POS` 1, `ROT` 2, `SCALE` 4, `STANCE` 8, `ANIM` 16.

A new doll starts at the origin, scale `1, 1, 1`, empty stance, no animation.

## Mixer

`doll_engine_rate` is 48000. `doll_engine_mix` writes `frames` interleaved stereo `int16` samples. The engine does not open a device.

`doll_engine_load_wav` reads PCM16, mono or stereo. Loading a name that is already loaded keeps the clip. `doll_engine_play` starts it. `loop` is 0 or 1. A clip that is already playing keeps its cursor. `gain` is linear, about `1` for full scale. The runtime uses `0.55` for a loop and `1` for a one-shot.

`doll_engine_stop` ends one name. `doll_engine_stop_all` ends every voice. `doll_engine_playing` and `doll_engine_cursor` read the voice.

## Text

`doll_engine_text_set` stores a string the picture will draw.

| `space` | Constant | Coordinates |
| --- | --- | --- |
| 0 | `DOLL_TEXT_SCREEN` | `x`, `y` in 0..1 |
| 1 | `DOLL_TEXT_WORLD` | `x`, `y`, `z` in stage space |

The same id replaces the old item. `doll_engine_text_clear` removes one id. `doll_engine_text_at` reads by index.

## World

`doll_engine_region_set` names the one local region. The default name is `doll`. `doll_engine_region_meters` returns 256.

`doll_engine_parcel_set` stores an axis-aligned rectangle in region meters. The same name replaces the old rectangle. `doll_engine_parcel_at` returns the smallest parcel that contains the point, or the region name when none does.

`doll_engine_camera_set` stores `x, y, z, yaw, pitch` in stage space. `doll_engine_camera_get` writes five floats.

`doll_engine_say` appends a line. `channel` is `say`, `whisper`, or `shout`. The ring holds 32 lines. `doll_engine_chat_at` reads one.

## Packs

`doll_engine_pack_load(engine, doll, path)` reads OpenSim-like wearable XML, or a directory of those files. It stores param `id` / `value` pairs (up to 256) and the doll map: hair, top, bottom, shoes, face. The Mira pack is `doll-assets/packs/mira`. Hair there is `long`, the top is `blouse`, and param 33 is about `0.50`.

`doll_engine_pack_param` reads one stored param. `doll_engine_pack_part` reads one map key.

The XML this loader accepts is the starter-pack shape already in `packs/`: a wearable with `<param id="..." value="..."/>` entries and the named parts. A mesh file inside a pack is the rig's job, in the next iteration.

## C++ face

`doll::Engine` in `include/doll/engine.hpp` owns a `DollEngine` unless it was constructed with an existing pointer. It is not copyable. Methods forward to the C API and take `std::string` for names. `get()` returns the pointer for a call the wrapper does not wrap yet. Add a method when a second caller needs it. Do not grow a parallel state machine in the class.

```cpp
doll::Engine engine;
engine.spawn("mira");
engine.setPos("mira", -0.62f, 0.16f, 0.f);
engine.text2d("title", "Doll", 0.08f, 0.08f);
```

## Shaders

| File | Contract |
| --- | --- |
| `skin.vert`, `skin.frag` | Skinned mesh. Up to four weights. The old pipeline compiled these |
| `particle.frag` | Particles |
| `text2d.vert`, `text2d.frag` | Screen text from the text table |
| `text3d.vert`, `text3d.frag` | World text from the text table |

They are source. SPIR-V is produced when the Vulkan pass lands. See [../docs/iteration.md](../docs/iteration.md).

## Speech

Python 3.10 or newer. Protocol, models, and environment variables: [speech/README.md](speech/README.md).

The studio starts `speak.py --serve`. Stdout is `NOTE`, `PREP`, `PACE`, `SPEAK`, `BLOCK`, `WAV`, `ERROR`, `READY`. Turbo is 1×, Flash is 2×, Nano is 3×, Zonos3-Mini is 1×. Preview always uses Zonos. Weights download from Hugging Face into the user cache. They are not in this tree. Do not vendor `.venv`.

`DOLL_PYTHON` selects the interpreter. `DOLL_CACHE` moves the cache. The default cache is `$XDG_CACHE_HOME/MiraTech/Doll`, else `~/.cache/MiraTech/Doll`.

## What stays out of this library

Qt, the window, the audio device, the script compiler, the page parser, project folders, and a second copy of the doll table. The rig and the Vulkan draw come back as readers of this table, in `src/` beside `core/`, with the C API in front of them. The old files are under `Doll_org/doll-engine/src/rig/` and `src/vk/`.

## License

MIT. See [LICENSE](LICENSE). Chatterbox is Resemble AI's MIT program, installed from PyPI.
