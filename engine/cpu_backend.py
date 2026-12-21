"""ctypes wrapper around kshader_core.c (with automatic JIT build & pure-Python fallback)."""

from array import array
import ctypes
import math
from pathlib import Path
from . import fallback
from . import lighting
from ..native.build import build_native_library, get_binary_name


class CPUBackend:
    def __init__(self):
        self._lib = None
        self._load_library()

    @property
    def is_native(self) -> bool:
        return self._lib is not None

    def _load_library(self):
        pkg_dir = Path(__file__).resolve().parent.parent
        bin_path = pkg_dir / "bin" / get_binary_name()
        if not bin_path.exists():
            try:
                bin_path = build_native_library(force=False)
            except Exception:
                self._lib = None
                return

        try:
            lib = ctypes.CDLL(str(bin_path))
            c_u8_p = ctypes.POINTER(ctypes.c_uint8)
            c_f32_p = ctypes.POINTER(ctypes.c_float)

            lib.kshader_contour_edges.argtypes = [
                c_u8_p, c_u8_p, ctypes.c_int, ctypes.c_int,
                ctypes.c_float, ctypes.c_float, c_u8_p, c_u8_p,
            ]
            lib.kshader_contour_edges.restype = None

            lib.kshader_edt_meijster.argtypes = [
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                c_f32_p,
            ]
            lib.kshader_edt_meijster.restype = None

            lib.kshader_form_normals.argtypes = [
                c_f32_p, c_u8_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
                ctypes.c_float, ctypes.c_int, ctypes.c_float, ctypes.c_float, c_f32_p,
            ]
            lib.kshader_form_normals.restype = None

            lib.kshader_encode_normal_bgra.argtypes = [
                c_f32_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                c_u8_p,
            ]
            lib.kshader_encode_normal_bgra.restype = None

            lib.kshader_decode_normal_bgra.argtypes = [
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                c_f32_p,
            ]
            lib.kshader_decode_normal_bgra.restype = None

            lib.kshader_resize_rows.argtypes = [
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int, ctypes.c_int,
            ]
            lib.kshader_resize_rows.restype = None

            lib.kshader_blend_surface.argtypes = [
                c_u8_p, ctypes.c_int, ctypes.c_int, ctypes.c_float, c_f32_p
            ]
            lib.kshader_blend_surface.restype = ctypes.c_int
            lib.kshader_add_tones.argtypes = [
                c_u8_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_float, c_f32_p
            ]
            lib.kshader_add_tones.restype = ctypes.c_int
            lib.kshader_clip_passes.argtypes = [c_u8_p, ctypes.c_int, c_u8_p, c_u8_p, c_u8_p]
            lib.kshader_clip_passes.restype = None
            lib.kshader_depth_regions.argtypes = [
                c_u8_p, c_u8_p, ctypes.c_int, ctypes.c_int, ctypes.c_float,
                ctypes.c_float, ctypes.c_int, c_u8_p, c_u8_p, c_u8_p,
            ]
            lib.kshader_depth_regions.restype = ctypes.c_int
            lib.kshader_layer_rank.argtypes = [c_u8_p, c_u8_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            lib.kshader_layer_rank.restype = None
            lighting.configure(lib)
            self._lib = lib
        except Exception:
            self._lib = None

    @staticmethod
    def _u8_ptr(buf: bytearray):
        return (ctypes.c_uint8 * len(buf)).from_buffer(buf)

    @staticmethod
    def _f32_ptr(arr):
        return arr

    def allocate_normal_buffer(self, width: int, height: int):
        return (ctypes.c_float * (width * height * 3))()

    def allocate_float_buffer(self, width: int, height: int):
        return (ctypes.c_float * (width * height))()

    def resize_bgra(
        self, src: bytearray, src_w: int, src_h: int, dst_w: int, dst_h: int
    ) -> bytearray:
        if src_w == dst_w and src_h == dst_h:
            return bytearray(src)
        dst = bytearray(dst_w * dst_h * 4)
        if self._lib is not None:
            source, dest = self._u8_ptr(src), self._u8_ptr(dst)
            lighting.bands(dst_w, dst_h, lambda a, b: self._lib.kshader_resize_rows(
                source, src_w, src_h, dest, dst_w, dst_h, a, b))
            return dst
        # Pure-Python fallback
        sx_scale = (src_w - 1) / max(1, dst_w - 1)
        sy_scale = (src_h - 1) / max(1, dst_h - 1)
        for y in range(dst_h):
            sy = min(src_h - 1, int(round(y * sy_scale)))
            for x in range(dst_w):
                sx = min(src_w - 1, int(round(x * sx_scale)))
                si = (sy * src_w + sx) * 4
                di = (y * dst_w + x) * 4
                dst[di : di + 4] = src[si : si + 4]
        return dst

    def extract_edges(
        self,
        line_bgra: bytearray,
        flat_bgra: bytearray,
        width: int,
        height: int,
        line_thresh: float,
        flat_thresh: float,
    ):
        n = width * height
        omega = bytearray(n)
        edges = bytearray(n)
        if self._lib is not None:
            self._lib.kshader_contour_edges(
                self._u8_ptr(line_bgra),
                self._u8_ptr(flat_bgra),
                width,
                height,
                float(line_thresh),
                float(flat_thresh),
                self._u8_ptr(omega),
                self._u8_ptr(edges),
            )
            return omega, edges

        # Pure-Python fallback if C compiler unavailable
        lt255 = int(line_thresh * 255)
        ft2 = flat_thresh * flat_thresh
        for i in range(n):
            omega[i] = 1 if flat_bgra[i * 4 + 3] > 10 else 0
        for y in range(height):
            for x in range(width):
                idx = y * width + x
                if not omega[idx]:
                    continue
                if (
                    line_bgra[idx * 4 + 3] > lt255
                    or x == 0
                    or x == width - 1
                    or y == 0
                    or y == height - 1
                    or not omega[idx - 1]
                    or not omega[idx + 1]
                    or not omega[idx - width]
                    or not omega[idx + width]
                ):
                    edges[idx] = 1
                else:
                    idx_r = idx + 1
                    idx_d = idx + width
                    g2 = sum(
                        ((flat_bgra[idx_r * 4 + c] - flat_bgra[idx * 4 + c]) / 255.0)
                        ** 2
                        + ((flat_bgra[idx_d * 4 + c] - flat_bgra[idx * 4 + c]) / 255.0)
                        ** 2
                        for c in range(3)
                    )
                    if g2 > ft2:
                        edges[idx] = 1
        return omega, edges

    def merge_rank(self, rank, alpha, level, opacity):
        if self._lib is not None:
            self._lib.kshader_layer_rank(self._u8_ptr(rank), self._u8_ptr(alpha),
                                         len(rank), level, opacity)
        else:
            for i, a in enumerate(alpha):
                if a * opacity >= 64*255:
                    rank[i] = level

    def regions(self, flat, ink, width, height, span, threshold, edges, flats=True, control=None):
        field = bytearray(4 * width * height)
        if self._lib is None:
            count = fallback.regions(flat, ink, width, height, span, threshold, flats, edges, field, control)
        else:
            count = self._lib.kshader_depth_regions(
                self._u8_ptr(flat), self._u8_ptr(ink), width, height, span, threshold, flats,
                self._u8_ptr(control) if control is not None else None, self._u8_ptr(edges), self._u8_ptr(field),
            )
            if count < 0:
                raise MemoryError("Insufficient memory for artwork regions.")
        return count, field

    def compute_auto_normals(
        self,
        omega: bytearray,
        edges: bytearray,
        width: int,
        height: int,
        radius: float,
        depth: float,
        profile: int,
        chisel_gamma: float,
        smooth_sigma: float,
    ):
        if not any(edges):
            # An opaque, borderless painting can have no contour seeds.
            field = array("f", [0, 0, 1]) * (width * height)
            return (ctypes.c_float * len(field)).from_buffer(field)
        dist = self.allocate_float_buffer(width, height)
        normals = self.allocate_normal_buffer(width, height)
        if self._lib is not None:
            self._lib.kshader_edt_meijster(
                self._u8_ptr(edges),
                self._u8_ptr(omega),
                width,
                height,
                dist,
            )
            self._lib.kshader_form_normals(
                dist,
                self._u8_ptr(omega),
                width,
                height,
                float(radius),
                float(depth),
                int(profile),
                float(chisel_gamma),
                float(smooth_sigma),
                normals,
            )
            return normals

        fallback.contours(dist, normals, edges, omega, width, height, radius,
                          depth, profile, chisel_gamma, smooth_sigma)
        return normals

    def blend_surface(self, normals, mask, w, h, weight):
        if self._lib is not None:
            if not self._lib.kshader_blend_surface(self._u8_ptr(mask), w, h, weight, normals):
                raise MemoryError("Insufficient memory for the silhouette.")
            return
        # Approximate the broad surface with a second, silhouette-only contour.
        edges = bytearray(w*h)
        for i, active in enumerate(mask):
            if active:
                edges[i] = (i < w or i >= w*(h-1) or i%w in (0, w-1)
                            or not (mask[i-1] and mask[i+1] and mask[i-w] and mask[i+w]))
        radius = max(4, math.sqrt(sum(mask)) * 0.4)
        broad = self.compute_auto_normals(mask, edges, None, w, h, radius, 1, 0, 1,
                                          radius * 0.08, False)
        for i in range(0, len(normals), 3):
            v = [(1-weight)*normals[j] + weight*broad[j] for j in range(i, i+3)]
            length = math.hypot(*v)
            normals[i:i+3] = [c / length for c in v]

    def add_tones(self, pixels, normals, mask, w, h, radius, gain):
        if self._lib is None:
            fallback.add_tones(pixels, normals, mask, w, h, radius, gain)
        elif not self._lib.kshader_add_tones(
            self._u8_ptr(pixels), w, h, radius, gain, normals
        ):
            raise MemoryError("Insufficient memory for painted detail.")

    def clip_passes(self, alpha, *passes):
        if self._lib is not None:
            self._lib.kshader_clip_passes(
                self._u8_ptr(alpha), len(alpha), *(self._u8_ptr(p) for p in passes)
            )
        else:
            for layer in passes:
                layer[3::4] = bytes((a*b+127)//255 for a, b in zip(alpha, layer[3::4]))

    def encode_normal_bgra(
        self, normals, omega: bytearray, width: int, height: int, flip_y: bool
    ) -> bytearray:
        out_bgra = bytearray(width * height * 4)
        if self._lib is not None:
            self._lib.kshader_encode_normal_bgra(
                normals,
                self._u8_ptr(omega),
                width,
                height,
                1 if flip_y else 0,
                self._u8_ptr(out_bgra),
            )
            return out_bgra
        y_sign = -1.0 if flip_y else 1.0
        for i in range(width * height):
            if not omega[i]:
                out_bgra[i * 4 : i * 4 + 4] = b"\xff\x80\x80\x00"
            else:
                nx = normals[i * 3 + 0]
                ny = normals[i * 3 + 1] * y_sign
                nz = normals[i * 3 + 2]
                out_bgra[i * 4 + 0] = int(
                    max(0, min(255, round((0.5 * nz + 0.5) * 255)))
                )
                out_bgra[i * 4 + 1] = int(
                    max(0, min(255, round((0.5 * ny + 0.5) * 255)))
                )
                out_bgra[i * 4 + 2] = int(
                    max(0, min(255, round((0.5 * nx + 0.5) * 255)))
                )
                out_bgra[i * 4 + 3] = 255
        return out_bgra

    def decode_normal_bgra(
        self,
        normal_bgra: bytearray,
        omega: bytearray,
        width: int,
        height: int,
        flip_y: bool,
    ):
        normals = self.allocate_normal_buffer(width, height)
        if self._lib is not None:
            self._lib.kshader_decode_normal_bgra(
                self._u8_ptr(normal_bgra),
                self._u8_ptr(omega),
                width,
                height,
                1 if flip_y else 0,
                normals,
            )
            return normals
        y_sign = -1.0 if flip_y else 1.0
        for i in range(width * height):
            nz = max(0.05, 2.0 * (normal_bgra[i * 4 + 0] / 255.0) - 1.0)
            ny = (2.0 * (normal_bgra[i * 4 + 1] / 255.0) - 1.0) * y_sign
            nx = 2.0 * (normal_bgra[i * 4 + 2] / 255.0) - 1.0
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            normals[i * 3 + 0] = nx * inv
            normals[i * 3 + 1] = ny * inv
            normals[i * 3 + 2] = nz * inv
        return normals
