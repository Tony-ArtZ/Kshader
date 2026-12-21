/* KShader surface analysis and adaptive relighting. */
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

/*
 * Stage A: Extract silhouette mask (omega_mask: 0/1) and edge seed mask
 * (edge_mask: 0/1). Inputs are Krita BGRA U8 buffers.
 */
KSHADER_API void kshader_contour_edges(const uint8_t *line_bgra,
                                       const uint8_t *flat_bgra,
                                       int width,
                                       int height, float line_thresh,
                                       float flat_thresh,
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
kshader_form_normals(const float *dist_field, const uint8_t *omega_mask,
                          int width, int height,
                          float radius, float depth, int profile,
                          float chisel_gamma, float smooth_sigma,
                          float *out_normals) {
  const int n = width * height;
  float *h_buf = (float *)malloc((size_t)n * sizeof(float));
  float *tmp_buf = (float *)malloc((size_t)n * sizeof(float));
  if (!h_buf || !tmp_buf) {
    free(h_buf);
    free(tmp_buf);
    return;
  }

  (void)chisel_gamma;
  /* Follow medial ridges of the distance field. Each run borrows its
   * peak from the narrower axis, so long fingers and strands round across
   * their width instead of inflating to the size of the entire subject. */
  for (int axis = 0; axis < 2; ++axis) {
    int stride = axis ? width : 1, length = axis ? height : width;
    for (int row = 0; row < (axis ? width : height); ++row) {
      int start = axis ? row : row * width;
      for (int x = 0; x < length;) {
        int first = x;
        float peak = 0;
        while (x < length && dist_field[start + x*stride] > 0) {
          peak = fmaxf(peak, dist_field[start + x*stride]);
          ++x;
        }
        for (int k = first; k < x; ++k) {
          int i = start + k*stride;
          tmp_buf[i] = axis ? fminf(tmp_buf[i],peak) : peak;
        }
        ++x;
      }
    }
  }
  radius = fmaxf(1, radius);
  for (int i = 0; i < n; ++i) {
    if (!omega_mask[i] || dist_field[i] <= 0) {
      h_buf[i] = 0;
      continue;
    }
    float local = fminf(radius, fmaxf(2, tmp_buf[i]));
    float t = fminf(1, dist_field[i]/local);
    float round = sqrtf(t*(2-t));
    float shape = profile ? .65f*round + .35f*t*(2-t) : round;
    /* A small global term prevents steps where two medial branches meet. */
    float u = fminf(1, dist_field[i]/radius);
    h_buf[i] = .65f*shape*local/radius + .35f*sqrtf(u*(2-u));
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
 * Stage D1: Pack float normals -> BGRA preview buffer.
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
 * Stage D2: Decode resized BGRA preview -> unit float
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
 * Fast bilinear BGRA U8 resize for proxy <-> full-resolution interactive
 * dragging.
 */
KSHADER_API void kshader_resize_rows(const uint8_t *src, int src_w, int src_h,
                                     uint8_t *dst, int dst_w, int dst_h,
                                     int first, int last) {
  const float scale_x = (float)(src_w - 1) / (float)(dst_w > 1 ? dst_w - 1 : 1);
  const float scale_y = (float)(src_h - 1) / (float)(dst_h > 1 ? dst_h - 1 : 1);

  for (int y = first; y < last; ++y) {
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

/* Weighted box means in linear time. Only visible color contributes at cutouts. */
static void tone_row(const uint8_t *row, int width, double *columns, int sign) {
  for (int x = 0; x < width; ++x) {
    const uint8_t *p = row + x * 4;
    int a = p[3] > 10 ? sign * p[3] : 0;
    columns[2*x] += a * (19*p[0] + 183*p[1] + 54*p[2]);
    columns[2*x+1] += a;
  }
}

static void tone_means(const uint8_t *pixels, int w, int h, int r,
                       double *columns, float *means) {
  memset(columns, 0, 2 * (size_t)w * sizeof(double));
  for (int y = 0; y < r && y < h; ++y)
    tone_row(pixels + 4*y*w, w, columns, 1);
  for (int y = 0; y < h; ++y) {
    if (y+r < h)
      tone_row(pixels + 4*(y+r)*w, w, columns, 1);
    if (y > r)
      tone_row(pixels + 4*(y-r-1)*w, w, columns, -1);
    double sum = 0, weight = 0;
    for (int x = 0; x < r && x < w; ++x) {
      sum += columns[2*x];
      weight += columns[2*x+1];
    }
    for (int x = 0; x < w; ++x) {
      if (x+r < w) {
        sum += columns[2*(x+r)];
        weight += columns[2*(x+r)+1];
      }
      if (x > r) {
        sum -= columns[2*(x-r-1)];
        weight -= columns[2*(x-r-1)+1];
      }
      means[y*w+x] = weight ? (float)(sum / (65280.0 * weight)) : 0;
    }
  }
}

/* Add broad and fine painted forms to the contour slopes before lighting.
 * Samples at +/-r always contain the center pixel in their averaging window. */
KSHADER_API int kshader_add_tones(const uint8_t *pixels, int w, int h,
                                  int radius, float gain, float *normals) {
  float *means = malloc((size_t)w * h * sizeof(float));
  double *columns = malloc(2 * (size_t)w * sizeof(double));
  if (!means || !columns) {
    free(means);
    free(columns);
    return 0;
  }
  for (int level = 0; level < 2; ++level) {
    int r = level ? radius : 4 * radius;
    float strength = gain * (level ? 0.3f : 0.7f);
    tone_means(pixels, w, h, r, columns, means);
    for (int y = 0; y < h; ++y) {
      int top = y >= r ? y-r : 0, bottom = y+r < h ? y+r : h-1;
      for (int x = 0; x < w; ++x) {
        int i = y*w+x;
        if (pixels[4*i+3] <= 10)
          continue;
        int left = x >= r ? x-r : 0, right = x+r < w ? x+r : w-1;
        float *n = normals + 3*i;
        n[0] += n[2] * strength * (means[y*w+left] - means[y*w+right]);
        n[1] += n[2] * strength * (means[bottom*w+x] - means[top*w+x]);
        if (level) {
          float inv = 1.0f / sqrtf(n[0]*n[0] + n[1]*n[1] + n[2]*n[2]);
          for (int c = 0; c < 3; ++c)
            n[c] *= inv;
        }
      }
    }
  }
  free(means);
  free(columns);
  return 1;
}

KSHADER_API void kshader_clip_passes(const uint8_t *alpha, int count,
                                     uint8_t *shadow, uint8_t *light, uint8_t *high) {
  for (int i = 0; i < count; ++i) {
    int j = 4*i+3;
    shadow[j] = (shadow[j]*alpha[i]+127)/255;
    light[j] = (light[j]*alpha[i]+127)/255;
    high[j] = (high[j]*alpha[i]+127)/255;
  }
}

/* Approximate -Laplacian(u) = 4 inside the silhouette with u=0 outside.
 * A disk has u = R^2 - r^2, so sqrt(u) gives a round surface without choosing
 * a radius. Solve coarse shapes first, then refine narrow limbs and contours.
 * Each grid stores u in its own squared pixel units. */
static float surface_at(const float *u, int w, int h, int x, int y) {
  return (x < 0 || x >= w || y < 0 || y >= h) ? 0.0f : u[y*w+x];
}

static float *solve_surface(const uint8_t *mask, int w, int h) {
  float *u = calloc((size_t)w*h, sizeof(float));
  if (!u)
    return NULL;
  if (w > 4 && h > 4) {
    int cw = (w+1)/2, ch = (h+1)/2;
    uint8_t *small = calloc((size_t)cw*ch, 1);
    if (!small) {
      free(u);
      return NULL;
    }
    for (int y = 0; y < h; ++y)
      for (int x = 0; x < w; ++x)
        small[(y/2)*cw+x/2] += mask[y*w+x] != 0;
    for (int i = 0; i < cw*ch; ++i)
      small[i] = small[i] >= 3;
    float *coarse = solve_surface(small, cw, ch);
    free(small);
    if (!coarse) {
      free(u);
      return NULL;
    }
    for (int y = 0; y < h; ++y) {
      int cy = y/2, sy = cy + (y%2 ? 1 : -1);
      for (int x = 0; x < w; ++x) {
        if (!mask[y*w+x])
          continue;
        int cx = x/2, sx = cx + (x%2 ? 1 : -1);
        /* Bilinear interpolation at pixel centers, times four for grid scale. */
        u[y*w+x] = (9*coarse[cy*cw+cx] + 3*surface_at(coarse,cw,ch,sx,cy)
                     + 3*surface_at(coarse,cw,ch,cx,sy)
                     + surface_at(coarse,cw,ch,sx,sy)) * 0.25f;
      }
    }
    free(coarse);
  }

  /* Alternate sweep direction to avoid a directional lighting bias. */
  for (int iter = 0; iter < 8; ++iter) {
    int step = iter%2 ? -1 : 1;
    for (int y = step > 0 ? 0 : h-1; y >= 0 && y < h; y += step) {
      for (int x = step > 0 ? 0 : w-1; x >= 0 && x < w; x += step) {
        if (mask[y*w+x])
          u[y*w+x] = 1 + 0.25f * (surface_at(u,w,h,x-1,y) + surface_at(u,w,h,x+1,y)
                                  + surface_at(u,w,h,x,y-1) + surface_at(u,w,h,x,y+1));
      }
    }
  }
  return u;
}

KSHADER_API int kshader_blend_surface(const uint8_t *mask, int w, int h,
                                      float weight, float *normals) {
  float *u = solve_surface(mask, w, h);
  if (!u)
    return 0;
  for (int i = 0; i < w*h; ++i)
    u[i] = sqrtf(u[i]);
  for (int y = 0; y < h; ++y) {
    for (int x = 0; x < w; ++x) {
      int i = y*w+x;
      if (!mask[i])
        continue;
      float dx = (surface_at(u,w,h,x-1,y) - surface_at(u,w,h,x+1,y)) * 0.5f;
      float dy = (surface_at(u,w,h,x,y+1) - surface_at(u,w,h,x,y-1)) * 0.5f;
      float k = weight / sqrtf(1 + dx*dx + dy*dy);
      float *n = normals + 3*i;
      n[0] = (1-weight)*n[0] + k*dx;
      n[1] = (1-weight)*n[1] + k*dy;
      n[2] = (1-weight)*n[2] + k;
      float inv = 1 / sqrtf(n[0]*n[0] + n[1]*n[1] + n[2]*n[2]);
      for (int c = 0; c < 3; ++c)
        n[c] *= inv;
    }
  }
  free(u);
  return 1;
}

#include "regions.h"
#include "lighting.h"
