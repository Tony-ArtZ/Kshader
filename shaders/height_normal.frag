#version 330 core

in vec2 vUV;
out vec4 fragOut; // RGB = Normal [-1..1], A = inOmega (0 or 1)

uniform sampler2D uSeedTex;
uniform sampler2D uGuideTex;
uniform vec2 uResolution;
uniform float uRadius;
uniform float uDepth;
uniform int uProfile;      // 0 = Spherical Dome, 1 = Smooth Bevel, 2 = Sharp Chisel
uniform float uChiselGamma;
uniform float uSmoothSigma;
uniform int uUseGuides;

float evalHeightAt(ivec2 px, ivec2 maxPx) {
    ivec2 cpx = clamp(px, ivec2(0), maxPx);
    vec4 seed = texelFetch(uSeedTex, cpx, 0);
    if (seed.b < 0.5 || seed.x < 0.0) {
        return 0.0;
    }
    float dist = length(vec2(cpx) - seed.xy);
    float d = dist / max(uRadius, 1.0);
    float dClamped = min(d, 1.0);

    float h = 0.0;
    if (uProfile == 0) {
        // Spherical Dome: steep slope at edge connects shadow to line art with zero gap
        float inv = 1.0 - dClamped;
        h = sqrt(max(0.0, 1.0 - inv * inv));
        if (d > 1.0) {
            float over = d - 1.0;
            h += 0.20 * (over / (over + 1.0));
        }
    } else if (uProfile == 1) {
        // Smooth Organic Bevel: d^0.6 provides a gentle, rounded character bevel
        h = pow(dClamped, 0.60);
        if (d > 1.0) {
            float over = d - 1.0;
            h += 0.15 * (over / (over + 1.0));
        }
    } else {
        h = pow(dClamped, max(0.2, uChiselGamma));
        if (d > 1.0) {
            float over = d - 1.0;
            h += 0.15 * (over / (over + 1.0));
        }
    }

    // Tier 2 Ridge stroke (#FFE066) boosts elevation crest
    if (uUseGuides == 1) {
        vec4 g = texelFetch(uGuideTex, cpx, 0);
        if (g.a > 0.15) {
            vec3 ridgeRGB = vec3(1.0, 224.0 / 255.0, 102.0 / 255.0);
            if (distance(g.rgb, ridgeRGB) < 0.25) {
                h += 0.45 * g.a;
            }
        }
    }
    return h;
}

float smoothedHeight(ivec2 px, ivec2 maxPx) {
    if (uSmoothSigma <= 0.1) {
        return evalHeightAt(px, maxPx);
    }
    int rad = clamp(int(ceil(uSmoothSigma * 2.0)), 1, 16);
    float twoSigma2 = 2.0 * uSmoothSigma * uSmoothSigma;
    float sumH = 0.0;
    float sumW = 0.0;
    for (int dy = -rad; dy <= rad; ++dy) {
        for (int dx = -rad; dx <= rad; ++dx) {
            float w = exp(-float(dx * dx + dy * dy) / twoSigma2);
            sumH += evalHeightAt(px + ivec2(dx, dy), maxPx) * w;
            sumW += w;
        }
    }
    return sumH / max(sumW, 1e-6);
}

void main() {
    ivec2 px = ivec2(gl_FragCoord.xy);
    ivec2 maxPx = ivec2(uResolution) - ivec2(1);

    vec4 seed = texelFetch(uSeedTex, px, 0);
    if (seed.b < 0.5) {
        fragOut = vec4(0.0, 0.0, 1.0, 0.0);
        return;
    }

    // 3x3 Scharr gradients
    float hTL = smoothedHeight(px + ivec2(-1, -1), maxPx);
    float hTC = smoothedHeight(px + ivec2( 0, -1), maxPx);
    float hTR = smoothedHeight(px + ivec2( 1, -1), maxPx);
    float hML = smoothedHeight(px + ivec2(-1,  0), maxPx);
    float hMR = smoothedHeight(px + ivec2( 1,  0), maxPx);
    float hBL = smoothedHeight(px + ivec2(-1,  1), maxPx);
    float hBC = smoothedHeight(px + ivec2( 0,  1), maxPx);
    float hBR = smoothedHeight(px + ivec2( 1,  1), maxPx);

    float dxDiv = (px.x > 0 && px.x < maxPx.x) ? 32.0 : 16.0;
    float dyDiv = (px.y > 0 && px.y < maxPx.y) ? 32.0 : 16.0;

    float dHdx = (3.0 * hTR + 10.0 * hMR + 3.0 * hBR - 3.0 * hTL - 10.0 * hML - 3.0 * hBL) / dxDiv;
    float dHdy = (3.0 * hBL + 10.0 * hBC + 3.0 * hBR - 3.0 * hTL - 10.0 * hTC - 3.0 * hTR) / dyDiv;

    float slopeScale = uDepth * max(uRadius, 5.0) * 0.75;
    vec3 n = normalize(vec3(-slopeScale * dHdx, slopeScale * dHdy, 1.0));
    fragOut = vec4(n, 1.0);
}
