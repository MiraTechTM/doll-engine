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

    {
        char point[32];
        char hands[8];
        float hand[3];
        float pose[3];
        if (doll_engine_doll_attach(engine, "fella.m16", "Both Hands") != 0) return fail("both hands");
        if (doll_engine_doll_attach_get(engine, "fella.m16", point, (int)sizeof point, hands, (int)sizeof hands) != 0)
            return fail("attach get");
        if (strcmp(point, "Both Hands") != 0 || strcmp(hands, "both") != 0) return fail("both claim");
        if (doll_engine_doll_attach(engine, "fella.lantern", "Right Hand") != -2) return fail("right still free");
        if (doll_engine_doll_attach(engine, "fella.book", "Left Hand") != -2) return fail("left still free");
        if (doll_engine_hand_set(engine, "fella.m16", "left", 0.18f, 0.12f, 0.05f) != 0) return fail("plant left");
        if (doll_engine_hand_set(engine, "fella.m16", "right", 0.16f, -0.08f, -0.02f) != 0) return fail("plant right");
        if (doll_engine_hand_get(engine, "fella", "left", hand) != 0 || hand[1] != 0.12f) return fail("left on fella");
        if (doll_engine_hand_get(engine, "fella", "right", hand) != 0 || hand[1] != -0.08f) return fail("right on fella");
        if (doll_engine_doll_hold(engine, "fella.m16", "none") != 0) return fail("release");
        if (doll_engine_hand_get(engine, "fella", "left", hand) == 0) return fail("left stayed planted");
        if (doll_engine_doll_attach(engine, "fella.book", "Left Hand") != 0) return fail("left after release");
        if (doll_engine_doll_attach(engine, "fella.lantern", "Right Hand") != 0) return fail("right after release");
        if (doll_engine_doll_attach(engine, "nope", "Belt") == 0) return fail("unknown point");
        if (doll_engine_doll_attach(engine, "russian.mosin", "Back") != 0) return fail("back");
        if (doll_engine_doll_hold(engine, "russian.mosin", "none") != 0) return fail("mosin hands");
        if (doll_engine_doll_attach(engine, "russian.vodka", "Right Hand") != 0) return fail("vodka");
        if (doll_engine_hand_set(engine, "russian.mosin", "right", 1.f, 0.f, 0.f) == 0) return fail("back planted a hand");
        if (doll_engine_hand_set(engine, "russian.vodka", "right", 0.2f, -0.04f, -0.08f) != 0) return fail("vodka hand");
        if (doll_engine_hand_get(engine, "russian.vodka", "right", hand) != 0 || hand[0] != 0.2f) return fail("hand follows wearer");
        if (doll_engine_doll_set_pose(engine, "russian", 0.16f, -0.125f, -0.005f) != 0) return fail("pose");
        if (doll_engine_doll_pose(engine, "russian", pose) != 0 || pose[0] != 0.16f || pose[1] != -0.125f)
            return fail("pose get");
        if (doll_engine_doll_attach_get(engine, "russian.mosin", point, (int)sizeof point, hands, (int)sizeof hands) != 0 ||
            strcmp(point, "Back") != 0 || hands[0] != 0)
            return fail("mosin free hands");
    }

    {
        int bone = -1;
        int parent = 0;
        int volume = 0;
        float pos[3];
        float pelvis[3];
        float head[3];
        float right[3];
        float left[3];
        float off[3];
        char jname[32];
        int jaw;
        int face;
        if (doll_engine_joint_count() != DOLL_JOINTS || DOLL_JOINTS != 159) return fail("joint count");
        if (doll_engine_joint_find("mPelvis") != 0) return fail("pelvis index");
        if (doll_engine_joint_find("mTail4") != 62) return fail("old skin order");
        if (doll_engine_joint_find("mHandIndex1Right") < 0 || doll_engine_joint_find("mHandIndex1Right") > 62)
            return fail("bento finger slot");
        face = doll_engine_joint_find("mFaceRoot");
        jaw = doll_engine_joint_find("mFaceJaw");
        if (face != 63 || jaw < 0) return fail("face root");
        if (doll_engine_joint_at(jaw, jname, (int)sizeof jname, &parent, pos) != 0 || parent != face ||
            strcmp(jname, "mFaceJaw") != 0)
            return fail("jaw hangs on the face");
        if (doll_engine_joint_find("mTail6") <= 62 || doll_engine_joint_find("mWing4Left") <= 62 ||
            doll_engine_joint_find("mGroin") <= 62)
            return fail("extended joints");
        if (doll_engine_joint_rest(doll_engine_joint_find("BELLY"), NULL, NULL, &volume) != 0 || volume != 1)
            return fail("belly is fitted mesh");
        if (doll_engine_joint_at(doll_engine_joint_find("BELLY"), NULL, 0, &parent, NULL) != 0 ||
            parent != doll_engine_joint_find("mTorso"))
            return fail("belly on torso");
        if (doll_engine_attach_count() != DOLL_ATTACH_POINTS || DOLL_ATTACH_POINTS != 49) return fail("point count");
        if (doll_engine_attach_find("HUD Center") >= 0) return fail("hud point");
        if (doll_engine_attach_find("Left Eyeball") < 0 || doll_engine_attach_find("Groin") < 0 ||
            doll_engine_attach_find("Left Ring Finger") < 0)
            return fail("public points");
        if (doll_engine_joint_bind(0, 1.f, pelvis) != 0 || pelvis[2] < 1.f) return fail("pelvis height");
        if (doll_engine_joint_bind(doll_engine_joint_find("mHead"), 1.f, head) != 0 || head[2] <= pelvis[2])
            return fail("head above pelvis");
        if (doll_engine_joint_bind(doll_engine_joint_find("mWristRight"), 1.f, right) != 0 ||
            doll_engine_joint_bind(doll_engine_joint_find("mWristLeft"), 1.f, left) != 0 || right[1] >= left[1])
            return fail("body left is +Y");
        if (doll_engine_doll_attach(engine, "witch.hat", "Skull") != 0) return fail("hat");
        if (doll_engine_doll_attach_joint(engine, "witch.hat", &bone, off) != 0 ||
            bone != doll_engine_joint_find("mHead") || off[2] < 0.1f)
            return fail("hat on the skull");
        if (doll_engine_doll_attach(engine, "mira.coffee", "Right Hand") != 0) return fail("cup");
        if (doll_engine_doll_attach_joint(engine, "mira.coffee", &bone, off) != 0 ||
            bone != doll_engine_joint_find("mWristRight") || off[1] >= 0.f)
            return fail("cup on the right hand");
        if (doll_engine_doll_attach(engine, "mira.eyes", "Left Eyeball") != 0) return fail("eye");
        if (doll_engine_doll_attach_joint(engine, "mira.eyes", &bone, NULL) != 0 ||
            bone != doll_engine_joint_find("mEyeLeft"))
            return fail("eye on the eyeball");
        if (doll_engine_doll_attach(engine, "tiefling.tail", "Tail Base") != 0) return fail("tail point");
        if (doll_engine_doll_attach_joint(engine, "tiefling.tail", &bone, NULL) != 0 ||
            bone != doll_engine_joint_find("mTail1"))
            return fail("tail on mTail1");
        if (doll_engine_doll_attach_joint(engine, "mira", &bone, NULL) == 0) return fail("bare doll has a point");
    }

    doll_engine_destroy(engine);
    printf("doll ok\n");
    return 0;
}
