#include "engine_internal.h"

#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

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

static Doll* find_doll(DollEngine* engine, const char* name) {
    int i;
    for (i = 0; i < DOLL_MAX; i++) {
        if (engine->dolls[i].used && strcmp(engine->dolls[i].name, name) == 0) return &engine->dolls[i];
    }
    return NULL;
}

static Doll* insert_doll(DollEngine* engine, const char* name) {
    Doll* doll = find_doll(engine, name);
    int i;
    if (doll) return doll;
    for (i = 0; i < DOLL_MAX; i++) {
        if (!engine->dolls[i].used) {
            doll = &engine->dolls[i];
            memset(doll, 0, sizeof *doll);
            doll->used = 1;
            memcpy(doll->name, name, strlen(name) + 1);
            doll->sx = doll->sy = doll->sz = 1.f;
            memcpy(doll->stance, "ground", 7);
            doll->anim_pri = -1;
            return doll;
        }
    }
    return NULL;
}

static const char* find_key(const char* p, const char* end, const char* key) {
    char open[96];
    size_t n;
    snprintf(open, sizeof open, "<key>%s</key>", key);
    n = strlen(open);
    for (; p + n <= end; p++) {
        if (memcmp(p, open, n) == 0) return p + n;
    }
    return NULL;
}

static int parse_int_tag(const char* p, const char* end, int* out, const char** after) {
    char* stop = NULL;
    long value;
    while (p < end && isspace((unsigned char)*p)) p++;
    if ((size_t)(end - p) < 19 || memcmp(p, "<integer>", 9) != 0) return -1;
    p += 9;
    value = strtol(p, &stop, 10);
    if (stop == p || (size_t)(end - stop) < 10 || memcmp(stop, "</integer>", 10) != 0) return -1;
    *out = (int)value;
    *after = stop + 10;
    return 0;
}

static int parse_real_tag(const char* p, const char* end, float* out, const char** after) {
    char* stop = NULL;
    double value;
    while (p < end && isspace((unsigned char)*p)) p++;
    if ((size_t)(end - p) < 13 || memcmp(p, "<real>", 6) != 0) return -1;
    p += 6;
    value = strtod(p, &stop);
    if (stop == p || (size_t)(end - stop) < 7 || memcmp(stop, "</real>", 7) != 0) return -1;
    *out = (float)value;
    *after = stop + 7;
    return 0;
}

static void take_string(const char* buf, const char* end, const char* key, char* dst, int n) {
    const char* p;
    const char* close;
    int len;
    if (!dst || n < 2) return;
    p = find_key(buf, end, key);
    if (!p) return;
    while (p < end && isspace((unsigned char)*p)) p++;
    if ((size_t)(end - p) < 17 || memcmp(p, "<string>", 8) != 0) return;
    p += 8;
    close = NULL;
    if (p < end) {
        const char* scan = p;
        while (scan + 9 <= end) {
            if (memcmp(scan, "</string>", 9) == 0) {
                close = scan;
                break;
            }
            scan++;
        }
    }
    if (!close) return;
    len = (int)(close - p);
    if (len >= n) len = n - 1;
    if (len < 0) return;
    memcpy(dst, p, (size_t)len);
    dst[len] = 0;
}

static void parse_xml(const char* buf, const char* end, Doll* doll) {
    const char* p = buf;
    take_string(buf, end, "hair", doll->hair, DOLL_PART);
    take_string(buf, end, "top", doll->top, DOLL_PART);
    take_string(buf, end, "bottom", doll->bottom, DOLL_PART);
    take_string(buf, end, "shoes", doll->shoes, DOLL_PART);
    take_string(buf, end, "face", doll->face, DOLL_PART);
    while ((p = find_key(p, end, "id")) != NULL) {
        int id = 0;
        float value = 0.f;
        const char* after = p;
        const char* value_at;
        const char* next_id;
        int slot;
        int found = -1;
        if (parse_int_tag(p, end, &id, &after) != 0) break;
        value_at = find_key(after, end, "value");
        next_id = find_key(after, end, "id");
        if (!value_at || (next_id && value_at > next_id)) {
            p = after;
            continue;
        }
        if (parse_real_tag(value_at, end, &value, &after) != 0) {
            p = value_at;
            continue;
        }
        for (slot = 0; slot < doll->param_n; slot++) {
            if (doll->param_id[slot] == id) {
                found = slot;
                break;
            }
        }
        if (found >= 0) {
            doll->param_v[found] = value;
        } else if (doll->param_n < DOLL_PARAMS) {
            doll->param_id[doll->param_n] = id;
            doll->param_v[doll->param_n] = value;
            doll->param_n++;
        }
        p = after;
    }
}

static int load_file(Doll* doll, const char* path) {
    FILE* file;
    long n;
    char* buf;
    file = fopen(path, "rb");
    if (!file) return -1;
    if (fseek(file, 0, SEEK_END) != 0) {
        fclose(file);
        return -1;
    }
    n = ftell(file);
    if (n < 0 || n > 1024 * 1024) {
        fclose(file);
        return -1;
    }
    if (fseek(file, 0, SEEK_SET) != 0) {
        fclose(file);
        return -1;
    }
    buf = malloc((size_t)n + 1);
    if (!buf) {
        fclose(file);
        return -1;
    }
    if (n && fread(buf, 1, (size_t)n, file) != (size_t)n) {
        free(buf);
        fclose(file);
        return -1;
    }
    fclose(file);
    buf[n] = 0;
    parse_xml(buf, buf + n, doll);
    free(buf);
    return 0;
}

static int ends_with(const char* name, const char* suffix) {
    size_t n = strlen(name);
    size_t s = strlen(suffix);
    if (n < s) return 0;
    return strcmp(name + n - s, suffix) == 0;
}

static int load_path(Doll* doll, const char* path) {
    struct stat st;
    if (stat(path, &st) != 0) return -1;
    if (S_ISDIR(st.st_mode)) {
        DIR* dir = opendir(path);
        struct dirent* ent;
        int any = 0;
        if (!dir) return -1;
        while ((ent = readdir(dir)) != NULL) {
            char child[768];
            if (ent->d_name[0] == '.') continue;
            if (!ends_with(ent->d_name, ".xml")) continue;
            snprintf(child, sizeof child, "%s/%s", path, ent->d_name);
            if (load_file(doll, child) == 0) any = 1;
        }
        closedir(dir);
        return any ? 0 : -1;
    }
    return load_file(doll, path);
}

int doll_engine_pack_load(DollEngine* engine, const char* name, const char* path) {
    Doll scratch;
    Doll* doll;
    if (!engine || !doll_name_ok(name) || !path || !path[0]) return -1;
    memset(&scratch, 0, sizeof scratch);
    scratch.anim_pri = -1;
    if (load_path(&scratch, path) != 0) return -1;
    pthread_mutex_lock(&engine->lock);
    doll = insert_doll(engine, name);
    if (!doll) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    doll->param_n = scratch.param_n;
    if (scratch.param_n > 0) {
        memcpy(doll->param_id, scratch.param_id, (size_t)scratch.param_n * sizeof(int));
        memcpy(doll->param_v, scratch.param_v, (size_t)scratch.param_n * sizeof(float));
    }
    if (scratch.hair[0]) memcpy(doll->hair, scratch.hair, sizeof doll->hair);
    if (scratch.top[0]) memcpy(doll->top, scratch.top, sizeof doll->top);
    if (scratch.bottom[0]) memcpy(doll->bottom, scratch.bottom, sizeof doll->bottom);
    if (scratch.shoes[0]) memcpy(doll->shoes, scratch.shoes, sizeof doll->shoes);
    if (scratch.face[0]) memcpy(doll->face, scratch.face, sizeof doll->face);
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_pack_count(const DollEngine* engine, const char* name) {
    const Doll* doll;
    int n = -1;
    int i;
    if (!engine || !doll_name_ok(name)) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_MAX; i++) {
        if (engine->dolls[i].used && strcmp(engine->dolls[i].name, name) == 0) {
            doll = &engine->dolls[i];
            n = doll->param_n;
            break;
        }
    }
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return n;
}

int doll_engine_pack_param(const DollEngine* engine, const char* name, int index, int* id, float* value) {
    int i;
    int rc = -1;
    if (!engine || index < 0) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_MAX; i++) {
        const Doll* doll = &engine->dolls[i];
        if (!doll->used || strcmp(doll->name, name) != 0) continue;
        if (index >= doll->param_n) break;
        if (id) *id = doll->param_id[index];
        if (value) *value = doll->param_v[index];
        rc = 0;
        break;
    }
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return rc;
}

int doll_engine_pack_part(const DollEngine* engine, const char* name, const char* key, char* dst, int dst_len) {
    int i;
    int rc = -1;
    if (!engine || !key || !dst || dst_len < 2) return -1;
    pthread_mutex_lock((pthread_mutex_t*)&engine->lock);
    for (i = 0; i < DOLL_MAX; i++) {
        const Doll* doll = &engine->dolls[i];
        const char* part = NULL;
        if (!doll->used || strcmp(doll->name, name) != 0) continue;
        if (strcmp(key, "hair") == 0) part = doll->hair;
        else if (strcmp(key, "top") == 0) part = doll->top;
        else if (strcmp(key, "bottom") == 0) part = doll->bottom;
        else if (strcmp(key, "shoes") == 0) part = doll->shoes;
        else if (strcmp(key, "face") == 0) part = doll->face;
        else break;
        snprintf(dst, (size_t)dst_len, "%s", part);
        rc = part[0] ? 0 : -1;
        break;
    }
    pthread_mutex_unlock((pthread_mutex_t*)&engine->lock);
    return rc;
}
