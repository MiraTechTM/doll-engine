#version 450

layout(location = 2) in vec2 vUv;
layout(location = 0) out vec4 outColor;

layout(push_constant) uniform Push {
    vec4 albedo;
} push;

void main() {
    float d = length(vUv - vec2(0.5)) * 2.0;
    float falloff = clamp(1.0 - d, 0.0, 1.0);
    falloff = falloff * falloff;
    float a = falloff * push.albedo.a;
    if (a < 0.004) discard;
    outColor = vec4(push.albedo.rgb * a, a);
}
