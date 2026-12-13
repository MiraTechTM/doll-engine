#include "doll_engine.h"

#include <stdio.h>
#include <string.h>

/* Second Life / OpenSim Bento skeleton, viewer avatar_skeleton.xml
   version 2.0 (133 deform joints, 26 fitted-mesh collision volumes).
   Rest pose is the dressing T: Z up, +X faces the camera, +Y is the
   body's left. Local translations are meters at height 1.
   Indices 0..62 keep the skin order, mPelvis first, so a
   weight written for that rig still names the same slot. The other
   Bento joints follow, then the collision volumes (BELLY, LEFT_PEC,
   and the rest) that fitted clothing weights.
   rx, ry, rz are the XML rot attribute in degrees. Deform joints are
   identity. Volume rotation is stored for the clothing mesh.
   Attachment points use the public viewer names. Classic offsets are
   the viewer numbers. Bento points sit on the joint they link to.
   Both Hands is the chest carry and claims each hand. Back is the
   Spine strap and claims neither. HUD slots are omitted: they hang
   off a screen bone this skeleton does not have. */

typedef struct DollJoint {
    const char* name;
    int parent;
    float x, y, z;
    float ex, ey, ez;
    float rx, ry, rz;
    float sx, sy, sz;
    int volume;
} DollJoint;

typedef struct DollPoint {
    const char* name;
    int bone;
    float x, y, z;
    int claim;
} DollPoint;

static const DollJoint k_joints[] = {
    {"mPelvis", -1, 0.0f, 0.0f, 1.067f, 0.0f, 0.0f, 0.084f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mSpine1", 0, 0.0f, 0.0f, 0.084f, 0.0f, 0.0f, -0.084f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mSpine2", 1, 0.0f, 0.0f, -0.084f, 0.0f, 0.0f, 0.084f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTorso", 2, 0.0f, 0.0f, 0.084f, -0.015f, 0.0f, 0.205f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mSpine3", 3, -0.015f, 0.0f, 0.205f, 0.015f, 0.0f, -0.205f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mSpine4", 4, 0.015f, 0.0f, -0.205f, -0.015f, 0.0f, 0.205f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mChest", 5, -0.015f, 0.0f, 0.205f, -0.01f, 0.0f, 0.25f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mNeck", 6, -0.01f, 0.0f, 0.251f, 0.0f, 0.0f, 0.077f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHead", 7, 0.0f, 0.0f, 0.076f, 0.0f, 0.0f, 0.079f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mSkull", 8, 0.0f, 0.0f, 0.079f, 0.0f, 0.0f, 0.033f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mEyeLeft", 8, 0.098f, 0.036f, 0.079f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mEyeRight", 8, 0.098f, -0.036f, 0.079f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceJaw", 63, -0.001f, 0.0f, -0.015f, 0.059f, 0.0f, -0.039f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mCollarLeft", 6, -0.021f, 0.085f, 0.165f, 0.0f, 0.079f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mShoulderLeft", 13, 0.0f, 0.079f, 0.0f, 0.0f, 0.247f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mElbowLeft", 14, 0.0f, 0.248f, 0.0f, 0.0f, 0.205f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWristLeft", 15, 0.0f, 0.205f, 0.0f, 0.0f, 0.06f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mCollarRight", 6, -0.021f, -0.085f, 0.165f, 0.0f, -0.079f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mShoulderRight", 17, 0.0f, -0.079f, 0.0f, 0.0f, -0.247f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mElbowRight", 18, 0.0f, -0.248f, 0.0f, 0.0f, -0.205f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWristRight", 19, 0.0f, -0.205f, 0.0f, 0.0f, -0.06f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHipLeft", 0, 0.034f, 0.127f, -0.041f, -0.001f, -0.046f, -0.491f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mKneeLeft", 21, -0.001f, -0.046f, -0.491f, -0.029f, 0.001f, -0.469f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mAnkleLeft", 22, -0.029f, 0.001f, -0.468f, 0.112f, 0.0f, -0.061f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFootLeft", 23, 0.112f, 0.0f, -0.061f, 0.105f, 0.008f, 0.001f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHipRight", 0, 0.034f, -0.129f, -0.041f, -0.001f, 0.049f, -0.491f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mKneeRight", 25, -0.001f, 0.049f, -0.491f, -0.029f, 0.0f, -0.469f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mAnkleRight", 26, -0.029f, 0.0f, -0.468f, 0.112f, 0.0f, -0.061f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFootRight", 27, 0.112f, 0.0f, -0.061f, 0.105f, -0.01f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle1Left", 16, 0.013f, 0.101f, 0.015f, -0.001f, 0.04f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle2Left", 29, -0.001f, 0.04f, -0.006f, -0.001f, 0.049f, -0.008f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle3Left", 30, -0.001f, 0.049f, -0.008f, -0.002f, 0.033f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex1Left", 16, 0.038f, 0.097f, 0.015f, 0.017f, 0.036f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex2Left", 32, 0.017f, 0.036f, -0.006f, 0.014f, 0.032f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex3Left", 33, 0.014f, 0.032f, -0.006f, 0.011f, 0.025f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing1Left", 16, -0.01f, 0.099f, 0.009f, -0.013f, 0.038f, -0.008f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing2Left", 35, -0.013f, 0.038f, -0.008f, -0.013f, 0.04f, -0.009f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing3Left", 36, -0.013f, 0.04f, -0.009f, -0.01f, 0.028f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky1Left", 16, -0.031f, 0.095f, 0.003f, -0.024f, 0.025f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky2Left", 38, -0.024f, 0.025f, -0.006f, -0.015f, 0.018f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky3Left", 39, -0.015f, 0.018f, -0.004f, -0.013f, 0.016f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb1Left", 16, 0.031f, 0.026f, 0.004f, 0.028f, 0.032f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb2Left", 41, 0.028f, 0.032f, -0.001f, 0.023f, 0.031f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb3Left", 42, 0.023f, 0.031f, -0.001f, 0.015f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle1Right", 20, 0.013f, -0.101f, 0.015f, -0.001f, -0.04f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle2Right", 44, -0.001f, -0.04f, -0.006f, -0.001f, -0.049f, -0.008f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandMiddle3Right", 45, -0.001f, -0.049f, -0.008f, -0.002f, -0.033f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex1Right", 20, 0.038f, -0.097f, 0.015f, 0.017f, -0.036f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex2Right", 47, 0.017f, -0.036f, -0.006f, 0.014f, -0.032f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandIndex3Right", 48, 0.014f, -0.032f, -0.006f, 0.011f, -0.025f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing1Right", 20, -0.01f, -0.099f, 0.009f, -0.013f, -0.038f, -0.008f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing2Right", 50, -0.013f, -0.038f, -0.008f, -0.013f, -0.04f, -0.009f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandRing3Right", 51, -0.013f, -0.04f, -0.009f, -0.01f, -0.028f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky1Right", 20, -0.031f, -0.095f, 0.003f, -0.024f, -0.025f, -0.006f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky2Right", 53, -0.024f, -0.025f, -0.006f, -0.015f, -0.018f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandPinky3Right", 54, -0.015f, -0.018f, -0.004f, -0.013f, -0.016f, -0.004f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb1Right", 20, 0.031f, -0.026f, 0.004f, 0.028f, -0.032f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb2Right", 56, 0.028f, -0.032f, -0.001f, 0.023f, -0.031f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHandThumb3Right", 57, 0.023f, -0.031f, -0.001f, 0.015f, -0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail1", 0, -0.116f, 0.0f, 0.047f, -0.197f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail2", 59, -0.197f, 0.0f, 0.0f, -0.168f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail3", 60, -0.168f, 0.0f, 0.0f, -0.142f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail4", 61, -0.142f, 0.0f, 0.0f, -0.112f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceRoot", 8, 0.025f, 0.0f, 0.045f, 0.02f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeAltRight", 63, 0.073f, -0.036f, 0.034f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeAltLeft", 63, 0.073f, 0.036f, 0.034f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceForeheadLeft", 63, 0.061f, 0.035f, 0.083f, 0.024f, 0.004f, 0.018f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceForeheadRight", 63, 0.061f, -0.035f, 0.083f, 0.024f, -0.004f, 0.018f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowOuterLeft", 63, 0.064f, 0.051f, 0.048f, 0.023f, 0.013f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowCenterLeft", 63, 0.07f, 0.043f, 0.056f, 0.027f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowInnerLeft", 63, 0.075f, 0.022f, 0.051f, 0.026f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowOuterRight", 63, 0.064f, -0.051f, 0.048f, 0.023f, -0.013f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowCenterRight", 63, 0.07f, -0.043f, 0.056f, 0.027f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyebrowInnerRight", 63, 0.075f, -0.022f, 0.051f, 0.026f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeLidUpperLeft", 63, 0.073f, 0.036f, 0.034f, 0.027f, 0.0f, 0.005f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeLidLowerLeft", 63, 0.073f, 0.036f, 0.034f, 0.024f, 0.0f, -0.007f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeLidUpperRight", 63, 0.073f, -0.036f, 0.034f, 0.027f, 0.0f, 0.005f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyeLidLowerRight", 63, 0.073f, -0.036f, 0.034f, 0.024f, 0.0f, -0.007f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEar1Left", 63, 0.0f, 0.08f, 0.002f, -0.019f, 0.018f, 0.025f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEar2Left", 78, -0.019f, 0.018f, 0.025f, 0.0f, 0.0f, 0.033f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEar1Right", 63, 0.0f, -0.08f, 0.002f, -0.019f, -0.018f, 0.025f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEar2Right", 80, -0.019f, -0.018f, 0.025f, 0.0f, 0.0f, 0.033f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceNoseLeft", 63, 0.086f, 0.015f, -0.004f, 0.015f, 0.004f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceNoseCenter", 63, 0.102f, 0.0f, 0.0f, 0.025f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceNoseRight", 63, 0.086f, -0.015f, -0.004f, 0.015f, -0.004f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceCheekLowerLeft", 63, 0.05f, 0.034f, -0.031f, 0.013f, 0.03f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceCheekUpperLeft", 63, 0.07f, 0.034f, -0.005f, 0.022f, 0.015f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceCheekLowerRight", 63, 0.05f, -0.034f, -0.031f, 0.013f, -0.03f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceCheekUpperRight", 63, 0.07f, -0.034f, -0.005f, 0.022f, -0.015f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceChin", 12, 0.074f, 0.0f, -0.054f, 0.021f, 0.0f, -0.018f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceTeethLower", 12, 0.021f, 0.0f, -0.039f, 0.035f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipLowerLeft", 90, 0.045f, 0.0f, 0.0f, 0.034f, 0.017f, 0.005f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipLowerRight", 90, 0.045f, 0.0f, 0.0f, 0.034f, -0.017f, 0.005f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipLowerCenter", 90, 0.045f, 0.0f, 0.0f, 0.04f, 0.0f, 0.002f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceTongueBase", 90, 0.039f, 0.0f, 0.005f, 0.022f, 0.0f, 0.007f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceTongueTip", 94, 0.022f, 0.0f, 0.007f, 0.01f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceJawShaper", 63, 0.0f, 0.0f, 0.0f, -0.017f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceForeheadCenter", 63, 0.069f, 0.0f, 0.065f, 0.036f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceNoseBase", 63, 0.094f, 0.0f, -0.016f, 0.014f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceTeethUpper", 63, 0.02f, 0.0f, -0.03f, 0.035f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipUpperLeft", 99, 0.045f, 0.0f, -0.003f, 0.041f, 0.015f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipUpperRight", 99, 0.045f, 0.0f, -0.003f, 0.041f, -0.015f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipCornerLeft", 99, 0.028f, -0.019f, -0.01f, 0.045f, 0.051f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipCornerRight", 99, 0.028f, 0.019f, -0.01f, 0.045f, -0.051f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceLipUpperCenter", 99, 0.045f, 0.0f, -0.003f, 0.043f, 0.0f, 0.002f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyecornerInnerLeft", 63, 0.075f, 0.017f, 0.032f, 0.016f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceEyecornerInnerRight", 63, 0.075f, -0.017f, 0.032f, 0.016f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mFaceNoseBridge", 63, 0.091f, 0.0f, 0.02f, 0.015f, 0.0f, 0.008f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWingsRoot", 6, -0.014f, 0.0f, 0.0f, -0.061f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing1Left", 108, -0.099f, 0.105f, 0.181f, -0.168f, 0.169f, 0.067f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing2Left", 109, -0.168f, 0.169f, 0.067f, -0.181f, 0.183f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing3Left", 110, -0.181f, 0.183f, 0.0f, -0.171f, 0.173f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing4Left", 111, -0.171f, 0.173f, 0.0f, -0.146f, 0.132f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing4FanLeft", 111, -0.171f, 0.173f, 0.0f, -0.068f, 0.062f, -0.159f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing1Right", 108, -0.099f, -0.105f, 0.181f, -0.168f, -0.169f, 0.067f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing2Right", 114, -0.168f, -0.169f, 0.067f, -0.181f, -0.183f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing3Right", 115, -0.181f, -0.183f, 0.0f, -0.171f, -0.173f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing4Right", 116, -0.171f, -0.173f, 0.0f, -0.146f, -0.132f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mWing4FanRight", 116, -0.171f, -0.173f, 0.0f, -0.068f, -0.062f, -0.159f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mToeRight", 28, 0.109f, 0.0f, 0.0f, 0.02f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mToeLeft", 24, 0.109f, 0.0f, 0.0f, 0.02f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail5", 62, -0.112f, 0.0f, 0.0f, -0.094f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mTail6", 121, -0.094f, 0.0f, 0.0f, -0.089f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mGroin", 0, 0.064f, 0.0f, -0.097f, 0.004f, 0.0f, -0.066f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimbsRoot", 0, -0.2f, 0.0f, 0.084f, -0.204f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb1Left", 124, -0.204f, 0.129f, -0.125f, 0.002f, -0.046f, -0.491f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb2Left", 125, 0.002f, -0.046f, -0.491f, -0.03f, -0.003f, -0.468f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb3Left", 126, -0.03f, -0.003f, -0.468f, 0.112f, 0.0f, -0.061f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb4Left", 127, 0.112f, 0.0f, -0.061f, 0.105f, 0.008f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb1Right", 124, -0.204f, -0.129f, -0.125f, 0.002f, 0.046f, -0.491f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb2Right", 129, 0.002f, 0.046f, -0.491f, -0.03f, 0.003f, -0.468f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb3Right", 130, -0.03f, 0.003f, -0.468f, 0.112f, 0.0f, -0.061f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"mHindLimb4Right", 131, 0.112f, 0.0f, -0.061f, 0.105f, -0.008f, 0.0f, 0.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f, 0},
    {"PELVIS", 0, -0.01f, 0.0f, -0.02f, 0.03f, 0.0f, 0.095f, 0.0f, 8.0f, 0.0f, 0.12f, 0.16f, 0.17f, 1},
    {"BUTT", 0, -0.06f, 0.0f, -0.1f, -0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.1f, 0.1f, 0.1f, 1},
    {"BELLY", 3, 0.028f, 0.0f, 0.04f, 0.028f, 0.0f, 0.094f, 0.0f, 8.0f, 0.0f, 0.09f, 0.13f, 0.15f, 1},
    {"LEFT_HANDLE", 3, 0.0f, 0.1f, 0.058f, 0.0f, 0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.05f, 0.05f, 0.05f, 1},
    {"RIGHT_HANDLE", 3, 0.0f, -0.1f, 0.058f, 0.0f, -0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.05f, 0.05f, 0.05f, 1},
    {"LOWER_BACK", 3, 0.0f, 0.0f, 0.023f, -0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.09f, 0.13f, 0.15f, 1},
    {"CHEST", 6, 0.028f, 0.0f, 0.07f, -0.096f, 0.0f, 0.152f, 0.0f, -10.0f, 0.0f, 0.11f, 0.15f, 0.2f, 1},
    {"LEFT_PEC", 6, 0.119f, 0.082f, 0.042f, 0.08f, 0.0f, -0.006f, 0.0f, 4.29f, 0.0f, 0.05f, 0.05f, 0.05f, 1},
    {"RIGHT_PEC", 6, 0.119f, -0.082f, 0.042f, 0.08f, 0.0f, -0.006f, 0.0f, 4.29f, 0.0f, 0.05f, 0.05f, 0.05f, 1},
    {"UPPER_BACK", 6, 0.0f, 0.0f, 0.017f, -0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.09f, 0.13f, 0.15f, 1},
    {"NECK", 7, 0.0f, 0.0f, 0.02f, 0.0f, 0.0f, 0.08f, 0.0f, 0.0f, 0.0f, 0.05f, 0.06f, 0.08f, 1},
    {"HEAD", 8, 0.02f, 0.0f, 0.07f, 0.0f, 0.0f, 0.1f, 0.0f, 0.0f, 0.0f, 0.11f, 0.09f, 0.12f, 1},
    {"L_CLAVICLE", 13, 0.02f, 0.0f, 0.02f, 0.0f, 0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.07f, 0.14f, 0.05f, 1},
    {"L_UPPER_ARM", 14, 0.0f, 0.12f, 0.01f, 0.0f, 0.13f, -0.003f, -5.0f, 0.0f, 0.0f, 0.05f, 0.17f, 0.05f, 1},
    {"L_LOWER_ARM", 15, 0.0f, 0.1f, 0.0f, 0.0f, 0.1f, -0.001f, -3.0f, 0.0f, 0.0f, 0.04f, 0.14f, 0.04f, 1},
    {"L_HAND", 16, 0.01f, 0.05f, 0.0f, 0.005f, 0.049f, -0.001f, -3.0f, 0.0f, -10.0f, 0.05f, 0.08f, 0.03f, 1},
    {"R_CLAVICLE", 17, 0.02f, 0.0f, 0.02f, 0.0f, -0.1f, 0.0f, 0.0f, 0.0f, 0.0f, 0.07f, 0.14f, 0.05f, 1},
    {"R_UPPER_ARM", 18, 0.0f, -0.12f, 0.01f, 0.0f, -0.13f, -0.003f, 5.0f, 0.0f, 0.0f, 0.05f, 0.17f, 0.05f, 1},
    {"R_LOWER_ARM", 19, 0.0f, -0.1f, 0.0f, 0.0f, -0.1f, -0.001f, 3.0f, 0.0f, 0.0f, 0.04f, 0.14f, 0.04f, 1},
    {"R_HAND", 20, 0.01f, -0.05f, 0.0f, 0.005f, -0.049f, -0.001f, 3.0f, 0.0f, 10.0f, 0.05f, 0.08f, 0.03f, 1},
    {"R_UPPER_LEG", 25, -0.02f, 0.05f, -0.22f, 0.0f, 0.0f, -0.2f, 0.0f, 0.0f, 0.0f, 0.09f, 0.09f, 0.32f, 1},
    {"R_LOWER_LEG", 26, -0.02f, 0.0f, -0.2f, -0.01f, 0.0f, -0.15f, 0.0f, 0.0f, 0.0f, 0.06f, 0.06f, 0.25f, 1},
    {"R_FOOT", 27, 0.077f, 0.0f, -0.041f, 0.089f, 0.0f, -0.026f, 0.0f, 10.0f, 0.0f, 0.13f, 0.05f, 0.05f, 1},
    {"L_UPPER_LEG", 21, -0.02f, -0.05f, -0.22f, 0.0f, 0.0f, -0.2f, 0.0f, 0.0f, 0.0f, 0.09f, 0.09f, 0.32f, 1},
    {"L_LOWER_LEG", 22, -0.02f, 0.0f, -0.2f, -0.01f, 0.0f, -0.15f, 0.0f, 0.0f, 0.0f, 0.06f, 0.06f, 0.25f, 1},
    {"L_FOOT", 23, 0.077f, 0.0f, -0.041f, 0.089f, 0.0f, -0.026f, 0.0f, 10.0f, 0.0f, 0.13f, 0.05f, 0.05f, 1},
};

static const DollPoint k_points[] = {
    {"Chest", 6, 0.15f, 0.0f, -0.1f, 0},
    {"Skull", 8, 0.0f, 0.0f, 0.15f, 0},
    {"Left Shoulder", 13, 0.0f, 0.0f, 0.08f, 0},
    {"Right Shoulder", 17, 0.0f, 0.0f, 0.08f, 0},
    {"Left Hand", 16, 0.0f, 0.08f, -0.02f, 1},
    {"Right Hand", 20, 0.0f, -0.08f, -0.02f, 2},
    {"Left Foot", 24, 0.0f, 0.0f, 0.0f, 0},
    {"Right Foot", 28, 0.0f, 0.0f, 0.0f, 0},
    {"Spine", 6, -0.15f, 0.0f, -0.1f, 0},
    {"Pelvis", 0, 0.0f, 0.0f, -0.15f, 0},
    {"Mouth", 8, 0.12f, 0.0f, 0.001f, 0},
    {"Chin", 8, 0.12f, 0.0f, -0.04f, 0},
    {"Left Ear", 8, 0.015f, 0.08f, 0.017f, 0},
    {"Right Ear", 8, 0.015f, -0.08f, 0.017f, 0},
    {"Left Eyeball", 10, 0.0f, 0.0f, 0.0f, 0},
    {"Right Eyeball", 11, 0.0f, 0.0f, 0.0f, 0},
    {"Nose", 8, 0.1f, 0.0f, 0.05f, 0},
    {"R Upper Arm", 18, 0.01f, -0.13f, 0.01f, 0},
    {"R Forearm", 19, 0.0f, -0.12f, 0.0f, 0},
    {"L Upper Arm", 14, 0.01f, 0.15f, -0.01f, 0},
    {"L Forearm", 15, 0.0f, 0.113f, 0.0f, 0},
    {"Right Hip", 25, 0.0f, 0.0f, 0.0f, 0},
    {"R Upper Leg", 25, -0.017f, 0.041f, -0.31f, 0},
    {"R Lower Leg", 26, -0.044f, -0.007f, -0.262f, 0},
    {"Left Hip", 21, 0.0f, 0.0f, 0.0f, 0},
    {"L Upper Leg", 21, -0.019f, -0.034f, -0.31f, 0},
    {"L Lower Leg", 22, -0.044f, -0.007f, -0.261f, 0},
    {"Stomach", 0, 0.092f, 0.0f, 0.088f, 0},
    {"Left Pec", 3, 0.104f, 0.082f, 0.247f, 0},
    {"Right Pec", 3, 0.104f, -0.082f, 0.247f, 0},
    {"Neck", 7, 0.0f, 0.0f, 0.0f, 0},
    {"Avatar Center", 0, 0.0f, 0.0f, 0.0f, 0},
    {"Left Ring Finger", 35, -0.006f, 0.019f, -0.002f, 0},
    {"Right Ring Finger", 50, -0.006f, -0.019f, -0.002f, 0},
    {"Jaw", 12, 0.0f, 0.0f, 0.0f, 0},
    {"Tail Base", 59, 0.0f, 0.0f, 0.0f, 0},
    {"Tail Tip", 122, 0.0f, 0.0f, 0.0f, 0},
    {"Left Wing", 112, 0.0f, 0.0f, 0.0f, 0},
    {"Right Wing", 117, 0.0f, 0.0f, 0.0f, 0},
    {"Alt Left Ear", 78, 0.0f, 0.0f, 0.0f, 0},
    {"Alt Right Ear", 80, 0.0f, 0.0f, 0.0f, 0},
    {"Alt Left Eye", 65, 0.0f, 0.0f, 0.0f, 0},
    {"Alt Right Eye", 64, 0.0f, 0.0f, 0.0f, 0},
    {"Tongue", 95, 0.0f, 0.0f, 0.0f, 0},
    {"Groin", 123, 0.0f, 0.0f, 0.0f, 0},
    {"Left Hind Foot", 128, 0.0f, 0.0f, 0.0f, 0},
    {"Right Hind Foot", 132, 0.0f, 0.0f, 0.0f, 0},
    {"Both Hands", 6, 0.15f, 0.0f, -0.1f, 3},
    {"Back", 6, -0.15f, 0.0f, -0.1f, 0},
};

_Static_assert(sizeof k_joints / sizeof k_joints[0] == DOLL_JOINTS, "bento joint table");
_Static_assert(sizeof k_points / sizeof k_points[0] == DOLL_ATTACH_POINTS, "attachment points");

int doll_engine_joint_count(void) { return DOLL_JOINTS; }

int doll_engine_joint_find(const char* name) {
    int i;
    if (!name || !name[0]) return -1;
    for (i = 0; i < DOLL_JOINTS; i++) {
        if (strcmp(k_joints[i].name, name) == 0) return i;
    }
    return -1;
}

int doll_engine_joint_at(int index, char* name, int name_len, int* parent, float pos[3]) {
    const DollJoint* j;
    if (index < 0 || index >= DOLL_JOINTS) return -1;
    j = &k_joints[index];
    if (name && name_len > 0) snprintf(name, (size_t)name_len, "%s", j->name);
    if (parent) *parent = j->parent;
    if (pos) {
        pos[0] = j->x;
        pos[1] = j->y;
        pos[2] = j->z;
    }
    return 0;
}

int doll_engine_joint_rest(int index, float rot[3], float scale[3], int* volume) {
    const DollJoint* j;
    if (index < 0 || index >= DOLL_JOINTS) return -1;
    j = &k_joints[index];
    if (rot) {
        rot[0] = j->rx;
        rot[1] = j->ry;
        rot[2] = j->rz;
    }
    if (scale) {
        scale[0] = j->sx;
        scale[1] = j->sy;
        scale[2] = j->sz;
    }
    if (volume) *volume = j->volume;
    return 0;
}

int doll_engine_joint_bind(int index, float height, float out[3]) {
    int chain[DOLL_JOINTS];
    int n = 0;
    int i;
    float x, y, z;
    if (!out || index < 0 || index >= DOLL_JOINTS) return -1;
    for (i = index; i >= 0 && n < DOLL_JOINTS; i = k_joints[i].parent) chain[n++] = i;
    x = y = z = 0.f;
    for (i = n - 1; i >= 0; i--) {
        const DollJoint* j = &k_joints[chain[i]];
        x += j->x * height;
        y += j->y * height;
        z += j->z * height;
    }
    out[0] = x;
    out[1] = y;
    out[2] = z;
    return 0;
}

int doll_engine_attach_count(void) { return DOLL_ATTACH_POINTS; }

int doll_engine_attach_find(const char* name) {
    int i;
    if (!name || !name[0]) return -1;
    for (i = 0; i < DOLL_ATTACH_POINTS; i++) {
        if (strcmp(k_points[i].name, name) == 0) return i;
    }
    return -1;
}

int doll_engine_attach_at(int index, char* name, int name_len, int* bone, float offset[3]) {
    const DollPoint* p;
    if (index < 0 || index >= DOLL_ATTACH_POINTS) return -1;
    p = &k_points[index];
    if (name && name_len > 0) snprintf(name, (size_t)name_len, "%s", p->name);
    if (bone) *bone = p->bone;
    if (offset) {
        offset[0] = p->x;
        offset[1] = p->y;
        offset[2] = p->z;
    }
    return 0;
}

int doll_engine_attach_claim(const char* name) {
    int i = doll_engine_attach_find(name);
    if (i < 0) return -1;
    return k_points[i].claim;
}

