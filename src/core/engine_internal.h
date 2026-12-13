#ifndef DOLL_ENGINE_INTERNAL_H
#define DOLL_ENGINE_INTERNAL_H

#include "doll_engine.h"

#include <pthread.h>

#define DOLL_RATE 48000
#define DOLL_VOICES 16
#define DOLL_NAME 64
#define DOLL_MAX 64
#define DOLL_WAV_MAX (64 * 1024 * 1024)
#define DOLL_TEXT_MAX 64
#define DOLL_TEXT_LEN 1024
#define DOLL_CHAT_MAX 32
#define DOLL_CHAT_LEN 240
#define DOLL_PARCEL_MAX 16
#define DOLL_PARAMS 256
#define DOLL_PART 24
#define DOLL_ANIM 32
#define DOLL_ATTACH 32
#define DOLL_HOLD 8
#define DOLL_REGION_METERS 256

typedef struct Voice {
    int used;
    char name[DOLL_NAME];
    int16_t* pcm;
    int frames;
    int channels;
    int rate;
    double cursor;
    int loop;
    int playing;
    float gain;
} Voice;

typedef struct Doll {
    int used;
    int wrote;
    char name[DOLL_NAME];
    float x, y, z;
    float rx, ry, rz;
    float sx, sy, sz;
    char stance[16];
    char anim[DOLL_ANIM];
    int anim_pri;
    /* Attachment. Empty point means the row is in stage space.
       Once set, x/y/z and rx/ry/rz are the extra local offset from that
       point. attach_bone and ax/ay/az are the Bento joint and the point's
       rest offset (height 1). holds is "", "left", "right", or "both".
       Hand targets live on the wearer. */
    char attach[DOLL_ATTACH];
    int attach_bone;
    float ax, ay, az;
    char holds[DOLL_HOLD];
    int hand_left;
    int hand_right;
    float hlx, hly, hlz;
    float hrx, hry, hrz;
    float lean, sway, bob;
    int param_id[DOLL_PARAMS];
    float param_v[DOLL_PARAMS];
    int param_n;
    char hair[DOLL_PART];
    char top[DOLL_PART];
    char bottom[DOLL_PART];
    char shoes[DOLL_PART];
    char face[DOLL_PART];
} Doll;

typedef struct TextItem {
    int used;
    char id[DOLL_NAME];
    char body[DOLL_TEXT_LEN];
    int space;
    float x, y, z;
} TextItem;

typedef struct Parcel {
    int used;
    char name[DOLL_NAME];
    float x, y, w, h;
} Parcel;

typedef struct ChatLine {
    char channel[16];
    char who[DOLL_NAME];
    char text[DOLL_CHAT_LEN];
} ChatLine;

struct DollEngine {
    pthread_mutex_t lock;
    Voice voices[DOLL_VOICES];
    Doll dolls[DOLL_MAX];
    TextItem texts[DOLL_TEXT_MAX];
    Parcel parcels[DOLL_PARCEL_MAX];
    ChatLine chat[DOLL_CHAT_MAX];
    int chat_n;
    int chat_head;
    char region[DOLL_NAME];
    float cam_x, cam_y, cam_z, cam_yaw, cam_pitch;
};

void doll_voices_free(DollEngine* engine);

#endif
