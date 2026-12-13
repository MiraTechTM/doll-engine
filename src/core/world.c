#include "engine_internal.h"

#include <ctype.h>
#include <stdio.h>
#include <string.h>

static int region_ok(const char* name) {
    size_t n;
    size_t i;
    if (!name) return 0;
    n = strlen(name);
    if (n == 0 || n >= DOLL_NAME) return 0;
    for (i = 0; i < n; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!(isalnum(c) || c == '_' || c == '-' || c == ' ' || c == '.')) return 0;
    }
    return 1;
}

static int parcel_ok(const char* name) {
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

int doll_engine_region_meters(void) { return DOLL_REGION_METERS; }

int doll_engine_region_set(DollEngine* engine, const char* name) {
    if (!engine || !region_ok(name)) return -1;
    pthread_mutex_lock(&engine->lock);
    snprintf(engine->region, sizeof engine->region, "%s", name);
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_region_name(const DollEngine* engine, char* dst, int dst_len) {
    if (!engine || !dst || dst_len < 2) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    snprintf(dst, (size_t)dst_len, "%s", engine->region);
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return 0;
}

int doll_engine_parcel_set(DollEngine* engine, const char* name, float x, float y, float w, float h) {
    Parcel* slot = NULL;
    int i;
    if (!engine || !parcel_ok(name) || !(w > 0.f) || !(h > 0.f)) return -1;
    pthread_mutex_lock(&engine->lock);
    for (i = 0; i < DOLL_PARCEL_MAX; i++) {
        if (engine->parcels[i].used && strcmp(engine->parcels[i].name, name) == 0) {
            slot = &engine->parcels[i];
            break;
        }
    }
    if (!slot) {
        for (i = 0; i < DOLL_PARCEL_MAX; i++) {
            if (!engine->parcels[i].used) {
                slot = &engine->parcels[i];
                break;
            }
        }
    }
    if (!slot) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    memset(slot, 0, sizeof *slot);
    slot->used = 1;
    memcpy(slot->name, name, strlen(name) + 1);
    slot->x = x;
    slot->y = y;
    slot->w = w;
    slot->h = h;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_parcel_at(const DollEngine* engine, float x, float y, char* dst, int dst_len) {
    const Parcel* best = NULL;
    float best_area = 0.f;
    int i;
    if (!engine || !dst || dst_len < 2) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_PARCEL_MAX; i++) {
        const Parcel* parcel = &engine->parcels[i];
        float area;
        if (!parcel->used) continue;
        if (x < parcel->x || y < parcel->y) continue;
        if (x >= parcel->x + parcel->w || y >= parcel->y + parcel->h) continue;
        area = parcel->w * parcel->h;
        if (!best || area < best_area) {
            best = parcel;
            best_area = area;
        }
    }
    if (best) snprintf(dst, (size_t)dst_len, "%s", best->name);
    else snprintf(dst, (size_t)dst_len, "%s", engine->region);
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return 0;
}

int doll_engine_camera_set(DollEngine* engine, float x, float y, float z, float yaw, float pitch) {
    if (!engine) return -1;
    pthread_mutex_lock(&engine->lock);
    engine->cam_x = x;
    engine->cam_y = y;
    engine->cam_z = z;
    engine->cam_yaw = yaw;
    engine->cam_pitch = pitch;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_camera_get(const DollEngine* engine, float out[5]) {
    if (!engine || !out) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    out[0] = engine->cam_x;
    out[1] = engine->cam_y;
    out[2] = engine->cam_z;
    out[3] = engine->cam_yaw;
    out[4] = engine->cam_pitch;
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return 0;
}

static int channel_ok(const char* channel) {
    return channel && (strcmp(channel, "say") == 0 || strcmp(channel, "whisper") == 0 || strcmp(channel, "shout") == 0);
}

int doll_engine_say(DollEngine* engine, const char* channel, const char* who, const char* text) {
    ChatLine* line;
    if (!engine || !channel_ok(channel) || !text || !text[0]) return -1;
    if (who && strlen(who) >= DOLL_NAME) return -1;
    pthread_mutex_lock(&engine->lock);
    line = &engine->chat[engine->chat_head];
    memset(line, 0, sizeof *line);
    snprintf(line->channel, sizeof line->channel, "%s", channel);
    snprintf(line->who, sizeof line->who, "%s", who ? who : "");
    snprintf(line->text, sizeof line->text, "%s", text);
    engine->chat_head = (engine->chat_head + 1) % DOLL_CHAT_MAX;
    if (engine->chat_n < DOLL_CHAT_MAX) engine->chat_n++;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_chat_count(const DollEngine* engine) {
    int n;
    if (!engine) return 0;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    n = engine->chat_n;
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return n;
}

int doll_engine_chat_at(const DollEngine* engine, int index, char* channel, int channel_len, char* who, int who_len,
                        char* text, int text_len) {
    int oldest;
    int slot;
    const ChatLine* line;
    if (!engine || index < 0) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    if (index >= engine->chat_n) {
        pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
        return -1;
    }
    oldest = (engine->chat_n < DOLL_CHAT_MAX) ? 0 : engine->chat_head;
    slot = (oldest + index) % DOLL_CHAT_MAX;
    line = &engine->chat[slot];
    if (channel && channel_len > 0) snprintf(channel, (size_t)channel_len, "%s", line->channel);
    if (who && who_len > 0) snprintf(who, (size_t)who_len, "%s", line->who);
    if (text && text_len > 0) snprintf(text, (size_t)text_len, "%s", line->text);
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return 0;
}
