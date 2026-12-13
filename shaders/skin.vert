#version 450

layout(location = 0) in vec3 inPos;
layout(location = 1) in vec3 inNormal;
layout(location = 2) in vec4 inJoints;
layout(location = 3) in vec4 inWeights;
layout(location = 4) in vec2 inUv;
layout(location = 5) in vec3 inColor;

layout(location = 0) out vec3 vNormal;
layout(location = 1) out vec3 vWorld;
layout(location = 2) out vec2 vUv;
layout(location = 3) out vec3 vColor;

layout(std140, set = 0, binding = 0) uniform Frame {
    mat4 viewProj;
    vec4 lightDir;
    vec4 cameraPos;
} frame;

layout(std140, set = 0, binding = 1) uniform Bones {
    mat4 skin[64];
} bones;

// Sits after the fragment albedo. Eleven stage layers, plus the floor behind them.
layout(push_constant) uniform Push {
    layout(offset = 16) float layer;
} push;

void main() {
    int j0 = clamp(int(inJoints.x + 0.5), 0, 63);
    int j1 = clamp(int(inJoints.y + 0.5), 0, 63);
    int j2 = clamp(int(inJoints.z + 0.5), 0, 63);
    int j3 = clamp(int(inJoints.w + 0.5), 0, 63);
    float wsum = inWeights.x + inWeights.y + inWeights.z + inWeights.w;
    mat4 m = mat4(1.0);
    if (wsum >= 0.001) {
        m = inWeights.x * bones.skin[j0]
          + inWeights.y * bones.skin[j1]
          + inWeights.z * bones.skin[j2]
          + inWeights.w * bones.skin[j3];
    }
    vec4 world = m * vec4(inPos, 1.0);
    vWorld = world.xyz;
    vNormal = mat3(m) * inNormal;
    vUv = inUv;
    vColor = inColor;
    vec4 clip = frame.viewProj * world;
    // Screen x and y stay on the real projection. Depth is the layer, so moving
    // someone forward in the stack does not slide them across the picture.
    // A little of the real depth remains, so a face still sorts against itself.
    float geo = clamp(clip.z / max(abs(clip.w), 1e-4), 0.0, 1.0);
    float band = 1.0 / 13.0;
    float slot = 5.0 - clamp(push.layer, -6.0, 5.0);
    float zNdc = 0.02 + slot * band + geo * (band * 0.82);
    gl_Position = vec4(clip.x, clip.y, zNdc * clip.w, clip.w);
}
