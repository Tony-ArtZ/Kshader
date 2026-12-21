/* Connected flat regions and the lighting fields derived from them.
 * Included by kshader_core.c so the single-source build still works.
 * Four bytes per pixel allow the same resize path as the normal preview. */
enum { LIFT = 0, CONTACT = 1, THICKNESS = 2, COVERAGE = 3 };

static int neighbors(int i, int w, int n, int *out) {
  int count = 0;
  if (i % w)
    out[count++] = i - 1;
  if (i % w != w - 1)
    out[count++] = i + 1;
  if (i >= w)
    out[count++] = i - w;
  if (i + w < n)
    out[count++] = i + w;
  return count;
}

static int color_distance(const uint8_t *a, const uint8_t *b) {
  int db = a[0] - b[0], dg = a[1] - b[1], dr = a[2] - b[2];
  return db * db + dg * dg + dr * dr;
}

/* Flood locally similar colors. Gradual ramps stay connected. Ink blocks
 * traversal, but only strokes separating two shapes become relief seams. */
KSHADER_API int kshader_depth_regions(const uint8_t *flat, const uint8_t *ink,
                                      int w, int h, float span, float threshold,
                                      int flats, const uint8_t *control,
                                      uint8_t *edges, uint8_t *field) {
  int n = w * h, count = 0;
  int *labels = calloc((size_t)n, sizeof(int));
  int *queue = malloc((size_t)n * sizeof(int));
  if (!labels || !queue) {
    free(labels);
    free(queue);
    return -1;
  }
  const float limit = threshold * threshold * 255 * 255;
  const float min_area = fmaxf(6, span * span * 0.005f);
  int adj[4], top = h, bottom = 0;
  for (int i = 0; i < n; ++i) {
    int a = flat[4 * i + 3];
    field[4 * i + COVERAGE] = a > 10 ? a : 0;
    if (a > 10) {
      if (top > i / w)
        top = i / w;
      bottom = i / w;
    }
    if (a <= 10 || ink[4 * i + 3] > 43)
      labels[i] = -1;
  }
  /* In flats, start from stable colors before antialiased border pixels.
   * Bound total color drift so a ramp along a seam cannot link distant hues. */
  for (int pass = flats ? 0 : 1; pass <= 1; ++pass) {
    for (int seed = 0; seed < n; ++seed) {
      if (labels[seed])
        continue;
      if (pass == 0) {
        int degree = neighbors(seed, w, n, adj), stable = 0;
        for (int k = 0; k < degree; ++k)
          stable += color_distance(flat + 4 * seed, flat + 4 * adj[k]) < 9;
        if (stable < 3)
          continue;
      }
      int area = 1, perimeter = 0, exterior = 0, inked = 0;
      double rows = 0, stroke = 0;
      int rank = control ? control[4 * seed] : 0;
      queue[0] = seed;
      labels[seed] = seed + 1;
      for (int p = 0; p < area; ++p) {
        int i = queue[p];
        rows += i / w;
        if (control)
          stroke += control[4 * i + 1] - control[4 * i + 2];
        int degree = neighbors(i, w, n, adj);
        perimeter += 4 - degree;
        exterior += 4 - degree;
        for (int k = 0; k < degree; ++k) {
          int j = adj[k];
          if (labels[j] == seed + 1)
            continue;
          if (!field[4 * j + COVERAGE]) {
            ++exterior;
          } else if (ink[4 * j + 3] > 43) {
            ++inked;
          } else if (!labels[j] && (!control || control[4 * j] == rank) &&
                     color_distance(flat + 4 * i, flat + 4 * j) <= limit &&
                     (!flats || color_distance(flat + 4 * seed, flat + 4 * j) <=
                                    2.25f * limit)) {
            labels[j] = seed + 1;
            queue[area++] = j;
            continue;
          }
          ++perimeter;
        }
      }
      /* Area/perimeter estimates local width, unlike a bounding box for a
       * curled strand. Specks and one-pixel trim borrow their surrounding form.
       */
      float width = 2.0f * area / perimeter;
      if (!stroke && ((area < min_area && !rank) || area < 3 || width < 1.1f)) {
        for (int p = 0; p < area; ++p)
          labels[queue[p]] = -1;
        continue;
      }
      ++count;
      float size = sqrtf((float)area) / span;
      float enclosed = 1 - (float)exterior / perimeter;
      float outline = (float)inked / perimeter;
      float narrow = 1 - clampf(width / (0.13f * span), 0, 1);
      float lift =
          (1 - clampf(size, 0, 1)) *
          (0.45f + 0.35f * enclosed + 0.12f * outline + 0.08f * narrow);
      /* Where two large shapes compete, bias the upper one forward
       * (overhangs such as a fringe, sleeve or collar). Small accents
       * progressively inherit the surrounding surface instead. */
      float upper = (0.5f * (top + bottom) - (float)(rows / area)) / span;
      float broad = smoothstepf(0.22f, 0.50f, size);
      lift += broad * clampf(upper * 1.25f, -0.10f, 0.34f);
      float accent = smoothstepf(0.07f, 0.19f, size);
      lift = clampf(0.50f + accent * (lift - 0.50f), 0, 1);
      /* Explicit stacking dominates silhouette guesses. Stroke alpha votes
       * over the connected region, independent of the active brush color. */
      if (rank)
        lift = 0.18f * lift + 0.82f * rank / 255.0f;
      if (stroke) {
        float strength = fminf(1, fabsf((float)stroke) / 255.0f);
        lift += strength * ((stroke > 0 ? 0.99f : 0.01f) - lift);
      }
      for (int p = 0; p < area; ++p) {
        uint8_t *pixel = field + 4 * queue[p];
        pixel[CONTACT] = rank || stroke != 0; /* temporary depth lock */
        pixel[LIFT] = (uint8_t)(255 * lift + 0.5f);
        pixel[THICKNESS] = (uint8_t)(255 * clampf(width / (0.1f * span), 0, 1));
      }
    }
  }
  /* Multi-source breadth-first assignment through thin ink and trim. */
  int tail = 0;
  for (int i = 0; i < n; ++i) {
    if (labels[i] <= 0)
      continue;
    int degree = neighbors(i, w, n, adj);
    for (int k = 0; k < degree; ++k) {
      if (labels[adj[k]] < 0 && field[4 * adj[k] + COVERAGE]) {
        queue[tail++] = i;
        break;
      }
    }
  }
  for (int p = 0; p < tail; ++p) {
    int i = queue[p], degree = neighbors(i, w, n, adj);
    for (int k = 0; k < degree; ++k) {
      int j = adj[k];
      if (labels[j] < 0 && field[4 * j + COVERAGE]) {
        labels[j] = labels[i];
        field[4 * j + LIFT] = field[4 * i + LIFT];
        field[4 * j + CONTACT] = field[4 * i + CONTACT];
        field[4 * j + THICKNESS] = field[4 * i + THICKNESS];
        queue[tail++] = j;
      }
    }
  }
  /* A T junction has a continuing contour on one side and two different
   * regions on the other. Accumulate signed evidence at two scales and
   * propagate it through each component. Reuse the flood queue for votes. */
  memset(queue, 0, (size_t)n * sizeof(int));
  for (int step = 1; step <= 2; ++step) {
    int r = step == 1 ? 1 : (int)fmaxf(2, span * 0.012f);
    for (int y = 0; y < h - r; y += r) {
      for (int x = 0; x < w - r; x += r) {
        int i = y * w + x;
        int q[] = {labels[i], labels[i + r], labels[i + r * w + r],
                   labels[i + r * w]};
        if (q[0] <= 0 || q[1] <= 0 || q[2] <= 0 || q[3] <= 0)
          continue;
        for (int k = 0; k < 4; ++k) {
          int a = q[k], b = q[(k + 2) % 4], c = q[(k + 3) % 4];
          if (a == q[(k + 1) % 4] && a != b && a != c && b != c) {
            queue[a - 1] += 2;
            queue[b - 1]--;
            queue[c - 1]--;
          }
        }
      }
    }
  }
  for (int i = 0; i < n; ++i) {
    if (labels[i] <= 0)
      continue;
    uint8_t *p = field + 4 * i;
    if (!p[CONTACT]) {
      float votes = (float)queue[labels[i] - 1];
      p[LIFT] = (uint8_t)clampf(
          p[LIFT] + 50 * votes / (3 + fabsf(votes)) + 0.5f, 0, 255);
    }
    p[CONTACT] = 0;
  }
  /* Preserve existing silhouette edges. */
  for (int i = 0; i < n; ++i) {
    if (labels[i] <= 0)
      continue;
    if ((i % w && labels[i - 1] > 0 && labels[i - 1] != labels[i]) ||
        (i >= w && labels[i - w] > 0 && labels[i - w] != labels[i]))
      edges[i] = 1;
  }
  free(labels);
  free(queue);
  return count;
}

/* March towards the light in image space. Heights are relative to the
 * painted span, so preview and full resolution have the same shadow reach. */
typedef struct {
  int dx, dy;
  float rise, penumbra;
} RayStep;

static int light_ray(RayStep *steps, float lx, float ly, float lz, float span,
                     float volume, int smooth) {
  float lateral = sqrtf(lx * lx + ly * ly);
  if (lateral < 0.001f || volume <= 0)
    return 0;
  float scale = fmaxf(2, 0.065f * span) * volume;
  float slope = fmaxf(0.38f, lz / lateral);
  float reach = fminf(scale / slope, fmaxf(4, 0.12f * span));
  int count = 0;
  for (float d = 1; d <= reach && count < 64; d += fmaxf(1, d * 0.09f)) {
    RayStep *s = steps + count++;
    s->dx = (int)roundf(d * lx / lateral);
    s->dy = (int)roundf(-d * ly / lateral);
    s->rise = d * slope / scale;
    s->penumbra = smooth ? 0.05f + 0.32f * d / reach : 0.018f;
  }
  return count;
}

static float cast_shadow(const uint8_t *field, int w, int h, int x, int y,
                         const RayStep *steps, int count) {
  float base = field[4 * (y * w + x) + LIFT] / 255.0f;
  float blocked = 0;
  for (int k = 0; k < count; ++k) {
    int sx = x + steps[k].dx, sy = y + steps[k].dy;
    if (sx < 0 || sy < 0 || sx >= w || sy >= h)
      break;
    const uint8_t *q = field + 4 * (sy * w + sx);
    if (!q[COVERAGE])
      break;
    float delta = q[LIFT] / 255.0f - base;
    if (delta <= 0.025f)
      continue;
    float radius = steps[k].penumbra;
    float cover = smoothstepf(-radius, radius, delta - steps[k].rise);
    blocked = fmaxf(blocked, cover * (q[COVERAGE] / 255.0f));
    if (blocked >= 1)
      break;
  }
  return blocked;
}

/* The shadow pass is Multiply. Keep more of the dominant local channels
 * while steering neutrals toward the chosen ambient color. This operates on
 * pigment, never on a skin/material classifier. */
static float tint_shadow(const uint8_t *base, uint8_t *shade) {
  float value = (19 * base[0] + 183 * base[1] + 54 * base[2]) / 256.0f;
  float chroma = fmaxf(base[0], fmaxf(base[1], base[2])) -
                 fminf(base[0], fminf(base[1], base[2]));
  float mix = 0.24f + 0.35f * chroma / 255.0f;
  for (int c = 0; c < 3; ++c) {
    float pigment = 83 + 0.74f * (base[c] - value);
    shade[c] =
        (uint8_t)(clampf(shade[c] + mix * (pigment - shade[c]), 0, 255) + 0.5f);
  }
  /* Reserve some contrast in dark flats and keep the original tonal range. */
  return 0.70f + 0.30f * smoothstepf(10, 125, value);
}

KSHADER_API void kshader_layer_rank(uint8_t *rank, const uint8_t *alpha,
                                    int count, int level, int opacity) {
  for (int i = 0; i < count; ++i)
    if ((int)alpha[i] * opacity >= 64 * 255)
      rank[i] = (uint8_t)level;
}
