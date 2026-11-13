#version 330 core

in vec2 vUV;
out vec4 fragOut; // R = seedX (-1 if non-seed), G = seedY, B = inOmega (0 or 1), A = creaseFlag

uniform sampler2D uLineTex;   // RGBA normalized [0..1]
uniform sampler2D uFlatTex;   // RGBA normalized [0..1]
uniform sampler2D uGuideTex;  // RGBA normalized [0..1]
uniform vec2 uResolution;
uniform float uLineThresh;
uniform float uFlatThresh;
uniform int uUseGuides;

bool isCreaseColor(vec4 g) {
    if (uUseGuides == 0 || g.a < 0.15) return false;
    // Deep Violet #5C2D91 -> (0.3608, 0.1765, 0.5686)
    vec3 creaseRGB = vec3(92.0 / 255.0, 45.0 / 255.0, 145.0 / 255.0);
    return distance(g.rgb, creaseRGB) < 0.22;
}

void main() {
    ivec2 px = ivec2(gl_FragCoord.xy);
    ivec2 maxPx = ivec2(uResolution) - ivec2(1);

    vec4 flatCenter = texelFetch(uFlatTex, px, 0);
    bool inOmega = flatCenter.a > (10.0 / 255.0);

    if (!inOmega) {
        fragOut = vec4(-1.0, -1.0, 0.0, 0.0);
        return;
    }

    vec4 lineCenter = texelFetch(uLineTex, px, 0);
    bool isEdge = (lineCenter.a > uLineThresh);

    // Outer silhouette boundary check (4-neighborhood)
    ivec2 pxL = clamp(px + ivec2(-1, 0), ivec2(0), maxPx);
    ivec2 pxR = clamp(px + ivec2( 1, 0), ivec2(0), maxPx);
    ivec2 pxU = clamp(px + ivec2( 0,-1), ivec2(0), maxPx);
    ivec2 pxD = clamp(px + ivec2( 0, 1), ivec2(0), maxPx);

    vec4 flatL = texelFetch(uFlatTex, pxL, 0);
    vec4 flatR = texelFetch(uFlatTex, pxR, 0);
    vec4 flatU = texelFetch(uFlatTex, pxU, 0);
    vec4 flatD = texelFetch(uFlatTex, pxD, 0);

    if (px.x == 0 || px.x == maxPx.x || px.y == 0 || px.y == maxPx.y ||
        flatL.a <= (10.0 / 255.0) || flatR.a <= (10.0 / 255.0) ||
        flatU.a <= (10.0 / 255.0) || flatD.a <= (10.0 / 255.0)) {
        isEdge = true;
    }

    // Flat color RGB discontinuity
    vec3 dx = flatR.rgb - flatCenter.rgb;
    vec3 dy = flatD.rgb - flatCenter.rgb;
    float gradMag = sqrt(dot(dx, dx) + dot(dy, dy));
    if (gradMag > uFlatThresh) {
        isEdge = true;
    }

    // Tier 2 Crease guide stroke injection into E
    vec4 guideCenter = texelFetch(uGuideTex, px, 0);
    bool isCrease = isCreaseColor(guideCenter);
    if (isCrease) {
        isEdge = true;
    }

    if (isEdge) {
        fragOut = vec4(float(px.x), float(px.y), 1.0, isCrease ? 1.0 : 0.0);
    } else {
        fragOut = vec4(-1.0, -1.0, 1.0, 0.0);
    }
}
