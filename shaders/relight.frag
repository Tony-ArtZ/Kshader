#version 330 core

in vec2 vUV;
layout(location = 0) out vec4 outShadow;    // RGBA [0..1] for Multiply layer
layout(location = 1) out vec4 outMainLight; // RGBA [0..1] for Soft Light layer
layout(location = 2) out vec4 outHighlight; // RGBA [0..1] for Screen layer

uniform sampler2D uNormalTex; // RGB = unnormalized/normalized N, A = inOmega
uniform vec3 uLightDir;
uniform vec3 uMainLightColor;
uniform float uMainLightIntensity;
uniform vec3 uHighlightColor;
uniform float uHighlightIntensity;
uniform vec3 uShadowColor;
uniform float uShadowOpacity;
uniform int uShadingMode;     // 0 = Smooth, 1 = Cel (2-Tone), 2 = Cel (3-Tone)
uniform float uShadowThresh;
uniform float uSoftness;
uniform float uHighThresh;
uniform float uWrap;

void main() {
    ivec2 px = ivec2(gl_FragCoord.xy);
    vec4 nData = texelFetch(uNormalTex, px, 0);
    if (nData.a < 0.5) {
        outShadow = vec4(1.0, 1.0, 1.0, 0.0);
        outMainLight = vec4(0.0, 0.0, 0.0, 0.0);
        outHighlight = vec4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    float nLen = length(nData.xyz);
    vec3 N = (nLen > 1e-6) ? (nData.xyz / nLen) : vec3(0.0, 0.0, 1.0);

    float d = dot(N, uLightDir);
    float diff = clamp((d + uWrap) / (1.0 + uWrap), 0.0, 1.0);

    float mShadow = 0.0;
    float mHigh = 0.0;

    if (uShadingMode == 0) {
        // Smooth mode
        float fs = max(0.005, uSoftness);
        float fh = max(0.005, uSoftness * 0.85);
        mShadow = 1.0 - smoothstep(uShadowThresh - fs, uShadowThresh + fs, diff);
        mHigh = smoothstep(uHighThresh - fh, uHighThresh + fh, diff);
    } else if (uShadingMode == 1) {
        // Cel 2-Tone
        float eps = clamp(uSoftness * 0.12, 0.002, 0.03);
        mShadow = 1.0 - smoothstep(uShadowThresh - eps, uShadowThresh + eps, diff);
        mHigh = smoothstep(uHighThresh - eps, uHighThresh + eps, diff);
    } else {
        // Cel 3-Tone (mid shadow + deep core shadow + highlight)
        float eps = clamp(uSoftness * 0.12, 0.002, 0.03);
        float mMid = 1.0 - smoothstep(uShadowThresh - eps, uShadowThresh + eps, diff);
        float deepT = uShadowThresh * 0.55;
        float mDeep = 1.0 - smoothstep(deepT - eps, deepT + eps, diff);
        mShadow = 0.55 * mMid + 0.45 * mDeep;
        mHigh = smoothstep(uHighThresh - eps, uHighThresh + eps, diff);
    }

    float shadowAlpha = clamp(mShadow * uShadowOpacity, 0.0, 1.0);
    vec3 shadowRGB = uShadowColor;
    if (mShadow > 0.001 && mShadow < 0.65) {
        float t = mShadow / 0.65;
        // Warm saturation boost in terminator transition
        shadowRGB = uShadowColor + (vec3(1.0) - uShadowColor) * vec3(0.22, 0.16, 0.10) * (1.0 - t);
    }
    outShadow = vec4(shadowRGB, shadowAlpha);

    float mLight = clamp(1.0 - mShadow, 0.0, 1.0);
    float mainLightAlpha = clamp(mLight * uMainLightIntensity, 0.0, 1.0);
    outMainLight = vec4(uMainLightColor, mainLightAlpha);

    float highAlpha = clamp(mHigh * uHighlightIntensity, 0.0, 1.0);
    outHighlight = vec4(uHighlightColor, highAlpha);
}
