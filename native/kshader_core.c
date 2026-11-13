/*
 * kshader_core.c — Zero-dependency C99 compute kernel for KShader
 * Implements:
 *   1. Stage A: Edge & silhouette boundary extraction (BGRA -> masks)
 *   2. Stage B: Meijster O(W*H) exact Euclidean Distance Transform + Scharr
 * normals
 *   3. Stage C: Red-Black Gauss-Seidel screened Poisson normal diffusion
 *   4. Stage D: Tangent-space normal map encode/decode + Gaussian normal blur
 *   5. Stage E: Smooth / Cel 2-Tone / Cel 3-Tone relighting + fast bilinear
 * resize
 */

#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define KSHADER_API __declspec(dllexport)
#else
#define KSHADER_API __attribute__((visibility("default")))
#endif

static inline float clampf(float v, float lo, float hi) {
  return v < lo ? lo : (v > hi ? hi : v);
}

static inline float smoothstepf(float edge0, float edge1, float x) {
  if (edge1 <= edge0)
    return x < edge0 ? 0.0f : 1.0f;
  float t = clampf((x - edge0) / (edge1 - edge0), 0.0f, 1.0f);
  return t * t * (3.0f - 2.0f * t);
}

static int classify_guide_pixel(uint8_t b, uint8_t g, uint8_t r, uint8_t a,
                                float *out_nx, float *out_ny, float *out_nz,
                                float *out_weight) {
  if (a < 38)
    return 0; /* alpha < 0.15 */

  static const float pal[7][3] = {
      {255.0f, 224.0f, 102.0f}, /* 0: Ridge   #FFE066 */
      {92.0f, 45.0f, 145.0f},   /* 1: Crease  #5C2D91 */
      {77.0f, 208.0f, 225.0f},  /* 2: Flatten #4DD0E1 */
      {255.0f, 107.0f, 107.0f}, /* 3: Tilt Up #FF6B6B */
      {78.0f, 205.0f, 196.0f},  /* 4: Tilt Dn #4ECDC4 */
      {160.0f, 108.0f, 213.0f}, /* 5: Tilt L  #A06CD5 */
      {255.0f, 159.0f, 28.0f}   /* 6: Tilt R  #FF9F1C */
  };

  float best_d2 = 1e18f;
  int best_idx = -1;
  for (int i = 0; i < 7; ++i) {
    float dr = (float)r - pal[i][0];
    float dg = (float)g - pal[i][1];
    float db = (float)b - pal[i][2];
    float d2 = dr * dr + dg * dg + db * db;
    if (d2 < best_d2) {
      best_d2 = d2;
      best_idx = i;
    }
  }

  if (best_d2 > 72.0f * 72.0f)
    return 0;

  const float S = 0.70710678f;
  *out_weight = (float)a / 255.0f;

  switch (best_idx) {
  case 0:
    *out_nx = 0.0f;
    *out_ny = 0.0f;
    *out_nz = 1.0f;
    return 1; /* Ridge */
  case 1:
    *out_nx = 0.0f;
    *out_ny = 0.0f;
    *out_nz = 1.0f;
    return 2; /* Crease */
  case 2:
    *out_nx = 0.0f;
    *out_ny = 0.0f;
    *out_nz = 1.0f;
    return 3; /* Flatten */
  case 3:
    *out_nx = 0.0f;
    *out_ny = S;
    *out_nz = S;
    return 4; /* Up */
  case 4:
    *out_nx = 0.0f;
    *out_ny = -S;
    *out_nz = S;
    return 5; /* Down */
  case 5:
    *out_nx = -S;
    *out_ny = 0.0f;
    *out_nz = S;
    return 6; /* Left */
  case 6:
    *out_nx = S;
    *out_ny = 0.0f;
    *out_nz = S;
    return 7; /* Right */
  default:
    return 0;
  }
}

/*
 * Stage A: Extract silhouette mask (omega_mask: 0/1) and edge seed mask
 * (edge_mask: 0/1). Inputs are Krita BGRA U8 buffers.
 */
KSHADER_API void kshader_extract_edges(const uint8_t *line_bgra,
                                       const uint8_t *flat_bgra,
                                       const uint8_t *guide_bgra, int width,
                                       int height, float line_thresh,
                                       float flat_thresh, int use_guides,
                                       uint8_t *out_omega, uint8_t *out_edges) {
  const int n = width * height;
  const float flat_thresh2 = flat_thresh * flat_thresh;

  for (int i = 0; i < n; ++i) {
    out_omega[i] = (flat_bgra[i * 4 + 3] > 10) ? 1 : 0;
  }

  for (int y = 0; y < height; ++y) {
    for (int x = 0; x < width; ++x) {
      int idx = y * width + x;
      if (!out_omega[idx]) {
        out_edges[idx] = 0;
        continue;
      }

      int is_edge = 0;
      float line_a = (float)line_bgra[idx * 4 + 3] / 255.0f;
      if (line_a > line_thresh) {
        is_edge = 1;
      }

      if (!is_edge) {
        if (x == 0 || x == width - 1 || y == 0 || y == height - 1 ||
            !out_omega[idx - 1] || !out_omega[idx + 1] ||
            !out_omega[idx - width] || !out_omega[idx + width]) {
          is_edge = 1;
        }
      }

      if (!is_edge) {
        int idxR = idx + 1;
        int idxD = idx + width;
        float dbx =
            ((float)flat_bgra[idxR * 4 + 0] - (float)flat_bgra[idx * 4 + 0]) /
            255.0f;
        float dgx =
            ((float)flat_bgra[idxR * 4 + 1] - (float)flat_bgra[idx * 4 + 1]) /
            255.0f;
        float drx =
            ((float)flat_bgra[idxR * 4 + 2] - (float)flat_bgra[idx * 4 + 2]) /
            255.0f;

        float dby =
            ((float)flat_bgra[idxD * 4 + 0] - (float)flat_bgra[idx * 4 + 0]) /
            255.0f;
        float dgy =
            ((float)flat_bgra[idxD * 4 + 1] - (float)flat_bgra[idx * 4 + 1]) /
            255.0f;
        float dry =
            ((float)flat_bgra[idxD * 4 + 2] - (float)flat_bgra[idx * 4 + 2]) /
            255.0f;

        float g2 = dbx * dbx + dgx * dgx + drx * drx + dby * dby + dgy * dgy +
                   dry * dry;
        if (g2 > flat_thresh2) {
          is_edge = 1;
        }
      }

      if (!is_edge && use_guides && guide_bgra != NULL) {
        float nx, ny, nz, w;
        int cls = classify_guide_pixel(
            guide_bgra[idx * 4 + 0], guide_bgra[idx * 4 + 1],
            guide_bgra[idx * 4 + 2], guide_bgra[idx * 4 + 3], &nx, &ny, &nz,
            &w);
        if (cls == 2) { /* Crease stroke added directly to E */
          is_edge = 1;
        }
      }

      out_edges[idx] = (uint8_t)is_edge;
    }
  }
}

/*
 * Stage B1: Meijster linear-time O(W*H) exact Euclidean Distance Transform.
 */
static int meijster_f(int x, int i, int gi) {
  return (x - i) * (x - i) + gi * gi;
}

static int meijster_sep(int i, int u, int gi, int gu) {
  return (u * u - i * i + gu * gu - gi * gi) / (2 * (u - i));
}

KSHADER_API void kshader_edt_meijster(const uint8_t *edge_mask,
                                      const uint8_t *omega_mask, int width,
                                      int height, float *out_dist) {
  const int inf = width + height;
  int *g = (int *)malloc((size_t)width * (size_t)height * sizeof(int));
  int *s = (int *)malloc((size_t)width * sizeof(int));
  int *t = (int *)malloc((size_t)width * sizeof(int));
  if (!g || !s || !t) {
    free(g);
    free(s);
    free(t);
    return;
  }

  /* Phase 1: Vertical pass per column */
  for (int x = 0; x < width; ++x) {
    g[x] = edge_mask[x] ? 0 : inf;
    for (int y = 1; y < height; ++y) {
      int idx = y * width + x;
      g[idx] = edge_mask[idx] ? 0 : (g[idx - width] + 1);
    }
    for (int y = height - 2; y >= 0; --y) {
      int idx = y * width + x;
      int below = g[idx + width] + 1;
      if (below < g[idx]) {
        g[idx] = below;
      }
    }
  }

  /* Phase 2: Horizontal lower envelope pass per row */
  for (int y = 0; y < height; ++y) {
    int q = 0;
    s[0] = 0;
    t[0] = 0;
    const int row = y * width;

    for (int u = 1; u < width; ++u) {
      while (q >= 0 && meijster_f(t[q], s[q], g[row + s[q]]) >
                           meijster_f(t[q], u, g[row + u])) {
        --q;
      }
      if (q < 0) {
        q = 0;
        s[0] = u;
      } else {
        int w_sep = 1 + meijster_sep(s[q], u, g[row + s[q]], g[row + u]);
        if (w_sep < width) {
          ++q;
          s[q] = u;
          t[q] = w_sep;
        }
      }
    }

    for (int u = width - 1; u >= 0; --u) {
      int idx = row + u;
      if (!omega_mask[idx]) {
        out_dist[idx] = 0.0f;
      } else {
        int d2 = meijster_f(u, s[q], g[row + s[q]]);
        out_dist[idx] = sqrtf((float)d2);
      }
      if (u == t[q] && q > 0) {
        --q;
      }
    }
  }

  free(g);
  free(s);
  free(t);
}

/*
 * Stage B2: Distance -> Curvature Elevation -> Separable Gaussian Blur -> 3x3
 * Scharr Normals. out_normals stores 3 floats per pixel (Nx, Ny, Nz).
 */
KSHADER_API void
kshader_height_to_normals(const float *dist_field, const uint8_t *omega_mask,
                          const uint8_t *guide_bgra, int width, int height,
                          float radius, float depth, int profile,
                          float chisel_gamma, float smooth_sigma,
                          int use_guides, float *out_normals) {
  const int n = width * height;
  float *h_buf = (float *)malloc((size_t)n * sizeof(float));
  float *tmp_buf = (float *)malloc((size_t)n * sizeof(float));
  if (!h_buf || !tmp_buf) {
    free(h_buf);
    free(tmp_buf);
    return;
  }

  const float inv_r = 1.0f / (radius > 1.0f ? radius : 1.0f);
  const float gamma = chisel_gamma > 0.2f ? chisel_gamma : 0.2f;

  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i]) {
      h_buf[i] = 0.0f;
      continue;
    }
    float d = dist_field[i] * inv_r;
    float d_clamped = d < 1.0f ? d : 1.0f;
    float h = 0.0f;
    if (profile == 0) {
      /* Spherical Dome: steep slope at edge ensures shadow connects to the edge with ZERO gap.
       * Normal at edge points outward towards line art so unlit side is 100% in shadow. */
      float inv = 1.0f - d_clamped;
      h = sqrtf(fmaxf(0.0f, 1.0f - inv * inv));
      if (d > 1.0f) {
        float over = d - 1.0f;
        h += 0.20f * (over / (over + 1.0f));
      }
    } else if (profile == 1) {
      /* Smooth Organic Bevel: d^0.6 provides a gentle, rounded character bevel
       * whose edge slope firmly locks shadows to line art with zero gap. */
      h = powf(d_clamped, 0.60f);
      if (d > 1.0f) {
        float over = d - 1.0f;
        h += 0.15f * (over / (over + 1.0f));
      }
    } else {
      /* Sharp Chisel: pow(d, gamma) for crisp architectural ridges */
      h = powf(d_clamped, gamma);
      if (d > 1.0f) {
        float over = d - 1.0f;
        h += 0.15f * (over / (over + 1.0f));
      }
    }
    h_buf[i] = h;
  }

  /* Ridge stroke (#FFE066): spread elevation crest along drawn strokes */
  if (use_guides && guide_bgra != NULL) {
    float *ridge = (float *)calloc((size_t)n, sizeof(float));
    if (ridge) {
      int has_ridge = 0;
      for (int i = 0; i < n; ++i) {
        if (!omega_mask[i])
          continue;
        float nx, ny, nz, w;
        int cls = classify_guide_pixel(
            guide_bgra[i * 4 + 0], guide_bgra[i * 4 + 1],
            guide_bgra[i * 4 + 2], guide_bgra[i * 4 + 3], &nx, &ny, &nz, &w);
        if (cls == 1) { /* Ridge */
          ridge[i] = w;
          has_ridge = 1;
        }
      }
      if (has_ridge) {
        /* 2-pass box blur to spread ridge elevation smoothly across ~15-20px */
        int r_rad = 8;
        for (int y = 0; y < height; ++y) {
          int row = y * width;
          for (int x = 0; x < width; ++x) {
            float sum = 0.0f;
            int count = 0;
            for (int k = -r_rad; k <= r_rad; ++k) {
              int sx = x + k;
              if (sx >= 0 && sx < width) {
                sum += ridge[row + sx];
                count++;
              }
            }
            tmp_buf[row + x] = sum / (float)count;
          }
        }
        for (int y = 0; y < height; ++y) {
          for (int x = 0; x < width; ++x) {
            float sum = 0.0f;
            int count = 0;
            for (int k = -r_rad; k <= r_rad; ++k) {
              int sy = y + k;
              if (sy >= 0 && sy < height) {
                sum += tmp_buf[sy * width + x];
                count++;
              }
            }
            if (omega_mask[y * width + x]) {
              h_buf[y * width + x] += (sum / (float)count) * 0.45f;
            }
          }
        }
      }
      free(ridge);
    }
  }

  /* Separable Gaussian smoothing on H (up to rad=24 for smooth character art) */
  if (smooth_sigma > 0.1f) {
    int rad = (int)ceilf(smooth_sigma * 2.0f);
    if (rad < 1)
      rad = 1;
    if (rad > 24)
      rad = 24;
    float kernel[49]; /* 2*24+1 */
    float wsum = 0.0f;
    float two_s2 = 2.0f * smooth_sigma * smooth_sigma;
    for (int k = -rad; k <= rad; ++k) {
      float w = expf(-(float)(k * k) / two_s2);
      kernel[k + rad] = w;
      wsum += w;
    }
    for (int k = 0; k <= 2 * rad; ++k)
      kernel[k] /= wsum;

    /* Horizontal pass */
    for (int y = 0; y < height; ++y) {
      int row = y * width;
      for (int x = 0; x < width; ++x) {
        float acc = 0.0f;
        for (int k = -rad; k <= rad; ++k) {
          int sx = x + k;
          if (sx < 0)
            sx = 0;
          if (sx >= width)
            sx = width - 1;
          acc += h_buf[row + sx] * kernel[k + rad];
        }
        tmp_buf[row + x] = acc;
      }
    }

    /* Vertical pass */
    for (int y = 0; y < height; ++y) {
      for (int x = 0; x < width; ++x) {
        float acc = 0.0f;
        for (int k = -rad; k <= rad; ++k) {
          int sy = y + k;
          if (sy < 0)
            sy = 0;
          if (sy >= height)
            sy = height - 1;
          acc += tmp_buf[sy * width + x] * kernel[k + rad];
        }
        h_buf[y * width + x] = acc;
      }
    }
  }

  /* 3x3 Scharr gradients -> normalized 3D vector with spatial slope scaling.
   * Scharr has optimal rotational symmetry to produce clean, connected contours. */
  const float slope_scale = depth * (radius > 5.0f ? radius : 5.0f) * 0.75f;

  for (int y = 0; y < height; ++y) {
    int ym1 = y > 0 ? y - 1 : 0;
    int yp1 = y < height - 1 ? y + 1 : height - 1;
    for (int x = 0; x < width; ++x) {
      int idx = y * width + x;
      if (!omega_mask[idx]) {
        out_normals[idx * 3 + 0] = 0.0f;
        out_normals[idx * 3 + 1] = 0.0f;
        out_normals[idx * 3 + 2] = 1.0f;
        continue;
      }
      int xm1 = x > 0 ? x - 1 : 0;
      int xp1 = x < width - 1 ? x + 1 : width - 1;

      float hTL = h_buf[ym1 * width + xm1];
      float hTC = h_buf[ym1 * width + x];
      float hTR = h_buf[ym1 * width + xp1];
      float hML = h_buf[y * width + xm1];
      float hMR = h_buf[y * width + xp1];
      float hBL = h_buf[yp1 * width + xm1];
      float hBC = h_buf[yp1 * width + x];
      float hBR = h_buf[yp1 * width + xp1];

      float dx_div = (x > 0 && x < width - 1) ? 32.0f : 16.0f;
      float dy_div = (y > 0 && y < height - 1) ? 32.0f : 16.0f;

      float dHdx = (3.0f * hTR + 10.0f * hMR + 3.0f * hBR -
                    3.0f * hTL - 10.0f * hML - 3.0f * hBL) /
                   dx_div;
      float dHdy = (3.0f * hBL + 10.0f * hBC + 3.0f * hBR -
                    3.0f * hTL - 10.0f * hTC - 3.0f * hTR) /
                   dy_div;

      float nx = -slope_scale * dHdx;
      float ny = slope_scale * dHdy;
      float nz = 1.0f;
      float inv_len = 1.0f / sqrtf(nx * nx + ny * ny + nz * nz);

      out_normals[idx * 3 + 0] = nx * inv_len;
      out_normals[idx * 3 + 1] = ny * inv_len;
      out_normals[idx * 3 + 2] = nz * inv_len;
    }
  }

  free(h_buf);
  free(tmp_buf);
}

/*
 * Stage C: Guide-Constrained Normal Diffusion with Multi-Scale Propagation.
 */
KSHADER_API void kshader_poisson_diffuse(const float *auto_normals,
                                         const uint8_t *omega_mask,
                                         const uint8_t *guide_bgra, int width,
                                         int height, float lambda,
                                         int iterations, float *out_normals) {
  const int n = width * height;
  memcpy(out_normals, auto_normals, (size_t)n * 3 * sizeof(float));

  if (guide_bgra == NULL || iterations <= 0) {
    return;
  }

  uint8_t *g_type = (uint8_t *)calloc((size_t)n, sizeof(uint8_t));
  float *g_vec = (float *)calloc((size_t)n * 4, sizeof(float));
  if (!g_type || !g_vec) {
    free(g_type);
    free(g_vec);
    return;
  }

  int has_directional_guide = 0;
  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i])
      continue;
    float nx, ny, nz, w;
    int cls = classify_guide_pixel(guide_bgra[i * 4 + 0], guide_bgra[i * 4 + 1],
                                   guide_bgra[i * 4 + 2], guide_bgra[i * 4 + 3],
                                   &nx, &ny, &nz, &w);
    if (cls > 0) {
      g_type[i] = (uint8_t)cls;
      if (cls != 1 && cls != 2) { /* 3=Flatten, 4=Up, 5=Down, 6=Left, 7=Right */
        has_directional_guide = 1;
        g_vec[i * 4 + 0] = nx;
        g_vec[i * 4 + 1] = ny;
        g_vec[i * 4 + 2] = nz;
        g_vec[i * 4 + 3] = w;
      }
    }
  }

  /* Multi-scale step-doubled propagation of directional guide influences */
  if (has_directional_guide) {
    float *g_vec_next = (float *)malloc((size_t)n * 4 * sizeof(float));
    if (g_vec_next) {
      memcpy(g_vec_next, g_vec, (size_t)n * 4 * sizeof(float));
      static const int step_sizes[] = {32, 16, 8, 4, 2, 1};
      for (int s_idx = 0; s_idx < 6; ++s_idx) {
        int step = step_sizes[s_idx];
        float decay = expf(-0.035f * (float)step);

        for (int y = 0; y < height; ++y) {
          int row = y * width;
          for (int x = 0; x < width; ++x) {
            int idx = row + x;
            if (!omega_mask[idx] || g_type[idx] == 2) /* Crease is barrier */
              continue;

            float best_w = g_vec[idx * 4 + 3];
            float best_nx = g_vec[idx * 4 + 0];
            float best_ny = g_vec[idx * 4 + 1];
            float best_nz = g_vec[idx * 4 + 2];

            static const int off[4][2] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
            for (int k = 0; k < 4; ++k) {
              int sx = x + off[k][0] * step;
              int sy = y + off[k][1] * step;
              if (sx < 0 || sx >= width || sy < 0 || sy >= height)
                continue;
              int sidx = sy * width + sx;
              if (!omega_mask[sidx] || g_type[sidx] == 2)
                continue;

              float cand_w = g_vec[sidx * 4 + 3] * decay;
              if (cand_w > best_w) {
                best_w = cand_w;
                best_nx = g_vec[sidx * 4 + 0];
                best_ny = g_vec[sidx * 4 + 1];
                best_nz = g_vec[sidx * 4 + 2];
              }
            }

            g_vec_next[idx * 4 + 0] = best_nx;
            g_vec_next[idx * 4 + 1] = best_ny;
            g_vec_next[idx * 4 + 2] = best_nz;
            g_vec_next[idx * 4 + 3] = best_w;
          }
        }
        memcpy(g_vec, g_vec_next, (size_t)n * 4 * sizeof(float));
      }
      free(g_vec_next);
    }

    /* Blend auto-normals with propagated guide normal target */
    for (int i = 0; i < n; ++i) {
      if (!omega_mask[i])
        continue;
      float w = g_vec[i * 4 + 3];
      if (w > 0.001f) {
        float ax = auto_normals[i * 3 + 0];
        float ay = auto_normals[i * 3 + 1];
        float az = auto_normals[i * 3 + 2];
        float gx = g_vec[i * 4 + 0];
        float gy = g_vec[i * 4 + 1];
        float gz = g_vec[i * 4 + 2];

        float bx = ax * (1.0f - w) + gx * w;
        float by = ay * (1.0f - w) + gy * w;
        float bz = az * (1.0f - w) + gz * w;
        float len = sqrtf(bx * bx + by * by + bz * bz);
        if (len > 1e-6f) {
          out_normals[i * 3 + 0] = bx / len;
          out_normals[i * 3 + 1] = by / len;
          out_normals[i * 3 + 2] = bz / len;
        }
      }
    }
  }

  /* Red-Black Gauss-Seidel solver for boundary relaxation — cap raised to 128 for large regions */
  int solve_iters = iterations > 128 ? 128 : iterations;
  for (int it = 0; it < solve_iters; ++it) {
    for (int parity = 0; parity < 2; ++parity) {
      for (int y = 0; y < height; ++y) {
        int x_start = (y + parity) & 1;
        for (int x = x_start; x < width; x += 2) {
          int idx = y * width + x;
          if (!omega_mask[idx])
            continue;

          float sx = 0.0f, sy = 0.0f, sz = 0.0f;
          float cnt = 0.0f;

          if (x > 0 && omega_mask[idx - 1] && g_type[idx - 1] != 2) {
            sx += out_normals[(idx - 1) * 3 + 0];
            sy += out_normals[(idx - 1) * 3 + 1];
            sz += out_normals[(idx - 1) * 3 + 2];
            cnt += 1.0f;
          }
          if (x < width - 1 && omega_mask[idx + 1] && g_type[idx + 1] != 2) {
            sx += out_normals[(idx + 1) * 3 + 0];
            sy += out_normals[(idx + 1) * 3 + 1];
            sz += out_normals[(idx + 1) * 3 + 2];
            cnt += 1.0f;
          }
          if (y > 0 && omega_mask[idx - width] && g_type[idx - width] != 2) {
            sx += out_normals[(idx - width) * 3 + 0];
            sy += out_normals[(idx - width) * 3 + 1];
            sz += out_normals[(idx - width) * 3 + 2];
            cnt += 1.0f;
          }
          if (y < height - 1 && omega_mask[idx + width] &&
              g_type[idx + width] != 2) {
            sx += out_normals[(idx + width) * 3 + 0];
            sy += out_normals[(idx + width) * 3 + 1];
            sz += out_normals[(idx + width) * 3 + 2];
            cnt += 1.0f;
          }

          float denom = cnt + lambda;
          float vx = (sx + lambda * out_normals[idx * 3 + 0]) / denom;
          float vy = (sy + lambda * out_normals[idx * 3 + 1]) / denom;
          float vz = (sz + lambda * out_normals[idx * 3 + 2]) / denom;

          out_normals[idx * 3 + 0] = vx;
          out_normals[idx * 3 + 1] = vy;
          out_normals[idx * 3 + 2] = vz;
        }
      }
    }
  }

  /* Final unit-length normalization */
  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i])
      continue;
    float vx = out_normals[i * 3 + 0];
    float vy = out_normals[i * 3 + 1];
    float vz = out_normals[i * 3 + 2];
    float len = sqrtf(vx * vx + vy * vy + vz * vz);
    if (len > 1e-6f) {
      out_normals[i * 3 + 0] = vx / len;
      out_normals[i * 3 + 1] = vy / len;
      out_normals[i * 3 + 2] = vz / len;
    }
  }

  free(g_type);
  free(g_vec);
}

/*
 * Stage D1: Pack float normals -> Krita BGRA U8 normal map layer.
 */
KSHADER_API void kshader_encode_normal_bgra(const float *normals,
                                            const uint8_t *omega_mask,
                                            int width, int height, int flip_y,
                                            uint8_t *out_bgra) {
  const int n = width * height;
  const float y_sign = flip_y ? -1.0f : 1.0f;
  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i]) {
      out_bgra[i * 4 + 0] = 255;
      out_bgra[i * 4 + 1] = 128;
      out_bgra[i * 4 + 2] = 128;
      out_bgra[i * 4 + 3] = 0;
      continue;
    }
    float nx = clampf(normals[i * 3 + 0], -1.0f, 1.0f);
    float ny = clampf(normals[i * 3 + 1] * y_sign, -1.0f, 1.0f);
    float nz = clampf(normals[i * 3 + 2], -1.0f, 1.0f);

    out_bgra[i * 4 + 0] =
        (uint8_t)(clampf((0.5f * nz + 0.5f) * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_bgra[i * 4 + 1] =
        (uint8_t)(clampf((0.5f * ny + 0.5f) * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_bgra[i * 4 + 2] =
        (uint8_t)(clampf((0.5f * nx + 0.5f) * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_bgra[i * 4 + 3] = 255;
  }
}

/*
 * Stage D2: Decode artist-edited Krita BGRA U8 normal map -> unit float
 * normals.
 */
KSHADER_API void kshader_decode_normal_bgra(const uint8_t *normal_bgra,
                                            const uint8_t *omega_mask,
                                            int width, int height, int flip_y,
                                            float *out_normals) {
  const int n = width * height;
  const float y_sign = flip_y ? -1.0f : 1.0f;
  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i] || normal_bgra[i * 4 + 3] < 10) {
      out_normals[i * 3 + 0] = 0.0f;
      out_normals[i * 3 + 1] = 0.0f;
      out_normals[i * 3 + 2] = 1.0f;
      continue;
    }
    float nz = (2.0f * (float)normal_bgra[i * 4 + 0] / 255.0f) - 1.0f;
    float ny =
        ((2.0f * (float)normal_bgra[i * 4 + 1] / 255.0f) - 1.0f) * y_sign;
    float nx = (2.0f * (float)normal_bgra[i * 4 + 2] / 255.0f) - 1.0f;
    if (nz < 0.05f)
      nz = 0.05f;
    float inv_len = 1.0f / sqrtf(nx * nx + ny * ny + nz * nz);
    out_normals[i * 3 + 0] = nx * inv_len;
    out_normals[i * 3 + 1] = ny * inv_len;
    out_normals[i * 3 + 2] = nz * inv_len;
  }
}

/*
 * Stage D3: Adjust global normal strength and Gaussian blur on normal field.
 */
KSHADER_API void kshader_adjust_normals(const float *in_normals,
                                        const uint8_t *omega_mask, int width,
                                        int height, float strength,
                                        float blur_sigma, float *out_normals) {
  const int n = width * height;
  memcpy(out_normals, in_normals, (size_t)n * 3 * sizeof(float));

  if (blur_sigma > 0.1f) {
    float *tmp = (float *)malloc((size_t)n * 3 * sizeof(float));
    if (tmp) {
      int rad = (int)ceilf(blur_sigma * 2.0f);
      if (rad < 1)
        rad = 1;
      if (rad > 10)
        rad = 10;
      float kernel[21];
      float wsum = 0.0f;
      float two_s2 = 2.0f * blur_sigma * blur_sigma;
      for (int k = -rad; k <= rad; ++k) {
        float w = expf(-(float)(k * k) / two_s2);
        kernel[k + rad] = w;
        wsum += w;
      }
      for (int k = 0; k <= 2 * rad; ++k)
        kernel[k] /= wsum;

      for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
          int idx = y * width + x;
          if (!omega_mask[idx]) {
            tmp[idx * 3 + 0] = 0.0f;
            tmp[idx * 3 + 1] = 0.0f;
            tmp[idx * 3 + 2] = 1.0f;
            continue;
          }
          float ax = 0.0f, ay = 0.0f, az = 0.0f, sw = 0.0f;
          for (int k = -rad; k <= rad; ++k) {
            int sx = x + k;
            if (sx < 0 || sx >= width)
              continue;
            int sidx = y * width + sx;
            if (!omega_mask[sidx])
              continue;
            float w = kernel[k + rad];
            ax += out_normals[sidx * 3 + 0] * w;
            ay += out_normals[sidx * 3 + 1] * w;
            az += out_normals[sidx * 3 + 2] * w;
            sw += w;
          }
          if (sw > 1e-6f) {
            tmp[idx * 3 + 0] = ax / sw;
            tmp[idx * 3 + 1] = ay / sw;
            tmp[idx * 3 + 2] = az / sw;
          }
        }
      }

      for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
          int idx = y * width + x;
          if (!omega_mask[idx])
            continue;
          float ax = 0.0f, ay = 0.0f, az = 0.0f, sw = 0.0f;
          for (int k = -rad; k <= rad; ++k) {
            int sy = y + k;
            if (sy < 0 || sy >= height)
              continue;
            int sidx = sy * width + x;
            if (!omega_mask[sidx])
              continue;
            float w = kernel[k + rad];
            ax += tmp[sidx * 3 + 0] * w;
            ay += tmp[sidx * 3 + 1] * w;
            az += tmp[sidx * 3 + 2] * w;
            sw += w;
          }
          if (sw > 1e-6f) {
            out_normals[idx * 3 + 0] = ax / sw;
            out_normals[idx * 3 + 1] = ay / sw;
            out_normals[idx * 3 + 2] = az / sw;
          }
        }
      }
      free(tmp);
    }
  }

  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i]) {
      out_normals[i * 3 + 0] = 0.0f;
      out_normals[i * 3 + 1] = 0.0f;
      out_normals[i * 3 + 2] = 1.0f;
      continue;
    }
    float nx = out_normals[i * 3 + 0] * strength;
    float ny = out_normals[i * 3 + 1] * strength;
    float nz = out_normals[i * 3 + 2];
    if (nz < 0.05f)
      nz = 0.05f;
    float inv_len = 1.0f / sqrtf(nx * nx + ny * ny + nz * nz);
    out_normals[i * 3 + 0] = nx * inv_len;
    out_normals[i * 3 + 1] = ny * inv_len;
    out_normals[i * 3 + 2] = nz * inv_len;
  }
}

/*
 * Stage E: Relighting -> Krita BGRA U8 buffers for Shadow (multiply),
 * Main Light (soft_light), & Highlight (screen).
 */
KSHADER_API void
kshader_relight(const float *normals, const uint8_t *omega_mask, int width,
                int height, float lx, float ly, float lz,
                float ml_r, float ml_g, float ml_b, float ml_intensity,
                float hl_r, float hl_g, float hl_b, float hl_intensity,
                float sr, float sg, float sb, float shadow_opacity,
                int shading_mode, float shadow_thresh, float softness,
                float high_thresh, float wrap,
                uint8_t *out_shadow_bgra,
                uint8_t *out_main_light_bgra,
                uint8_t *out_high_bgra) {
  const int n = width * height;
  const float inv_wrap = 1.0f / (1.0f + wrap);

  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i]) {
      out_shadow_bgra[i * 4 + 0] = 255;
      out_shadow_bgra[i * 4 + 1] = 255;
      out_shadow_bgra[i * 4 + 2] = 255;
      out_shadow_bgra[i * 4 + 3] = 0;

      out_main_light_bgra[i * 4 + 0] = 0;
      out_main_light_bgra[i * 4 + 1] = 0;
      out_main_light_bgra[i * 4 + 2] = 0;
      out_main_light_bgra[i * 4 + 3] = 0;

      out_high_bgra[i * 4 + 0] = 0;
      out_high_bgra[i * 4 + 1] = 0;
      out_high_bgra[i * 4 + 2] = 0;
      out_high_bgra[i * 4 + 3] = 0;
      continue;
    }

    float nx = normals[i * 3 + 0];
    float ny = normals[i * 3 + 1];
    float nz = normals[i * 3 + 2];

    float d = nx * lx + ny * ly + nz * lz;
    float diff = clampf((d + wrap) * inv_wrap, 0.0f, 1.0f);

    float m_shadow = 0.0f;
    float m_high = 0.0f;

    if (shading_mode == 0) {
      float fs = softness > 0.005f ? softness : 0.005f;
      float fh = softness * 0.85f > 0.005f ? softness * 0.85f : 0.005f;
      m_shadow =
          1.0f - smoothstepf(shadow_thresh - fs, shadow_thresh + fs, diff);
      m_high = smoothstepf(high_thresh - fh, high_thresh + fh, diff);
    } else if (shading_mode == 1) {
      float eps = clampf(softness * 0.12f, 0.002f, 0.03f);
      m_shadow =
          1.0f - smoothstepf(shadow_thresh - eps, shadow_thresh + eps, diff);
      m_high = smoothstepf(high_thresh - eps, high_thresh + eps, diff);
    } else {
      float eps = clampf(softness * 0.12f, 0.002f, 0.03f);
      float m_mid =
          1.0f - smoothstepf(shadow_thresh - eps, shadow_thresh + eps, diff);
      float deep_t = shadow_thresh * 0.55f;
      float m_deep = 1.0f - smoothstepf(deep_t - eps, deep_t + eps, diff);
      m_shadow = 0.55f * m_mid + 0.45f * m_deep;
      m_high = smoothstepf(high_thresh - eps, high_thresh + eps, diff);
    }

    float s_alpha = clampf(m_shadow * shadow_opacity, 0.0f, 1.0f);
    float out_sr = sr;
    float out_sg = sg;
    float out_sb = sb;

    // Rich terminator hue shift: in mid-shadow, slightly warm/soften the transition
    if (m_shadow > 0.001f && m_shadow < 0.65f) {
      float t = m_shadow / 0.65f;
      // Slight painterly warmth boost at the light-shadow boundary
      out_sr = sr + (1.0f - sr) * 0.22f * (1.0f - t);
      out_sg = sg + (1.0f - sg) * 0.16f * (1.0f - t);
      out_sb = sb + (1.0f - sb) * 0.10f * (1.0f - t);
    }

    out_shadow_bgra[i * 4 + 0] =
        (uint8_t)(clampf(out_sb * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_shadow_bgra[i * 4 + 1] =
        (uint8_t)(clampf(out_sg * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_shadow_bgra[i * 4 + 2] =
        (uint8_t)(clampf(out_sr * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_shadow_bgra[i * 4 + 3] = (uint8_t)(s_alpha * 255.0f + 0.5f);

    float m_light = clampf(1.0f - m_shadow, 0.0f, 1.0f);
    float ml_alpha = clampf(m_light * ml_intensity, 0.0f, 1.0f);
    out_main_light_bgra[i * 4 + 0] =
        (uint8_t)(clampf(ml_b * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_main_light_bgra[i * 4 + 1] =
        (uint8_t)(clampf(ml_g * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_main_light_bgra[i * 4 + 2] =
        (uint8_t)(clampf(ml_r * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_main_light_bgra[i * 4 + 3] = (uint8_t)(ml_alpha * 255.0f + 0.5f);

    float h_alpha = clampf(m_high * hl_intensity, 0.0f, 1.0f);
    out_high_bgra[i * 4 + 0] = (uint8_t)(clampf(hl_b * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_high_bgra[i * 4 + 1] = (uint8_t)(clampf(hl_g * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_high_bgra[i * 4 + 2] = (uint8_t)(clampf(hl_r * 255.0f, 0.0f, 255.0f) + 0.5f);
    out_high_bgra[i * 4 + 3] = (uint8_t)(h_alpha * 255.0f + 0.5f);
  }
}

/*
 * Fast bilinear BGRA U8 resize for proxy <-> full-resolution interactive
 * dragging.
 */
KSHADER_API void kshader_resize_bgra(const uint8_t *src, int src_w, int src_h,
                                     uint8_t *dst, int dst_w, int dst_h) {
  if (src_w == dst_w && src_h == dst_h) {
    memcpy(dst, src, (size_t)dst_w * (size_t)dst_h * 4);
    return;
  }
  const float scale_x = (float)(src_w - 1) / (float)(dst_w > 1 ? dst_w - 1 : 1);
  const float scale_y = (float)(src_h - 1) / (float)(dst_h > 1 ? dst_h - 1 : 1);

  for (int y = 0; y < dst_h; ++y) {
    float sy = y * scale_y;
    int y0 = (int)sy;
    int y1 = y0 + 1 < src_h ? y0 + 1 : src_h - 1;
    float fy = sy - (float)y0;
    float ify = 1.0f - fy;

    for (int x = 0; x < dst_w; ++x) {
      float sx = x * scale_x;
      int x0 = (int)sx;
      int x1 = x0 + 1 < src_w ? x0 + 1 : src_w - 1;
      float fx = sx - (float)x0;
      float ifx = 1.0f - fx;

      float w00 = ifx * ify;
      float w10 = fx * ify;
      float w01 = ifx * fy;
      float w11 = fx * fy;

      const uint8_t *p00 = src + (y0 * src_w + x0) * 4;
      const uint8_t *p10 = src + (y0 * src_w + x1) * 4;
      const uint8_t *p01 = src + (y1 * src_w + x0) * 4;
      const uint8_t *p11 = src + (y1 * src_w + x1) * 4;
      uint8_t *out = dst + (y * dst_w + x) * 4;

      for (int c = 0; c < 4; ++c) {
        float v = p00[c] * w00 + p10[c] * w10 + p01[c] * w01 + p11[c] * w11;
        out[c] = (uint8_t)(v + 0.5f);
      }
    }
  }
}
