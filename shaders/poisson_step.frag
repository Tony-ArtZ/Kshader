#version 330 core

in vec2 vUV;
out vec4 fragOut;

uniform sampler2D uCurrNormalTex;
uniform sampler2D uAutoNormalTex;
uniform sampler2D uGuideTex;
uniform vec2 uResolution;
uniform float uLambda; // Auto-inflation retention [0.001..0.2]
uniform int uStep;

bool matchGuideNormal(vec4 g, out vec3 targetN, out bool isCrease) {
    isCrease = false;
    targetN = vec3(0.0, 0.0, 1.0);
    if (g.a < 0.15) return false;

    vec3 cRidge   = vec3(1.000, 0.878, 0.400); // #FFE066
    vec3 cCrease  = vec3(0.361, 0.176, 0.569); // #5C2D91
    vec3 cFlat    = vec3(0.302, 0.816, 0.882); // #4DD0E1
    vec3 cUp      = vec3(1.000, 0.420, 0.420); // #FF6B6B
    vec3 cDown    = vec3(0.306, 0.804, 0.769); // #4ECDC4
    vec3 cLeft    = vec3(0.627, 0.424, 0.835); // #A06CD5
    vec3 cRight   = vec3(1.000, 0.624, 0.110); // #FF9F1C

    float dMin = 10.0;
    int idx = -1;

    float d0 = distance(g.rgb, cRidge);  if (d0 < dMin) { dMin = d0; idx = 0; }
    float d1 = distance(g.rgb, cCrease); if (d1 < dMin) { dMin = d1; idx = 1; }
    float d2 = distance(g.rgb, cFlat);   if (d2 < dMin) { dMin = d2; idx = 2; }
    float d3 = distance(g.rgb, cUp);     if (d3 < dMin) { dMin = d3; idx = 3; }
    float d4 = distance(g.rgb, cDown);   if (d4 < dMin) { dMin = d4; idx = 4; }
    float d5 = distance(g.rgb, cLeft);   if (d5 < dMin) { dMin = d5; idx = 5; }
    float d6 = distance(g.rgb, cRight);  if (d6 < dMin) { dMin = d6; idx = 6; }

    if (dMin > 0.28) return false;

    const float S = 0.70710678;
    if (idx == 0) {
        targetN = vec3(0.0, 0.0, 1.0);
        return true;
    } else if (idx == 1) {
        isCrease = true;
        return false; // Crease acts as a diffusion barrier rather than flat pin
    } else if (idx == 2) {
        targetN = vec3(0.0, 0.0, 1.0);
        return true;
    } else if (idx == 3) {
        targetN = vec3(0.0, S, S);
        return true;
    } else if (idx == 4) {
        targetN = vec3(0.0, -S, S);
        return true;
    } else if (idx == 5) {
        targetN = vec3(-S, 0.0, S);
        return true;
    } else if (idx == 6) {
        targetN = vec3(S, 0.0, S);
        return true;
    }
    return false;
}

void main() {
    ivec2 px = ivec2(gl_FragCoord.xy);
    ivec2 maxPx = ivec2(uResolution) - ivec2(1);

    vec4 autoSample = texelFetch(uAutoNormalTex, px, 0);
    if (autoSample.a < 0.5) {
        fragOut = vec4(0.0, 0.0, 1.0, 0.0);
        return;
    }

    vec3 sumNeighbors = vec3(0.0);
    float count = 0.0;

    int stepSz = max(uStep, 1);
    ivec2 offsets[4] = ivec2[4](ivec2(-1, 0), ivec2(1, 0), ivec2(0, -1), ivec2(0, 1));
    for (int i = 0; i < 4; ++i) {
        ivec2 npx = px + offsets[i] * stepSz;
        if (npx.x < 0 || npx.x > maxPx.x || npx.y < 0 || npx.y > maxPx.y) continue;

        vec4 nSample = texelFetch(uCurrNormalTex, npx, 0);
        if (nSample.a < 0.5) continue;

        vec3 dummyN;
        bool neighborCrease = false;
        matchGuideNormal(texelFetch(uGuideTex, npx, 0), dummyN, neighborCrease);
        if (neighborCrease) continue;

        sumNeighbors += nSample.xyz;
        count += 1.0;
    }

    vec3 solved = (sumNeighbors + uLambda * autoSample.xyz) / max(count + uLambda, 1e-5);

    vec4 gCenter = texelFetch(uGuideTex, px, 0);
    vec3 guideN;
    bool selfCrease = false;
    if (matchGuideNormal(gCenter, guideN, selfCrease)) {
        solved = mix(solved, guideN, clamp(gCenter.a, 0.0, 1.0));
    }

    float sLen = length(solved);
    fragOut = vec4(sLen > 1e-6 ? (solved / sLen) : vec3(0.0, 0.0, 1.0), 1.0);
}
