#include "engine_internal.h"

#include <ctype.h>
#include <stdio.h>
#include <string.h>

static int id_ok(const char* name) {
    size_t n;
    size_t i;
    if (!name) return 0;
    n = strlen(name);
    if (n == 0 || n >= DOLL_NAME) return 0;
    for (i = 0; i < n; i++) {
        unsigned char c = (unsigned char)name[i];
        if (!(isalnum((unsigned char)c) || c == '_' || c == '-' || c == '.')) return 0;
    }
    return 1;
}

static TextItem* find_text(DollEngine* engine, const char* id) {
    int i;
    for (i = 0; i < DOLL_TEXT_MAX; i++) {
        if (engine->texts[i].used && strcmp(engine->texts[i].id, id) == 0) return &engine->texts[i];
    }
    return NULL;
}

int doll_engine_text_set(DollEngine* engine, const char* id, const char* text, int space, float x, float y,
                         float z) {
    TextItem* item;
    int i;
    if (!engine || !id_ok(id) || !text) return -1;
    if (space != DOLL_TEXT_SCREEN && space != DOLL_TEXT_WORLD) return -1;
    pthread_mutex_lock(&engine->lock);
    item = find_text(engine, id);
    if (!item) {
        for (i = 0; i < DOLL_TEXT_MAX; i++) {
            if (!engine->texts[i].used) {
                item = &engine->texts[i];
                break;
            }
        }
    }
    if (!item) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    memset(item, 0, sizeof *item);
    item->used = 1;
    memcpy(item->id, id, strlen(id) + 1);
    snprintf(item->body, sizeof item->body, "%s", text);
    item->space = space;
    item->x = x;
    item->y = y;
    item->z = z;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_text_count(const DollEngine* engine) {
    int count = 0;
    int i;
    if (!engine) return 0;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_TEXT_MAX; i++) {
        if (engine->texts[i].used) count++;
    }
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return count;
}

int doll_engine_text_at(const DollEngine* engine, int index, char* id, int id_len, char* text, int text_len,
                        int* space, float pos[3]) {
    int seen = 0;
    int i;
    if (!engine || index < 0) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_TEXT_MAX; i++) {
        const TextItem* item = &engine->texts[i];
        if (!item->used) continue;
        if (seen == index) {
            if (id && id_len > 0) snprintf(id, (size_t)id_len, "%s", item->id);
            if (text && text_len > 0) snprintf(text, (size_t)text_len, "%s", item->body);
            if (space) *space = item->space;
            if (pos) {
                pos[0] = item->x;
                pos[1] = item->y;
                pos[2] = item->z;
            }
            pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
            return 0;
        }
        seen++;
    }
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return -1;
}

void doll_engine_text_clear(DollEngine* engine, const char* id) {
    TextItem* item;
    if (!engine || !id) return;
    pthread_mutex_lock(&engine->lock);
    item = find_text(engine, id);
    if (item) memset(item, 0, sizeof *item);
    pthread_mutex_unlock(&engine->lock);
}
