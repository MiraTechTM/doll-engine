#include "engine_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint16_t rd16(const unsigned char* p) {
    return (uint16_t)(p[0] | (p[1] << 8));
}

static uint32_t rd32(const unsigned char* p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static Voice* find_voice(DollEngine* engine, const char* name) {
    int i;
    if (!name || !name[0]) return NULL;
    for (i = 0; i < DOLL_VOICES; i++) {
        if (engine->voices[i].used && strcmp(engine->voices[i].name, name) == 0) return &engine->voices[i];
    }
    return NULL;
}

static Voice* free_voice(DollEngine* engine) {
    int i;
    for (i = 0; i < DOLL_VOICES; i++) {
        if (!engine->voices[i].used) return &engine->voices[i];
    }
    return NULL;
}

static void voice_clear(Voice* voice) {
    free(voice->pcm);
    memset(voice, 0, sizeof *voice);
}

void doll_voices_free(DollEngine* engine) {
    int i;
    for (i = 0; i < DOLL_VOICES; i++) voice_clear(&engine->voices[i]);
}

static int name_ok(const char* name) {
    size_t n;
    if (!name) return 0;
    n = strlen(name);
    if (n == 0 || n >= DOLL_NAME) return 0;
    return 1;
}

int doll_engine_rate(const DollEngine* engine) {
    (void)engine;
    return DOLL_RATE;
}

int doll_engine_load_wav(DollEngine* engine, const char* name, const char* path) {
    FILE* file;
    unsigned char header[12];
    long file_end;
    Voice* voice;
    int16_t* pcm = NULL;
    int frames = 0;
    int channels = 0;
    int rate = 0;
    int got_fmt = 0;
    if (!engine || !name_ok(name) || !path) return -1;
    pthread_mutex_lock(&engine->lock);
    if (find_voice(engine, name)) {
        pthread_mutex_unlock(&engine->lock);
        return 0;
    }
    voice = free_voice(engine);
    if (!voice) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    pthread_mutex_unlock(&engine->lock);

    file = fopen(path, "rb");
    if (!file) return -1;
    if (fseek(file, 0, SEEK_END) != 0) {
        fclose(file);
        return -1;
    }
    file_end = ftell(file);
    if (file_end < 44 || file_end > DOLL_WAV_MAX) {
        fclose(file);
        return -1;
    }
    if (fseek(file, 0, SEEK_SET) != 0 || fread(header, 1, 12, file) != 12) {
        fclose(file);
        return -1;
    }
    if (memcmp(header, "RIFF", 4) != 0 || memcmp(header + 8, "WAVE", 4) != 0) {
        fclose(file);
        return -1;
    }
    while (ftell(file) + 8 <= file_end) {
        unsigned char chunk[8];
        uint32_t size;
        long next;
        if (fread(chunk, 1, 8, file) != 8) break;
        size = rd32(chunk + 4);
        next = ftell(file) + (long)size;
        if (next > file_end) break;
        if (memcmp(chunk, "fmt ", 4) == 0 && size >= 16) {
            unsigned char fmt[16];
            unsigned format;
            unsigned bits;
            if (fread(fmt, 1, 16, file) != 16) break;
            format = rd16(fmt);
            channels = (int)rd16(fmt + 2);
            rate = (int)rd32(fmt + 4);
            bits = rd16(fmt + 14);
            if (format == 1 && bits == 16 && (channels == 1 || channels == 2) && rate >= 8000 && rate <= 192000)
                got_fmt = 1;
        } else if (memcmp(chunk, "data", 4) == 0 && got_fmt) {
            size_t bytes = size;
            if (bytes > (size_t)DOLL_WAV_MAX) break;
            pcm = malloc(bytes ? bytes : 1);
            if (!pcm) break;
            if (bytes && fread(pcm, 1, bytes, file) != bytes) {
                free(pcm);
                pcm = NULL;
                break;
            }
            frames = (int)(bytes / (sizeof(int16_t) * (size_t)channels));
            break;
        }
        if (fseek(file, next + (size & 1), SEEK_SET) != 0) break;
    }
    fclose(file);
    if (!pcm || frames <= 0 || !got_fmt) {
        free(pcm);
        return -1;
    }

    pthread_mutex_lock(&engine->lock);
    if (find_voice(engine, name)) {
        pthread_mutex_unlock(&engine->lock);
        free(pcm);
        return 0;
    }
    voice = free_voice(engine);
    if (!voice) {
        pthread_mutex_unlock(&engine->lock);
        free(pcm);
        return -1;
    }
    memset(voice, 0, sizeof *voice);
    voice->used = 1;
    memcpy(voice->name, name, strlen(name) + 1);
    voice->pcm = pcm;
    voice->frames = frames;
    voice->channels = channels;
    voice->rate = rate;
    voice->gain = 1.f;
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

int doll_engine_play(DollEngine* engine, const char* name, int loop, float gain) {
    Voice* voice;
    if (!engine) return -1;
    if (!(gain >= 0.f)) gain = 0.f;
    if (gain > 4.f) gain = 4.f;
    pthread_mutex_lock(&engine->lock);
    voice = find_voice(engine, name);
    if (!voice || voice->frames <= 0) {
        pthread_mutex_unlock(&engine->lock);
        return -1;
    }
    voice->loop = loop ? 1 : 0;
    voice->gain = gain;
    if (!voice->playing) {
        voice->cursor = 0;
        voice->playing = 1;
    }
    pthread_mutex_unlock(&engine->lock);
    return 0;
}

void doll_engine_stop(DollEngine* engine, const char* name) {
    Voice* voice;
    if (!engine) return;
    pthread_mutex_lock(&engine->lock);
    voice = find_voice(engine, name);
    if (voice) voice->playing = 0;
    pthread_mutex_unlock(&engine->lock);
}

void doll_engine_stop_all(DollEngine* engine) {
    int i;
    if (!engine) return;
    pthread_mutex_lock(&engine->lock);
    for (i = 0; i < DOLL_VOICES; i++) engine->voices[i].playing = 0;
    pthread_mutex_unlock(&engine->lock);
}

int doll_engine_playing(DollEngine* engine, const char* name) {
    Voice* voice;
    int playing = 0;
    if (!engine) return 0;
    pthread_mutex_lock(&engine->lock);
    voice = find_voice(engine, name);
    if (voice) playing = voice->playing;
    pthread_mutex_unlock(&engine->lock);
    return playing;
}

double doll_engine_cursor(DollEngine* engine, const char* name) {
    Voice* voice;
    double cursor = 0;
    if (!engine) return 0;
    pthread_mutex_lock(&engine->lock);
    voice = find_voice(engine, name);
    if (voice) cursor = voice->cursor;
    pthread_mutex_unlock(&engine->lock);
    return cursor;
}

static float sample_at(const Voice* voice, int index, int channel) {
    int slot;
    if (voice->frames <= 0) return 0.f;
    if (voice->loop) {
        if (index >= 0) index %= voice->frames;
        else {
            index %= voice->frames;
            if (index < 0) index += voice->frames;
        }
    } else if (index < 0 || index >= voice->frames) {
        return 0.f;
    }
    slot = index * voice->channels + (channel < voice->channels ? channel : 0);
    return (float)voice->pcm[slot] / 32768.f;
}

static void mix_voice(Voice* voice, float* left, float* right) {
    int index;
    float frac;
    float s0;
    float s1;
    float sample;
    float right_sample;
    if (!voice->playing || voice->frames <= 0 || voice->rate <= 0) {
        *left = 0.f;
        *right = 0.f;
        return;
    }
    index = (int)voice->cursor;
    frac = (float)(voice->cursor - (double)index);
    s0 = sample_at(voice, index, 0);
    s1 = sample_at(voice, index + 1, 0);
    sample = s0 + (s1 - s0) * frac;
    if (voice->channels == 1) {
        right_sample = sample;
    } else {
        float r0 = sample_at(voice, index, 1);
        float r1 = sample_at(voice, index + 1, 1);
        right_sample = r0 + (r1 - r0) * frac;
    }
    *left = sample * voice->gain;
    *right = right_sample * voice->gain;
    voice->cursor += (double)voice->rate / (double)DOLL_RATE;
    if (voice->cursor >= (double)voice->frames) {
        if (voice->loop) {
            while (voice->cursor >= (double)voice->frames) voice->cursor -= (double)voice->frames;
        } else {
            voice->playing = 0;
            voice->cursor = 0;
        }
    }
}

static int16_t clamp16(float sample) {
    if (sample > 1.f) sample = 1.f;
    if (sample < -1.f) sample = -1.f;
    return (int16_t)(sample * 32767.f);
}

void doll_engine_mix(DollEngine* engine, int16_t* dst, int frames) {
    int frame;
    if (!dst || frames <= 0) return;
    if (!engine) {
        memset(dst, 0, (size_t)frames * 2 * sizeof(int16_t));
        return;
    }
    pthread_mutex_lock(&engine->lock);
    for (frame = 0; frame < frames; frame++) {
        float left = 0.f;
        float right = 0.f;
        int i;
        for (i = 0; i < DOLL_VOICES; i++) {
            float add_l;
            float add_r;
            if (!engine->voices[i].playing) continue;
            mix_voice(&engine->voices[i], &add_l, &add_r);
            left += add_l;
            right += add_r;
        }
        dst[frame * 2] = clamp16(left);
        dst[frame * 2 + 1] = clamp16(right);
    }
    pthread_mutex_unlock(&engine->lock);
}
