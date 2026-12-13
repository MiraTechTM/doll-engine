#include "engine_internal.h"

#include <ctype.h>
#include <stdio.h>
#include <string.h>

static int doll_name_ok(const char* name) {
    size_t n;
    size_t i;
    if (!name) return 0;
    n = strlen(name);
    if (n == 0 || n >= DOLL_NAME) return 0;
    for (i = 0; i < n; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!(isalnum(c) || c == '_' || c == '-' || c == '.')) return 0;
    }
    return 1;
}

static int token_ok(const char* name, size_t cap) {
    size_t n;
    size_t i;
    if (!name) return 0;
    n = strlen(name);
    if (n == 0 || n >= cap) return 0;
    for (i = 0; i < n; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!(isalnum(c) || c == '_' || c == '-' || c == '.')) return 0;
    }
    return 1;
}

static Doll* find_doll(DollEngine* engine, const char* name) {
    int i;
    if (!doll_name_ok(name)) return NULL;
    for (i = 0; i < DOLL_MAX; i++) {
        if (engine->dolls[i].used && strcmp(engine->dolls[i].name, name) == 0) return &engine->dolls[i];
    }
    return NULL;
}

static Doll* free_doll(DollEngine* engine) {
    int i;
    for (i = 0; i < DOLL_MAX; i++) {
        if (!engine->dolls[i].used) return &engine->dolls[i];
    }
    return NULL;
}

static void doll_reset(Doll* doll, const char* name) {
    memset(doll, 0, sizeof *doll);
    doll->used = 1;
    memcpy(doll->name, name, strlen(name) + 1);
    doll->sx = 1.f;
    doll->sy = 1.f;
    doll->sz = 1.f;
    memcpy(doll->stance, "ground", 7);
    doll->anim_pri = -1;
}

/* Caller holds the lock. */
static Doll* insert_doll(DollEngine* engine, const char* name) {
    Doll* doll = find_doll(engine, name);
    if (doll) return doll;
    doll = free_doll(engine);
    if (!doll) return NULL;
    doll_reset(doll, name);
    return doll;
}

int doll_engine_doll_spawn(DollEngine* engine, const char* name) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        doll = free_doll(engine);
        if (!doll) {
            pthread_mutex_unlock(&engine->lock);
            return -1;
        }
        doll_reset(doll, name);
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

void doll_engine_doll_despawn(DollEngine* engine, const char* name) {
    Doll* doll;
    if (!engine) return;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (doll) memset(doll, 0, sizeof *doll);
    pthread_mutex_unlock(&engine->lock);
}

int doll_engine_doll_count(DollEngine* engine) {
    int count = 0;
    int i;
    if (!engine) return 0;
    pthread_mutex_lock(&engine->lock);
    for (i = 0; i < DOLL_MAX; i++) {
        if (engine->dolls[i].used) count++;
    }
    pthread_mutex_unlock(&engine->lock);
    return count;
}

int doll_engine_doll_wrote(DollEngine* engine, const char* name) {
    Doll* doll;
    int wrote = 0;
    if (!engine) return 0;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (doll) wrote = doll->wrote;
    pthread_mutex_unlock(&engine->lock);
    return wrote;
}

int doll_engine_doll_place(DollEngine* engine, const char* name, float x, float y, float z, float rx, float ry,
                           float rz, float sx, float sy, float sz) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if ((doll->wrote & DOLL_WROTE_POS) == 0) {
        doll->x = x;
        doll->y = y;
        doll->z = z;
    }
    if ((doll->wrote & DOLL_WROTE_ROT) == 0) {
        doll->rx = rx;
        doll->ry = ry;
        doll->rz = rz;
    }
    if ((doll->wrote & DOLL_WROTE_SCALE) == 0) {
        doll->sx = sx;
        doll->sy = sy;
        doll->sz = sz;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_set_pos(DollEngine* engine, const char* name, float x, float y, float z) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    doll->x = x;
    doll->y = y;
    doll->z = z;
    doll->wrote |= DOLL_WROTE_POS;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_set_rot(DollEngine* engine, const char* name, float rx, float ry, float rz) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    doll->rx = rx;
    doll->ry = ry;
    doll->rz = rz;
    doll->wrote |= DOLL_WROTE_ROT;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_set_scale(DollEngine* engine, const char* name, float sx, float sy, float sz) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    doll->sx = sx;
    doll->sy = sy;
    doll->sz = sz;
    doll->wrote |= DOLL_WROTE_SCALE;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_set_stance(DollEngine* engine, const char* name, const char* stance) {
    Doll* doll;
    size_t n;
    if (!engine || !stance || !stance[0]) return -1;
    n = strlen(stance);
    if (n >= sizeof((Doll*)0)->stance) return -1;
    if (!doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    memcpy(doll->stance, stance, n + 1);
    doll->wrote |= DOLL_WROTE_STANCE;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_get(DollEngine* engine, const char* name, float pos[3], float rot[3], float scale[3]) {
    Doll* doll;
    if (!engine) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (pos) {
        pos[0] = doll->x;
        pos[1] = doll->y;
        pos[2] = doll->z;
    }
    if (rot) {
        rot[0] = doll->rx;
        rot[1] = doll->ry;
        rot[2] = doll->rz;
    }
    if (scale) {
        scale[0] = doll->sx;
        scale[1] = doll->sy;
        scale[2] = doll->sz;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_stance(DollEngine* engine, const char* name, char* dst, int dst_len) {
    Doll* doll;
    if (!engine || !dst || dst_len < 2) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    snprintf(dst, (size_t)dst_len, "%s", doll->stance);
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_anim_set(DollEngine* engine, const char* name, const char* clip, int priority) {
    Doll* doll;
    size_t n;
    if (!engine || !token_ok(clip, DOLL_ANIM) || !doll_name_ok(name)) return -1;
    n = strlen(clip);
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (doll->anim_pri >= 0 && priority < doll->anim_pri) {
        pthread_mutex_unlock(&engine->lock);
        return 0;
    }
    memcpy(doll->anim, clip, n + 1);
    doll->anim_pri = priority;
    doll->wrote |= DOLL_WROTE_ANIM;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_anim_get(DollEngine* engine, const char* name, char* clip, int clip_len, int* priority) {
    Doll* doll;
    if (!engine) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (clip && clip_len > 0) snprintf(clip, (size_t)clip_len, "%s", doll->anim);
    if (priority) *priority = doll->anim_pri;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}
