/* Cached environment light and interactive direct lighting. All color
 * components are in Krita's U8 BGRA order, including the palette. */
typedef struct {
  float key[4], glint[4], shadow[4];
  float direction[3], point[3];
  float span, volume, threshold, softness, specular, wrap;
  int mode, has_depth;
  float tint[4];
} Lighting;

static uint8_t channel(float v) {
  return (uint8_t)(clampf(v, 0, 1) * 255 + 0.5f);
}

/* Gather nearby pigment on the far side of contact edges. Store the
 * reflected color separately from the ambient occlusion in alpha. */
KSHADER_API void kshader_environment(const uint8_t *flat, const uint8_t *field,
                                     int w, int h, float span, int first,
                                     int last, uint8_t *ambient) {
  static const int dirs[8][2] = {{1, 0},  {1, 1},   {0, 1},  {-1, 1},
                                 {-1, 0}, {-1, -1}, {0, -1}, {1, -1}};
  float radius = clampf(span * .025f, 3, 72);
  for (int y = first; y < last; y++) {
    for (int x = 0; x < w; x++) {
      int i = 4 * (y * w + x);
      if (!field[i + COVERAGE])
        continue;
      float occlusion = 0, sum[3] = {0}, weight = 0;
      for (int k = 0; k < 8; k++) {
        float horizon = 0;
        for (int d = 1; d < radius; d *= 2) {
          int sx = x + d * dirs[k][0], sy = y + d * dirs[k][1];
          if (sx < 0 || sy < 0 || sx >= w || sy >= h)
            break;
          int j = 4 * (sy * w + sx);
          if (!field[j + COVERAGE])
            break;
          float delta = ((int)field[j + LIFT] - field[i + LIFT]) / 255.0f;
          float reach = radius * (.55f + .45f * field[j + THICKNESS] / 255.0f);
          float distance = (k % 2 ? 1.4142f : 1) * d;
          float falloff = fmaxf(0, 1 - distance / reach);
          horizon = fmaxf(horizon, falloff * smoothstepf(.025f, .42f, delta) *
                                       field[j + COVERAGE] / 255.0f);
        }
        occlusion += horizon;
        int d = (int)(radius * (k % 2 ? .85f : 1.35f));
        int sx = x + d * dirs[k][0], sy = y + d * dirs[k][1];
        if (sx < 0 || sy < 0 || sx >= w || sy >= h)
          continue;
        int j = 4 * (sy * w + sx);
        float a = field[j + COVERAGE] / 255.0f;
        /* Pigment from a different color patch contributes more. */
        a *= 0.18f +
             0.82f * fminf(1, color_distance(flat + i, flat + j) / 18000.0f);
        weight += a;
        for (int c = 0; c < 3; ++c)
          sum[c] += flat[j + c] * a;
      }
      for (int c = 0; c < 3; ++c)
        ambient[i + c] = (uint8_t)((sum[c] + flat[i + c]) / (1 + weight) + .5f);
      ambient[i + 3] = channel(occlusion / 3);
    }
  }
}

KSHADER_API void kshader_shade_rows(const float *normals, const uint8_t *flat,
                                    const uint8_t *field,
                                    const uint8_t *ambient, int w, int h,
                                    int first, int last, const Lighting *s,
                                    uint8_t *shadow, uint8_t *key,
                                    uint8_t *glint) {
  RayStep steps[64];
  float volume = s->has_depth ? s->volume : 0;
  int count = light_ray(steps, s->direction[0], s->direction[1],
                        s->direction[2], s->span, volume, !s->mode);
  float feather =
      s->mode ? clampf(s->softness * .12f, .004f, .03f) : s->softness;
  for (int y = first; y < last; y++) {
    for (int x = 0; x < w; x++) {
      int idx = y * w + x, i = 4 * idx;
      if (!field[i + COVERAGE])
        continue;
      float nx = normals[3 * idx] * s->volume,
            ny = normals[3 * idx + 1] * s->volume;
      float nz = fmaxf(.05f, normals[3 * idx + 2]);
      float inv = 1 / sqrtf(nx * nx + ny * ny + nz * nz);
      nx *= inv;
      ny *= inv;
      nz *= inv;
      float lx = s->direction[0], ly = s->direction[1], lz = s->direction[2],
            energy = 1;
      if (s->point[2] > 0) {
        float range = s->point[2];
        lx = s->point[0] - x;
        ly = y - s->point[1];
        lz = range * .38f;
        float r2 = lx * lx + ly * ly;
        inv = 1 / sqrtf(r2 + lz * lz);
        lx *= inv;
        ly *= inv;
        lz *= inv;
        energy = 1 / (1 + 2.8f * r2 / (range * range));
        count = light_ray(steps, lx, ly, lz, s->span, volume, !s->mode);
      }
      float cast = cast_shadow(field, w, h, x, y, steps, count);
      float diffuse =
          clampf((nx * lx + ny * ly + nz * lz + s->wrap) / (1 + s->wrap), 0, 1);
      float shade = 1 - smoothstepf(s->threshold - feather,
                                    s->threshold + feather, diffuse);
      if (s->mode == 0) {
        /* Keep a continuous midtone across the light side. Soften depth
         * steps when the surface is already turned away from the light. */
        shade = .74f * shade + .26f * (1 - diffuse);
        cast *= .78f;
      } else if (s->mode == 2) {
        float deep = .55f * s->threshold;
        shade =
            .55f * shade +
            .45f * (1 - smoothstepf(deep - feather, deep + feather, diffuse));
      }
      float contact = ambient[i + 3] / 255.0f * clampf(volume, 0, 1.5f);
      float darkness = fmaxf(shade, cast * .92f);
      float fill = 1 - .30f * smoothstepf(0, .65f, -lz);
      float alpha = darkness * s->shadow[3] * fill;
      alpha += (1 - alpha) * s->shadow[3] * .48f * contact;
      for (int c = 0; c < 3; c++)
        shadow[i + c] = channel(s->shadow[c]);
      alpha *= tint_shadow(flat + i, shadow + i);
      /* Use the view/light half-vector and reduce broad specular washes on
       * dark and saturated pigments. Fresnel rims follow the lit edge. */
      float lum =
          (19 * flat[i] + 183 * flat[i + 1] + 54 * flat[i + 2]) / 65280.0f;
      float halfdot = (nx * lx + ny * ly + nz * (1 + lz)) /
                      sqrtf(fmaxf(.0001f, 2 + 2 * lz));
      /* Restrict hard glints to a smaller arc on cel-shaded surfaces. */
      float peak = .85f + .13f * s->specular + (s->mode ? .021f : 0);
      float spec =
          smoothstepf(peak - (s->mode ? .014f : .09f), peak + .015f, halfdot);
      spec *= smoothstepf(.3f, .78f, diffuse) * (.33f + .67f * lum);
      float edge = 1 - nz;
      float rim = smoothstepf(.04f, .78f, edge) *
                  smoothstepf(.05f, .92f, nx * lx + ny * ly - lz * .34f);
      rim *= 1 - smoothstepf(-.15f, .45f, lz);
      /* Front light should not turn broad flat patches into white glints. */
      if (s->mode)
        spec *= .45f + .55f * smoothstepf(.01f, .16f, edge);
      else
        spec *= .58f + .42f * smoothstepf(.015f, .18f, edge);
      float direct = fmaxf(spec, rim) * (1 - cast);
      float bounce =
          .16f * darkness * (1 - .65f * contact) * (.35f + .65f * edge);
      /* Fold the color cast into Multiply and Screen. Neutral lights have
       * zero tint. Point lights fade the cast along with the direct light. */
      float tint = s->tint[3] * (1 - .45f * darkness);
      float filter_alpha = tint * (1 - alpha);
      float highlight = (direct + bounce) * s->glint[3] + tint * .72f;
      for (int c = 0; c < 3; ++c) {
        if (tint > 0)
          shadow[i + c] = channel(
              (shadow[i + c] / 255.f * alpha + s->tint[c] * filter_alpha) /
              fmaxf(.0001f, alpha + filter_alpha));
        float pigment = flat[i + c] / 255.0f;
        float shine = s->glint[c] * (.68f + .32f * pigment);
        float reflected = ambient[i + c] / 255.0f * (.68f + .32f * s->key[c]);
        float contribution =
            (shine * direct + reflected * bounce) * s->glint[3] +
            s->tint[c] * tint * .72f;
        glint[i + c] = channel(contribution / fmaxf(.0001f, highlight));
        key[i + c] = channel(s->key[c]);
      }
      shadow[i + 3] = channel((alpha + filter_alpha) * energy);
      float lit = (1 - shade) * (s->mode ? 1 : .25f + .75f * diffuse);
      key[i + 3] = channel(lit * (1 - cast) * energy * s->key[3]);
      glint[i + 3] = channel(highlight * energy);
    }
  }
}
