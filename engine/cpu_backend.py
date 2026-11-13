"""ctypes wrapper around kshader_core.c (with automatic JIT build & pure-Python fallback)."""

import ctypes
import math
import platform
from pathlib import Path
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

            lib.kshader_extract_edges.argtypes = [
                c_u8_p,
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_float,
                ctypes.c_float,
                ctypes.c_int,
                c_u8_p,
                c_u8_p,
            ]
            lib.kshader_extract_edges.restype = None

            lib.kshader_edt_meijster.argtypes = [
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                c_f32_p,
            ]
            lib.kshader_edt_meijster.restype = None

            lib.kshader_height_to_normals.argtypes = [
                c_f32_p,
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_float,
                ctypes.c_float,
                ctypes.c_int,
                ctypes.c_float,
                ctypes.c_float,
                ctypes.c_int,
                c_f32_p,
            ]
            lib.kshader_height_to_normals.restype = None

            lib.kshader_poisson_diffuse.argtypes = [
                c_f32_p,
                c_u8_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_float,
                ctypes.c_int,
                c_f32_p,
            ]
            lib.kshader_poisson_diffuse.restype = None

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

            lib.kshader_adjust_normals.argtypes = [
                c_f32_p,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_float,
                ctypes.c_float,
                c_f32_p,
            ]
            lib.kshader_adjust_normals.restype = None

            lib.kshader_relight.argtypes = [
                c_f32_p,   # normals
                c_u8_p,    # omega_mask
                ctypes.c_int,    # width
                ctypes.c_int,    # height
                ctypes.c_float,  # lx
                ctypes.c_float,  # ly
                ctypes.c_float,  # lz
                ctypes.c_float,  # ml_r
                ctypes.c_float,  # ml_g
                ctypes.c_float,  # ml_b
                ctypes.c_float,  # ml_intensity
                ctypes.c_float,  # hl_r
                ctypes.c_float,  # hl_g
                ctypes.c_float,  # hl_b
                ctypes.c_float,  # hl_intensity
                ctypes.c_float,  # sr
                ctypes.c_float,  # sg
                ctypes.c_float,  # sb
                ctypes.c_float,  # shadow_opacity
                ctypes.c_int,    # shading_mode
                ctypes.c_float,  # shadow_thresh
                ctypes.c_float,  # softness
                ctypes.c_float,  # high_thresh
                ctypes.c_float,  # wrap
                c_u8_p,   # out_shadow_bgra
                c_u8_p,   # out_main_light_bgra
                c_u8_p,   # out_high_bgra
            ]
            lib.kshader_relight.restype = None

            lib.kshader_resize_bgra.argtypes = [
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
                c_u8_p,
                ctypes.c_int,
                ctypes.c_int,
            ]
            lib.kshader_resize_bgra.restype = None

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
            self._lib.kshader_resize_bgra(
                self._u8_ptr(src),
                src_w,
                src_h,
                self._u8_ptr(dst),
                dst_w,
                dst_h,
            )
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
        guide_bgra: bytearray,
        width: int,
        height: int,
        line_thresh: float,
        flat_thresh: float,
        use_guides: bool,
    ):
        n = width * height
        omega = bytearray(n)
        edges = bytearray(n)
        if self._lib is not None:
            g_ptr = self._u8_ptr(guide_bgra) if guide_bgra is not None else None
            self._lib.kshader_extract_edges(
                self._u8_ptr(line_bgra),
                self._u8_ptr(flat_bgra),
                g_ptr,
                width,
                height,
                float(line_thresh),
                float(flat_thresh),
                1 if use_guides and guide_bgra is not None else 0,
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

    def compute_auto_normals(
        self,
        omega: bytearray,
        edges: bytearray,
        guide_bgra: bytearray,
        width: int,
        height: int,
        radius: float,
        depth: float,
        profile: int,
        chisel_gamma: float,
        smooth_sigma: float,
        use_guides: bool,
    ):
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
            g_ptr = self._u8_ptr(guide_bgra) if guide_bgra is not None else None
            self._lib.kshader_height_to_normals(
                dist,
                self._u8_ptr(omega),
                g_ptr,
                width,
                height,
                float(radius),
                float(depth),
                int(profile),
                float(chisel_gamma),
                float(smooth_sigma),
                1 if use_guides and guide_bgra is not None else 0,
                normals,
            )
            return normals

        # Pure-Python fallback
        for i in range(width * height):
            normals[i * 3 + 2] = 1.0
        return normals

    def diffuse_normals(
        self,
        auto_normals,
        omega: bytearray,
        guide_bgra: bytearray,
        width: int,
        height: int,
        lam: float,
        iterations: int,
    ):
        out_normals = self.allocate_normal_buffer(width, height)
        if self._lib is not None:
            g_ptr = self._u8_ptr(guide_bgra) if guide_bgra is not None else None
            self._lib.kshader_poisson_diffuse(
                auto_normals,
                self._u8_ptr(omega),
                g_ptr,
                width,
                height,
                float(lam),
                int(iterations),
                out_normals,
            )
            return out_normals
        ctypes.memmove(out_normals, auto_normals, ctypes.sizeof(auto_normals))
        return out_normals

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

    def adjust_normals(
        self,
        in_normals,
        omega: bytearray,
        width: int,
        height: int,
        strength: float,
        blur_sigma: float,
    ):
        out_normals = self.allocate_normal_buffer(width, height)
        if self._lib is not None:
            self._lib.kshader_adjust_normals(
                in_normals,
                self._u8_ptr(omega),
                width,
                height,
                float(strength),
                float(blur_sigma),
                out_normals,
            )
            return out_normals
        ctypes.memmove(out_normals, in_normals, ctypes.sizeof(in_normals))
        return out_normals

    def relight(
        self,
        normals,
        omega: bytearray,
        width: int,
        height: int,
        light_dir,
        main_light_color,
        main_light_intensity: float,
        highlight_color,
        highlight_intensity: float,
        shadow_color,
        shadow_opacity: float,
        shading_mode: int,
        shadow_thresh: float,
        softness: float,
        high_thresh: float,
        wrap: float,
    ):
        shadow_bgra = bytearray(width * height * 4)
        main_light_bgra = bytearray(width * height * 4)
        high_bgra = bytearray(width * height * 4)
        lx, ly, lz = light_dir
        ml_r, ml_g, ml_b = main_light_color
        hl_r, hl_g, hl_b = highlight_color
        sr, sg, sb = shadow_color

        if self._lib is not None:
            self._lib.kshader_relight(
                normals,
                self._u8_ptr(omega),
                width,
                height,
                float(lx),
                float(ly),
                float(lz),
                float(ml_r),
                float(ml_g),
                float(ml_b),
                float(main_light_intensity),
                float(hl_r),
                float(hl_g),
                float(hl_b),
                float(highlight_intensity),
                float(sr),
                float(sg),
                float(sb),
                float(shadow_opacity),
                int(shading_mode),
                float(shadow_thresh),
                float(softness),
                float(high_thresh),
                float(wrap),
                self._u8_ptr(shadow_bgra),
                self._u8_ptr(main_light_bgra),
                self._u8_ptr(high_bgra),
            )
            return shadow_bgra, main_light_bgra, high_bgra

        # Pure-Python fallback
        for i in range(width * height):
            if not omega[i]:
                shadow_bgra[i * 4 : i * 4 + 4] = b"\xff\xff\xff\x00"
                main_light_bgra[i * 4 : i * 4 + 4] = b"\x00\x00\x00\x00"
                high_bgra[i * 4 : i * 4 + 4] = b"\x00\x00\x00\x00"
                continue
            d = (
                normals[i * 3 + 0] * lx
                + normals[i * 3 + 1] * ly
                + normals[i * 3 + 2] * lz
            )
            diff = max(0.0, min(1.0, (d + wrap) / (1.0 + wrap)))
            ms = max(
                0.0,
                min(
                    1.0,
                    1.0 - (diff - (shadow_thresh - softness)) / max(1e-4, 2 * softness),
                ),
            )
            mh = max(
                0.0,
                min(1.0, (diff - (high_thresh - softness)) / max(1e-4, 2 * softness)),
            )
            ml = max(0.0, min(1.0, 1.0 - ms))

            out_sr = sr
            out_sg = sg
            out_sb = sb
            if ms > 0.001 and ms < 0.65:
                t = ms / 0.65
                out_sr = sr + (1.0 - sr) * 0.22 * (1.0 - t)
                out_sg = sg + (1.0 - sg) * 0.16 * (1.0 - t)
                out_sb = sb + (1.0 - sb) * 0.10 * (1.0 - t)
            shadow_bgra[i * 4 + 0] = int(max(0, min(255, round(out_sb * 255))))
            shadow_bgra[i * 4 + 1] = int(max(0, min(255, round(out_sg * 255))))
            shadow_bgra[i * 4 + 2] = int(max(0, min(255, round(out_sr * 255))))
            shadow_bgra[i * 4 + 3] = int(min(1.0, ms * shadow_opacity) * 255)

            main_light_bgra[i * 4 + 0] = int(max(0, min(255, round(ml_b * 255))))
            main_light_bgra[i * 4 + 1] = int(max(0, min(255, round(ml_g * 255))))
            main_light_bgra[i * 4 + 2] = int(max(0, min(255, round(ml_r * 255))))
            main_light_bgra[i * 4 + 3] = int(min(1.0, ml * main_light_intensity) * 255)

            high_bgra[i * 4 + 0] = int(max(0, min(255, round(hl_b * 255))))
            high_bgra[i * 4 + 1] = int(max(0, min(255, round(hl_g * 255))))
            high_bgra[i * 4 + 2] = int(max(0, min(255, round(hl_r * 255))))
            high_bgra[i * 4 + 3] = int(min(1.0, mh * highlight_intensity) * 255)
        return shadow_bgra, main_light_bgra, high_bgra
