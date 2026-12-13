#ifndef DOLL_ENGINE_H
#define DOLL_ENGINE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Doll engine core. C, no window, no Qt, no audio device.
   The engine owns dolls, the mixer, on-screen and world text, the
   region, and appearance packs. Chatterbox lives in speech/ and is the voice. A caller
   pulls doll_engine_mix. Scripts do not store the dolls.

   Stage space is the doll table: the numbers scripts already use.
   Region space is a 256 meter sim, Z up, X east, Y north. Those two
   frames are not converted here. See docs in the engine README. */

typedef struct DollEngine DollEngine;

DollEngine* doll_engine_create(void);
void doll_engine_destroy(DollEngine* engine);

/* Mix rate in Hz. Stereo, two int16 samples per frame. */
int doll_engine_rate(const DollEngine* engine);

/* Load PCM16 WAV (mono or stereo) under a short name. 0 on success.
   Loading a name that is already loaded keeps the clip. */
int doll_engine_load_wav(DollEngine* engine, const char* name, const char* path);

/* Start a clip. loop is 0 or 1. A clip that is already playing keeps its cursor.
   gain is linear, about 1 for full scale. */
int doll_engine_play(DollEngine* engine, const char* name, int loop, float gain);
void doll_engine_stop(DollEngine* engine, const char* name);
void doll_engine_stop_all(DollEngine* engine);
int doll_engine_playing(DollEngine* engine, const char* name);
double doll_engine_cursor(DollEngine* engine, const char* name);

/* Write `frames` interleaved stereo frames at doll_engine_rate. */
void doll_engine_mix(DollEngine* engine, int16_t* dst, int frames);

/* Dolls. Names are tokens such as "mira" or "mira.coffee".
   Spawn keeps a doll that is already there. 0 on success. */
int doll_engine_doll_spawn(DollEngine* engine, const char* name);
void doll_engine_doll_despawn(DollEngine* engine, const char* name);
int doll_engine_doll_count(DollEngine* engine);

/* Bits set by a script write. The stage leaves those channels alone. */
enum {
    DOLL_WROTE_POS = 1,
    DOLL_WROTE_ROT = 2,
    DOLL_WROTE_SCALE = 4,
    DOLL_WROTE_STANCE = 8,
    DOLL_WROTE_ANIM = 16
};

int doll_engine_doll_wrote(DollEngine* engine, const char* name);

/* Stage write. A channel a script already wrote stays as the script left it.
   0 on success. */
int doll_engine_doll_place(DollEngine* engine, const char* name, float x, float y, float z, float rx,
                           float ry, float rz, float sx, float sy, float sz);

/* Script write. Marks the doll so the stage keeps this pose. */
int doll_engine_doll_set_pos(DollEngine* engine, const char* name, float x, float y, float z);
int doll_engine_doll_set_rot(DollEngine* engine, const char* name, float rx, float ry, float rz);
int doll_engine_doll_set_scale(DollEngine* engine, const char* name, float sx, float sy, float sz);
int doll_engine_doll_set_stance(DollEngine* engine, const char* name, const char* stance);

/* 0 on success. Null outs are skipped. Stance is copied into dst. */
int doll_engine_doll_get(DollEngine* engine, const char* name, float pos[3], float rot[3], float scale[3]);
int doll_engine_doll_stance(DollEngine* engine, const char* name, char* dst, int dst_len);

/* Animation. A higher priority keeps the clip. Equal priority replaces it.
   Priority 0 is the system stand. An unset doll has priority -1.
   0 on success, including when a higher clip holds. */
int doll_engine_anim_set(DollEngine* engine, const char* name, const char* clip, int priority);
int doll_engine_anim_get(DollEngine* engine, const char* name, char* clip, int clip_len, int* priority);

/* Second Life / OpenSim Bento skeleton. DOLL_JOINTS is 133 deform joints
   plus 26 fitted-mesh collision volumes. Height 1 is the public rest pose,
   meters, Z up, +X faces the camera, +Y is the body's left.
   Indices 0..62 are the skin order (mPelvis is 0). The skin
   uniform holds DOLL_SKIN_JOINTS matrices. A worn piece does not need a
   slot in that uniform: it parents to one attachment point. */
#define DOLL_DEFORM_JOINTS 133
#define DOLL_VOLUME_JOINTS 26
#define DOLL_JOINTS (DOLL_DEFORM_JOINTS + DOLL_VOLUME_JOINTS)
#define DOLL_SKIN_JOINTS 64
#define DOLL_ATTACH_POINTS 49

int doll_engine_joint_count(void);
/* Index, or -1. */
int doll_engine_joint_find(const char* name);
/* Name, parent (-1 at the root), and local translation at height 1.
   Null outs are skipped. 0 on success. */
int doll_engine_joint_at(int index, char* name, int name_len, int* parent, float pos[3]);
/* Rest rotation in degrees (the viewer rot attribute) and rest scale.
   volume is 1 for a fitted-mesh collision volume. Null outs are skipped. */
int doll_engine_joint_rest(int index, float rot[3], float scale[3], int* volume);
/* Bind-pose origin. Deform rest rotations are identity, so this walks
   local translations. out is x, y, z. 0 on success. */
int doll_engine_joint_bind(int index, float height, float out[3]);

int doll_engine_attach_count(void);
int doll_engine_attach_find(const char* name);
/* Bone index and the point's rest offset in that bone's frame, height 1. */
int doll_engine_attach_at(int index, char* name, int name_len, int* bone, float offset[3]);
/* 0 none, 1 left, 2 right, 3 both, -1 unknown point. */
int doll_engine_attach_claim(const char* name);

/* Attachment point on a worn piece (a doll named wearer.prop).
   The name is a public viewer point: Skull, Left Eyeball, Right Hand,
   Left Ring Finger, Tail Base, Groin, and the rest of the table in
   src/core/skeleton.c. Both Hands is the chest carry. Back is the Spine
   strap. Left Hand, Right Hand, and Both Hands also claim those hands.
   0 on success. -2 when the hand is already claimed. -1 otherwise.
   After a successful attach, the row stores the bone and the point's
   rest offset. pos and rot on that row stay the extra local offset from
   the point. They are not converted into stage space here. */
int doll_engine_doll_attach(DollEngine* engine, const char* name, const char* point);
/* hands is "left", "right", "both", or "none". Same return codes as attach. */
int doll_engine_doll_hold(DollEngine* engine, const char* name, const char* hands);
int doll_engine_doll_attach_get(DollEngine* engine, const char* name, char* point, int point_len, char* holds,
                                int holds_len);
/* Bone and rest offset stored by the last successful attach. -1 when the
   row has no point. offset is height 1, in the bone frame. */
int doll_engine_doll_attach_joint(DollEngine* engine, const char* name, int* bone, float offset[3]);

/* Plant one hand on the wearer. side is "left" or "right".
   A worn piece may plant a hand only when it claims that side.
   The wearer itself may plant either hand. The target is stored on the wearer.
   x, y, z are in the body frame the rig will solve toward. */
int doll_engine_hand_set(DollEngine* engine, const char* name, const char* side, float x, float y, float z);
int doll_engine_hand_get(DollEngine* engine, const char* name, const char* side, float out[3]);

/* Extra pose the rig blends on the body. lean and sway are radians
   (forward, and toward the body's left). bob is a height in stage units.
   This is not stage rotation and place does not touch it. */
int doll_engine_doll_set_pose(DollEngine* engine, const char* name, float lean, float sway, float bob);
int doll_engine_doll_pose(DollEngine* engine, const char* name, float out[3]);

/* Text the picture draws. space 0 is the screen (x, y in 0..1).
   space 1 is the world (x, y, z in stage space). */
enum { DOLL_TEXT_SCREEN = 0, DOLL_TEXT_WORLD = 1 };

int doll_engine_text_set(DollEngine* engine, const char* id, const char* text, int space, float x, float y,
                         float z);
int doll_engine_text_count(const DollEngine* engine);
int doll_engine_text_at(const DollEngine* engine, int index, char* id, int id_len, char* text, int text_len,
                        int* space, float pos[3]);
void doll_engine_text_clear(DollEngine* engine, const char* id);

/* One local region. OpenSim size, in meters. */
int doll_engine_region_meters(void);
int doll_engine_region_set(DollEngine* engine, const char* name);
int doll_engine_region_name(const DollEngine* engine, char* dst, int dst_len);

/* A parcel is an axis-aligned rectangle in region meters.
   The same name replaces the old rectangle. */
int doll_engine_parcel_set(DollEngine* engine, const char* name, float x, float y, float w, float h);
/* The smallest parcel that contains the point. The region name when none does. */
int doll_engine_parcel_at(const DollEngine* engine, float x, float y, char* dst, int dst_len);

/* Camera in stage space. out is x, y, z, yaw, pitch. */
int doll_engine_camera_set(DollEngine* engine, float x, float y, float z, float yaw, float pitch);
int doll_engine_camera_get(const DollEngine* engine, float out[5]);

/* A line a doll said. channel is "say", "whisper", or "shout". */
int doll_engine_say(DollEngine* engine, const char* channel, const char* who, const char* text);
int doll_engine_chat_count(const DollEngine* engine);
int doll_engine_chat_at(const DollEngine* engine, int index, char* channel, int channel_len, char* who, int who_len,
                        char* text, int text_len);

/* OpenSim wearable XML, or a directory of those files (a starter pack).
   Reads param id/value pairs and the doll map (hair, top, bottom, shoes, face). */
int doll_engine_pack_load(DollEngine* engine, const char* doll, const char* path);
int doll_engine_pack_count(const DollEngine* engine, const char* doll);
int doll_engine_pack_param(const DollEngine* engine, const char* doll, int index, int* id, float* value);
int doll_engine_pack_part(const DollEngine* engine, const char* doll, const char* key, char* dst, int dst_len);

#ifdef __cplusplus
}
#endif

#endif
