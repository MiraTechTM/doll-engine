#include "doll/engine.hpp"

#include <cstdio>

int main(void) {
    doll::Engine engine;
    float pos[3];
    if (!engine.ok()) return 1;
    if (engine.spawn("mira") != 0) return 1;
    if (engine.setPos("mira", -0.62f, 0.16f, 0.f) != 0) return 1;
    if (engine.place("mira", 9.f, 9.f, 9.f, 0.f, 0.f, 1.f, 2.f, 2.f, 2.f) != 0) return 1;
    if (engine.pos("mira", pos) != 0) return 1;
    if (pos[0] != -0.62f || pos[1] != 0.16f) return 1;
    if ((engine.wrote("mira") & DOLL_WROTE_POS) == 0) return 1;
    if (engine.text2d("title", "hello", 0.2f, 0.3f) != 0) return 1;
    if (engine.text3d("sign", "stage", 1.f, 2.f, 3.f) != 0) return 1;
    if (engine.setRegion("Doll Island") != 0) return 1;
    if (engine.setAnim("mira", "talk", 4) != 0) return 1;
    if (engine.say("say", "mira", "hello") != 0) return 1;
    std::printf("cpp ok\n");
    return 0;
}
