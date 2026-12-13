#include "doll_engine.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fail(const char* message) {
    fprintf(stderr, "scene fail: %s\n", message);
    return 1;
}

static int write_tone(const char* path) {
    FILE* file = fopen(path, "wb");
    unsigned char header[44];
    uint32_t data_bytes = 480 * 2;
    uint32_t riff = 36 + data_bytes;
    int i;
    if (!file) return -1;
    memset(header, 0, sizeof header);
    memcpy(header, "RIFF", 4);
    header[4] = (unsigned char)riff;
    header[5] = (unsigned char)(riff >> 8);
    header[6] = (unsigned char)(riff >> 16);
    header[7] = (unsigned char)(riff >> 24);
    memcpy(header + 8, "WAVEfmt ", 8);
    header[16] = 16;
    header[20] = 1;
    header[22] = 1;
    header[24] = 0x80;
    header[25] = 0xbb;
    header[32] = 2;
    header[34] = 16;
    memcpy(header + 36, "data", 4);
    header[40] = (unsigned char)data_bytes;
    header[41] = (unsigned char)(data_bytes >> 8);
    if (fwrite(header, 1, 44, file) != 44) {
        fclose(file);
        return -1;
    }
    for (i = 0; i < 480; i++) {
        int sample = (int)(sinf((float)i * 0.2f) * 8000.f);
        unsigned char pcm[2];
        pcm[0] = (unsigned char)(sample & 255);
        pcm[1] = (unsigned char)((sample >> 8) & 255);
        if (fwrite(pcm, 1, 2, file) != 2) {
            fclose(file);
            return -1;
        }
    }
    fclose(file);
    return 0;
}

int main(int argc, char** argv) {
    DollEngine* engine;
    char name[64];
    char body[64];
    char clip[32];
    char channel[16];
    char who[32];
    char text[64];
    char part[32];
    int space = -1;
    int pri = 0;
    int id = 0;
    float value = 0.f;
    float pos[3];
    float cam[5];
    int16_t mix[64];
    const char* pack = argc > 1 ? argv[1] : "../doll-assets/packs/mira";
    long energy = 0;
    int i;

    engine = doll_engine_create();
    if (!engine) return fail("create");
    if (doll_engine_region_meters() != 256) return fail("meters");
    if (doll_engine_region_name(engine, name, (int)sizeof name) != 0) return fail("region");
    if (strcmp(name, "doll") != 0) return fail("default region");
    if (doll_engine_region_set(engine, "Doll Island") != 0) return fail("rename");
    if (doll_engine_parcel_set(engine, "stage", 0.f, 0.f, 64.f, 64.f) != 0) return fail("parcel");
    if (doll_engine_parcel_set(engine, "cup", 10.f, 10.f, 4.f, 4.f) != 0) return fail("cup parcel");
    if (doll_engine_parcel_at(engine, 11.f, 11.f, name, (int)sizeof name) != 0) return fail("at cup");
    if (strcmp(name, "cup") != 0) return fail("smallest parcel");
    if (doll_engine_parcel_at(engine, 200.f, 200.f, name, (int)sizeof name) != 0) return fail("outside");
    if (strcmp(name, "Doll Island") != 0) return fail("falls back to the region");

    if (doll_engine_text_set(engine, "title", "hello", DOLL_TEXT_SCREEN, 0.1f, 0.2f, 0.f) != 0) return fail("text2d");
    if (doll_engine_text_set(engine, "sign", "stage", DOLL_TEXT_WORLD, 1.f, 2.f, 3.f) != 0) return fail("text3d");
    if (doll_engine_text_count(engine) != 2) return fail("text count");
    if (doll_engine_text_at(engine, 0, name, (int)sizeof name, body, (int)sizeof body, &space, pos) != 0)
        return fail("text at");
    if (strcmp(body, "hello") != 0 || space != DOLL_TEXT_SCREEN || pos[0] != 0.1f) return fail("screen text");
    doll_engine_text_clear(engine, "title");
    if (doll_engine_text_count(engine) != 1) return fail("cleared");

    if (doll_engine_anim_set(engine, "mira", "stand", 0) != 0) return fail("stand");
    if (doll_engine_anim_set(engine, "mira", "talk", 4) != 0) return fail("talk");
    if (doll_engine_anim_set(engine, "mira", "idle", 3) != 0) return fail("idle under talk");
    if (doll_engine_anim_get(engine, "mira", clip, (int)sizeof clip, &pri) != 0) return fail("anim get");
    if (strcmp(clip, "talk") != 0 || pri != 4) return fail("higher priority held");
    if ((doll_engine_doll_wrote(engine, "mira") & DOLL_WROTE_ANIM) == 0) return fail("anim wrote");

    if (doll_engine_camera_set(engine, 1.f, 2.f, 3.f, 0.2f, -0.1f) != 0) return fail("camera");
    if (doll_engine_camera_get(engine, cam) != 0 || cam[0] != 1.f || cam[3] != 0.2f) return fail("camera get");

    if (doll_engine_say(engine, "say", "mira", "hello") != 0) return fail("say");
    if (doll_engine_say(engine, "sing", "mira", "nope") == 0) return fail("bad channel");
    if (doll_engine_chat_count(engine) != 1) return fail("chat count");
    if (doll_engine_chat_at(engine, 0, channel, (int)sizeof channel, who, (int)sizeof who, text, (int)sizeof text) != 0)
        return fail("chat at");
    if (strcmp(channel, "say") != 0 || strcmp(who, "mira") != 0 || strcmp(text, "hello") != 0) return fail("chat line");

    if (doll_engine_pack_load(engine, "mira", pack) != 0) return fail("pack");
    if (doll_engine_pack_count(engine, "mira") < 10) return fail("param count");
    if (doll_engine_pack_part(engine, "mira", "hair", part, (int)sizeof part) != 0) return fail("hair");
    if (strcmp(part, "long") != 0) return fail("hair long");
    if (doll_engine_pack_part(engine, "mira", "top", part, (int)sizeof part) != 0 || strcmp(part, "blouse") != 0)
        return fail("blouse");
    {
        int found = 0;
        int n = doll_engine_pack_count(engine, "mira");
        for (i = 0; i < n; i++) {
            if (doll_engine_pack_param(engine, "mira", i, &id, &value) != 0) return fail("param");
            if (id == 33 && value > 0.49f && value < 0.51f) found = 1;
        }
        if (!found) return fail("param 33");
    }

    if (write_tone("/tmp/doll-engine-scene.wav") != 0) return fail("tone");
    if (doll_engine_rate(engine) != 48000) return fail("rate");
    if (doll_engine_load_wav(engine, "tone", "/tmp/doll-engine-scene.wav") != 0) return fail("load");
    if (doll_engine_load_wav(engine, "tone", "/tmp/doll-engine-scene.wav") != 0) return fail("reload keeps");
    if (doll_engine_play(engine, "tone", 1, 0.8f) != 0) return fail("play");
    doll_engine_mix(engine, mix, 32);
    for (i = 0; i < 64; i++) energy += mix[i] < 0 ? -mix[i] : mix[i];
    if (energy < 1000) return fail("silent");
    if (doll_engine_cursor(engine, "tone") <= 0) return fail("cursor");
    doll_engine_stop(engine, "tone");

    doll_engine_destroy(engine);
    printf("scene ok\n");
    return 0;
}
