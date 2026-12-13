#include "doll_engine.h"

#include <stdio.h>
#include <string.h>

static int fail(const char* message) {
    fprintf(stderr, "doll fail: %s\n", message);
    return 1;
}

int main(void) {
    DollEngine* engine;
    float pos[3];
    float rot[3];
    float scale[3];
    float again[3];
    char stance[16];

    engine = doll_engine_create();
    if (!engine) return fail("create");
    if (doll_engine_doll_spawn(engine, "mira") != 0) return fail("spawn");
    if (doll_engine_doll_spawn(engine, "mira") != 0) return fail("spawn again");
    if (doll_engine_doll_count(engine) != 1) return fail("count");
    if (doll_engine_doll_get(engine, "mira", pos, rot, scale) != 0) return fail("get");
    if (pos[0] != 0.f || scale[0] != 1.f || scale[2] != 1.f) return fail("rest");
    if (doll_engine_doll_stance(engine, "mira", stance, (int)sizeof stance) != 0) return fail("stance get");
    if (strcmp(stance, "ground") != 0) return fail("stance ground");

    if (doll_engine_doll_place(engine, "witch", 0.2f, 1.1f, 0.f, 0.f, 0.f, -0.3f, 1.f, 1.f, 1.f) != 0)
        return fail("place");
    if (doll_engine_doll_wrote(engine, "witch") != 0) return fail("place marked script");
    if (doll_engine_doll_set_pos(engine, "mira", -0.62f, 0.16f, 0.f) != 0) return fail("move");
    if (doll_engine_doll_wrote(engine, "mira") != DOLL_WROTE_POS) return fail("wrote pos");
    if (doll_engine_doll_place(engine, "mira", 9.f, 9.f, 9.f, 0.f, 0.f, 1.f, 2.f, 3.f, 4.f) != 0)
        return fail("place over script");
    if (doll_engine_doll_get(engine, "mira", pos, rot, scale) != 0) return fail("get moved");
    if (pos[0] != -0.62f || pos[1] != 0.16f || pos[2] != 0.f) return fail("script kept the place");
    if (rot[2] != 1.f || scale[0] != 2.f) return fail("stage still writes the other channels");

    if (doll_engine_doll_set_stance(engine, "dragon", "fly") != 0) return fail("fly");
    if (doll_engine_doll_stance(engine, "dragon", stance, (int)sizeof stance) != 0) return fail("fly get");
    if (strcmp(stance, "fly") != 0) return fail("not flying");
    if (doll_engine_doll_count(engine) != 3) return fail("three dolls");

    doll_engine_doll_get(engine, "witch", pos, NULL, NULL);
    doll_engine_doll_set_pos(engine, "witch", 4.f, 5.f, 6.f);
    doll_engine_doll_get(engine, "mira", again, NULL, NULL);
    if (again[0] != -0.62f || again[1] != 0.16f) return fail("witch moved mira");

    if (doll_engine_doll_spawn(engine, "../mira") == 0) return fail("accepted a path");
    doll_engine_doll_despawn(engine, "dragon");
    if (doll_engine_doll_get(engine, "dragon", pos, NULL, NULL) == 0) return fail("despawn");
    if (doll_engine_doll_count(engine) != 2) return fail("count after despawn");

    doll_engine_destroy(engine);
    printf("doll ok\n");
    return 0;
}
