"""Headless checks. Import engine modules without starting Krita."""
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name, path in (("kshader", ROOT), ("kshader.engine", ROOT / "engine")):
    module = types.ModuleType(name)
    module.__path__ = [str(path)]
    sys.modules[name] = module

from kshader.engine.artwork import analyze
from kshader.engine.cpu_backend import CPUBackend


def ramp(w, h):
    return bytearray(channel for y in range(h) for x in range(w)
                     for channel in (x*255//w,)*3 + (255,))


class AdaptiveTest(unittest.TestCase):
    def test_scale_and_look(self):
        for w in (64, 256, 1024):
            flat = bytearray([30, 60, 120, 255]) * (w*w)
            art = analyze(flat, None, w, w)
            self.assertEqual(art.look("Auto"), "Anime")
            self.assertEqual(art.span, w)
            self.assertEqual(analyze(ramp(w,w), None, w, w).look("Auto"), "Realistic")
            self.assertEqual(art.look("Illustration"), "Illustration")

    def test_transparency(self):
        with self.assertRaises(ValueError):
            analyze(bytearray(64), None, 4, 4)
        pixels = bytearray(400)
        pixels[:100] = bytes([30, 40, 50, 200]) * 25
        self.assertEqual(analyze(pixels, None, 10, 10).span, 5)
        cpu = CPUBackend()
        for backend in (cpu._lib, None):
            cpu._lib = backend
            layers = [bytearray([255]*12) for _ in range(3)]
            cpu.clip_passes(bytearray([0, 128, 255]), *layers)
            for layer in layers:
                self.assertEqual(layer[3::4], bytes([0,128,255]))

    def test_tone_normals(self):
        cpu = CPUBackend()
        w, h = 63, 23
        pixels = ramp(w, h)
        pixels[3:4*w:4] = bytes(w)
        fields = []
        for backend in (cpu._lib, None):
            cpu._lib = backend
            mask = bytearray(int(a > 10) for a in pixels[3::4])
            normals = cpu.allocate_normal_buffer(w, h)
            for i in range(w*h):
                normals[3*i+2] = 1
            cpu.add_tones(pixels, normals, mask, w, h, 3, 2)
            fields.append(normals)
            self.assertLess(normals[3*(w+30)], -0.3)
            self.assertAlmostEqual(normals[3*(w+30)+1], 0)
            for i in range(w*h):
                self.assertAlmostEqual(math.hypot(*normals[3*i:3*i+3]), 1, places=5)
        self.assertLess(max(abs(a-b) for a,b in zip(*fields)), 1e-5)

    def test_surface_scales_with_flat_silhouette(self):
        cpu = CPUBackend()
        slopes = []
        for w in (64, 256):
            mask = bytearray((x-w//2)**2 + (y-w//2)**2 < (w*0.46)**2
                             for y in range(w) for x in range(w))
            normals = cpu.allocate_normal_buffer(w, w)
            cpu.blend_surface(normals, mask, w, w, 1)
            left = normals[3*(w*w//2+w//4)]
            right = normals[3*(w*w//2+3*w//4)]
            self.assertLess(left, -0.3)
            self.assertAlmostEqual(left, -right, delta=0.08)
            slopes.append(left)
        self.assertAlmostEqual(*slopes, delta=0.08)

    def test_fallback_contour(self):
        cpu = CPUBackend()
        cpu._lib = None
        w = 32
        mask, edges = cpu.extract_edges(bytearray(4*w*w), bytearray([255]*4*w*w),
                                        w, w, .17, .18)
        normals = cpu.compute_auto_normals(mask, edges, w, w, 8, 1, 0, .75, 1)
        self.assertLess(normals[(16*w+2)*3], -0.2)


if __name__ == "__main__":
    unittest.main()
