#version 450

layout(location = 0) in vec3 vNormal;
layout(location = 1) in vec3 vWorld;
layout(location = 3) in vec3 vColor;
layout(location = 0) out vec4 outColor;

layout(std140, set = 0, binding = 0) uniform Frame {
    mat4 viewProj;
    vec4 lightDir;
    vec4 cameraPos;
} frame;

layout(push_constant) uniform Push {
    vec4 albedo;
} push;

void main() {
    vec3 n = vNormal;
    float len2 = dot(n, n);
    n = len2 > 1e-8 ? normalize(n) : vec3(0.0, 0.0, 1.0);
    vec3 light = normalize(frame.lightDir.xyz);
    vec3 view = normalize(frame.cameraPos.xyz - vWorld);
    float wrap = clamp(dot(n, light) * 0.62 + 0.48, 0.0, 1.0);
    float rim = pow(clamp(1.0 - max(dot(n, view), 0.0), 0.0, 1.0), 2.4);
    vec3 key = vec3(1.0, 0.96, 0.90);
    vec3 fill = vec3(0.62, 0.58, 0.54);
    vec3 albedo = push.albedo.rgb * vColor;
    // A screen sets alpha above 1 so text and a WebP stay the colors they are.
    if (push.albedo.a > 1.5) {
        outColor = vec4(albedo, 1.0);
        return;
    }
    // A ghost shell keeps only the silhouette. The body is already in the frame.
    // Blend stays off, so the rim is opaque and the inside is discarded.
    if (push.albedo.a < 0.95) {
        float edge = pow(clamp(1.0 - max(dot(n, view), 0.0), 0.0, 1.0), 1.35);
        if (edge < 0.38) discard;
        outColor = vec4(mix(albedo, vec3(0.78, 0.90, 1.0), 0.45) * (0.55 + edge), 1.0);
        return;
    }
    vec3 color = albedo * (fill * 0.50 + key * wrap * 0.72);
    color += rim * vec3(0.85, 0.72, 0.55) * 0.22;
    vec3 halfv = normalize(light + view);
    float spec = pow(max(dot(n, halfv), 0.0), 56.0) * 0.06;
    color += spec * key;
    outColor = vec4(color, 1.0);
}
