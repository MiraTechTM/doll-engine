#version 450

layout(location = 0) in vec3 inPos;
layout(location = 1) in vec2 inUv;

layout(location = 0) out vec2 vUv;

layout(std140, set = 0, binding = 0) uniform Frame {
    mat4 viewProj;
} frame;

layout(push_constant) uniform Push {
    mat4 model;
    vec4 color;
} push;

void main() {
    gl_Position = frame.viewProj * push.model * vec4(inPos, 1.0);
    vUv = inUv;
}
