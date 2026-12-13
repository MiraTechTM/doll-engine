#include "engine_internal.h"

#include <stdlib.h>
#include <string.h>

DollEngine* doll_engine_create(void) {
    DollEngine* engine = calloc(1, sizeof *engine);
    if (!engine) return NULL;
    if (pthread_mutex_init(&engine->lock, NULL) != 0) {
        free(engine);
        return NULL;
    }
    memcpy(engine->region, "doll", 5);
    return engine;
}

void doll_engine_destroy(DollEngine* engine) {
    if (!engine) return;
    doll_voices_free(engine);
    pthread_mutex_destroy(&engine->lock);
    free(engine);
}
