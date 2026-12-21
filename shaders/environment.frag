#version 330 core
// Raw byte order matches the CPU environment buffer, including BGRA pigments.
uniform sampler2D depthField;
uniform sampler2D pigment;
uniform float radius;
out vec4 result;
const ivec2 dirs[8] = ivec2[8](ivec2(1,0),ivec2(1,1),ivec2(0,1),ivec2(-1,1),
                              ivec2(-1,0),ivec2(-1,-1),ivec2(0,-1),ivec2(1,-1));
bool outside(ivec2 p, ivec2 size) {
    return any(lessThan(p,ivec2(0))) || any(greaterThanEqual(p,size));
}
void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    ivec2 size = textureSize(depthField,0);
    vec4 base = texelFetch(depthField,p,0);
    if (base.a == 0) { result = vec4(0); return; }
    vec3 color = texelFetch(pigment,p,0).rgb;
    vec3 sum = color;
    float weight = 1, ambient = 0;
    for (int k=0;k<8;k++) {
        float horizon = 0;
        for (int d=1;float(d)<radius;d*=2) {
            ivec2 q = p + d*dirs[k];
            if (outside(q,size)) break;
            vec4 field = texelFetch(depthField,q,0);
            if (field.a == 0) break;
            float reach = radius*(.55+.45*field.b);
            float falloff = max(0.,1.-(k%2==1 ? 1.4142 : 1.)*float(d)/reach);
            horizon = max(horizon,falloff*smoothstep(.025,.42,field.r-base.r)*field.a);
        }
        ambient += horizon;
        ivec2 q = p + dirs[k]*int(radius*(k%2==1 ? .85 : 1.35));
        if (outside(q,size)) continue;
        vec4 c = texelFetch(pigment,q,0);
        vec3 diff = (color-c.rgb)*255.;
        float a = texelFetch(depthField,q,0).a*(.18+.82*min(1.,dot(diff,diff)/18000.));
        weight += a;
        sum += c.rgb*a;
    }
    result = vec4(sum/weight,clamp(ambient/3.,0.,1.));
}
