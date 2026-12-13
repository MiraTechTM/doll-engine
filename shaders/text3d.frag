#version 450

layout(location = 0) in vec2 vUv;
layout(location = 0) out vec4 outColor;

layout(set = 0, binding = 1) uniform sampler2D glyph;
layout(push_constant) uniform Push {
    mat4 model;
    vec4 color;
} push;

void main() {
    float coverage = texture(glyph, vUv).r;
    outColor = vec4(push.color.rgb, push.color.a * coverage);
}
