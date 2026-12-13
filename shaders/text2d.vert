#version 450

layout(location = 0) in vec2 inPos;
layout(location = 1) in vec2 inUv;

layout(location = 0) out vec2 vUv;

layout(push_constant) uniform Push {
    vec4 rect;
    vec4 color;
} push;

void main() {
    vec2 xy = push.rect.xy + inPos * push.rect.zw;
    gl_Position = vec4(xy * 2.0 - 1.0, 0.0, 1.0);
    vUv = inUv;
}
