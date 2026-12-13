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
    doll->attach_bone = -1;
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

static int point_known(const char* point) {
    if (!point || !point[0] || strlen(point) >= DOLL_ATTACH) return 0;
    return doll_engine_attach_find(point) >= 0;
}

/* 0 none, 1 left, 2 right, 3 both, -1 unknown. */
static int hold_bits(const char* holds) {
    if (!holds || !holds[0] || strcmp(holds, "none") == 0) return 0;
    if (strcmp(holds, "left") == 0) return 1;
    if (strcmp(holds, "right") == 0) return 2;
    if (strcmp(holds, "both") == 0) return 3;
    return -1;
}

static const char* hold_name(int bits) {
    if (bits == 1) return "left";
    if (bits == 2) return "right";
    if (bits == 3) return "both";
    return "";
}

static void wearer_name(const char* name, char* dst, int cap) {
    const char* dot = strchr(name, '.');
    size_t n = dot ? (size_t)(dot - name) : strlen(name);
    if (cap < 2) return;
    if (n >= (size_t)cap) n = (size_t)cap - 1;
    memcpy(dst, name, n);
    dst[n] = 0;
}

static int worn_by(const char* name, const char* wearer) {
    size_t n;
    if (!name || !wearer || !wearer[0]) return 0;
    n = strlen(wearer);
    if (strncmp(name, wearer, n) != 0) return 0;
    return name[n] == 0 || name[n] == '.';
}

/* Caller holds the lock. 0, -1, or -2. A taken hand leaves the row unchanged. */
static int claim_hands(DollEngine* engine, Doll* doll, int bits) {
    char wearer[DOLL_NAME];
    int i;
    int old;
    Doll* body;
    if (bits < 0 || bits > 3) return -1;
    wearer_name(doll->name, wearer, (int)sizeof wearer);
    if (!wearer[0]) return -1;
    for (i = 0; i < DOLL_MAX; i++) {
        Doll* other = &engine->dolls[i];
        int ob;
        if (!other->used || other == doll) continue;
        if (!worn_by(other->name, wearer)) continue;
        ob = hold_bits(other->holds);
        if (ob > 0 && (ob & bits)) return -2;
    }
    old = hold_bits(doll->holds);
    if (old < 0) old = 0;
    body = find_doll(engine, wearer);
    if (body) {
        if ((old & 1) && !(bits & 1)) body->hand_left = 0;
        if ((old & 2) && !(bits & 2)) body->hand_right = 0;
    }
    snprintf(doll->holds, sizeof doll->holds, "%s", hold_name(bits));
    return 0;
}

static int point_claim(const char* point) {
    int claim = doll_engine_attach_claim(point);
    if (claim < 0) return 0;
    return claim;
}

int doll_engine_doll_attach(DollEngine* engine, const char* name, const char* point) {
    Doll* doll;
    int claim;
    int rc;
    if (!engine || !doll_name_ok(name) || !point_known(point)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    claim = point_claim(point);
    if (claim) {
        rc = claim_hands(engine, doll, claim);
        if (rc != 0) {
            pthread_mutex_unlock(&engine->lock);
            return rc;
        }
    }
    {
        int bone = -1;
        float off[3];
        int slot = doll_engine_attach_find(point);
        if (doll_engine_attach_at(slot, NULL, 0, &bone, off) != 0) {
            pthread_mutex_unlock(&engine->lock);
            return -1;
        }
        doll->attach_bone = bone;
        doll->ax = off[0];
        doll->ay = off[1];
        doll->az = off[2];
    }
    snprintf(doll->attach, sizeof doll->attach, "%s", point);
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_attach_joint(DollEngine* engine, const char* name, int* bone, float offset[3]) {
    Doll* doll;
    if (!engine) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll || !doll->attach[0] || doll->attach_bone < 0) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (bone) *bone = doll->attach_bone;
    if (offset) {
        offset[0] = doll->ax;
        offset[1] = doll->ay;
        offset[2] = doll->az;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_hold(DollEngine* engine, const char* name, const char* hands) {
    Doll* doll;
    int bits;
    int rc;
    if (!engine || !doll_name_ok(name)) return -1;
    bits = hold_bits(hands);
    if (bits < 0) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    rc = claim_hands(engine, doll, bits);
    pthread_mutex_unlock(&engine->lock);
    return rc;
}

int doll_engine_doll_attach_get(DollEngine* engine, const char* name, char* point, int point_len, char* holds,
                                int holds_len) {
    Doll* doll;
    if (!engine) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (point && point_len > 0) snprintf(point, (size_t)point_len, "%s", doll->attach);
    if (holds && holds_len > 0) snprintf(holds, (size_t)holds_len, "%s", doll->holds);
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

static int side_bit(const char* side) {
    if (side && strcmp(side, "left") == 0) return 1;
    if (side && strcmp(side, "right") == 0) return 2;
    return 0;
}

int doll_engine_hand_set(DollEngine* engine, const char* name, const char* side, float x, float y, float z) {
    Doll* doll;
    Doll* body;
    char wearer[DOLL_NAME];
    int bit;
    if (!engine || !doll_name_ok(name)) return -1;
    bit = side_bit(side);
    if (!bit) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (strchr(name, '.')) {
        int bits = hold_bits(doll->holds);
        if (bits < 0 || (bits & bit) == 0) {
            pthread_mutex_unlock(&engine->lock);
            return -1;
        }
    }
    wearer_name(name, wearer, (int)sizeof wearer);
    body = insert_doll(engine, wearer);
    if (!body) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (bit == 1) {
        body->hand_left = 1;
        body->hlx = x;
        body->hly = y;
        body->hlz = z;
    } else {
        body->hand_right = 1;
        body->hrx = x;
        body->hry = y;
        body->hrz = z;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_hand_get(DollEngine* engine, const char* name, const char* side, float out[3]) {
    Doll* body;
    char wearer[DOLL_NAME];
    int bit;
    if (!engine || !out || !doll_name_ok(name)) return -1;
    bit = side_bit(side);
    if (!bit) return -1;
    pthread_mutex_lock(&engine->lock);
    wearer_name(name, wearer, (int)sizeof wearer);
    body = find_doll(engine, wearer);
    if (!body || (bit == 1 && !body->hand_left) || (bit == 2 && !body->hand_right)) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    if (bit == 1) {
        out[0] = body->hlx;
        out[1] = body->hly;
        out[2] = body->hlz;
    } else {
        out[0] = body->hrx;
        out[1] = body->hry;
        out[2] = body->hrz;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_set_pose(DollEngine* engine, const char* name, float lean, float sway, float bob) {
    Doll* doll;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    doll->lean = lean;
    doll->sway = sway;
    doll->bob = bob;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_doll_pose(DollEngine* engine, const char* name, float out[3]) {
    Doll* doll;
    if (!engine || !out) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = find_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    out[0] = doll->lean;
    out[1] = doll->sway;
    out[2] = doll->bob;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}
