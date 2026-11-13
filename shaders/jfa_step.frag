#version 330 core

in vec2 vUV;
out vec4 fragOut;

uniform sampler2D uSeedTex;
uniform vec2 uResolution;
uniform int uStep;

void main() {
    ivec2 px = ivec2(gl_FragCoord.xy);
    ivec2 maxPx = ivec2(uResolution) - ivec2(1);

    vec4 centerData = texelFetch(uSeedTex, px, 0);
    if (centerData.b < 0.5) {
        fragOut = centerData;
        return;
    }

    vec2 pos = vec2(px);
    vec2 bestSeed = centerData.xy;
    float bestDist2 = (bestSeed.x >= 0.0) ? dot(pos - bestSeed, pos - bestSeed) : 1e20;

    for (int dy = -1; dy <= 1; ++dy) {
        for (int dx = -1; dx <= 1; ++dx) {
            if (dx == 0 && dy == 0) continue;
            ivec2 samplePx = clamp(px + ivec2(dx * uStep, dy * uStep), ivec2(0), maxPx);
            vec4 neighbor = texelFetch(uSeedTex, samplePx, 0);
            if (neighbor.b > 0.5 && neighbor.x >= 0.0) {
                vec2 diff = pos - neighbor.xy;
                float d2 = dot(diff, diff);
                if (d2 < bestDist2) {
                    bestDist2 = d2;
                    bestSeed = neighbor.xy;
                }
            }
        }
    }

    fragOut = vec4(bestSeed, centerData.b, centerData.a);
}
