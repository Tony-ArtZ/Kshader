"""Flat artwork fixtures for region, light and occlusion tests."""
import unittest
from test_adaptive import CPUBackend
from kshader.engine import lighting


def fixtures():
    cpu = CPUBackend()
    if cpu.is_native:
        yield cpu
    cpu = CPUBackend()
    cpu._lib = None
    yield cpu


def flats(w=64):
    # A raised patch surrounded by a single color on all sides.
    return bytearray(c for y in range(w) for x in range(w)
                     for c in ((45, 65, 85, 255) if w*3//8 <= x < w*5//8
                               and w//4 <= y < w*3//4 else (100, 155, 235, 255)))


class RegionTest(unittest.TestCase):
    def test_patch_and_small_details(self):
        for cpu in fixtures():
            pixels = flats()
            ink = bytearray(len(pixels))
            pixels[4*66:4*67] = bytes([5, 15, 25, 255])
            for i in range(64):
                pixels[4*i+1] += 10
            edges = bytearray(4096)
            count, field = cpu.regions(pixels, ink, 64, 64, 64, .1, edges)
            self.assertEqual(count, 2)
            self.assertFalse(any(edges[:128]))
            self.assertTrue(edges[32*64+24])
            self.assertGreater(field[4*(32*64+32)], field[4*66])

    def test_antialiased_seam_and_continuous_ramp(self):
        for cpu in fixtures():
            pixels = bytearray(c for y in range(64) for x in range(64)
                               for c in (min(240, max(10, (x-20)*10)),)*3 + (255,))
            ink = bytearray(len(pixels))
            # A single line of transitional colors must not bridge both flats.
            for y in range(1,64):
                for x in range(64):
                    pixels[(y*64+x)*4:(y*64+x)*4+3] = bytes([10 if x<32 else 240])*3
            count, _ = cpu.regions(pixels, ink, 64, 64, 64, .1, bytearray(4096))
            self.assertEqual(count, 2)
            ramp = bytearray(c for y in range(64) for x in range(64)
                             for c in (x*4,)*3 + (255,))
            count, _ = cpu.regions(ramp, ink, 64, 64, 64, .1, bytearray(4096), flats=False)
            self.assertEqual(count, 1)

    def test_ink_boundary(self):
        for cpu in fixtures():
            flat = bytearray([90, 40, 20, 255])*4096
            ink = bytearray(len(flat))
            ink[4*32+3::256] = bytes([255])*64
            count, _ = cpu.regions(flat, ink, 64, 64, 64, .1, bytearray(4096))
            self.assertEqual(count, 2)
            ink[4*32+3] = 0
            count, _ = cpu.regions(flat, ink, 64, 64, 64, .1, bytearray(4096))
            self.assertEqual(count, 1)

    def test_continuing_contour_and_explicit_depth(self):
        for cpu in fixtures():
            # Split the right half. The continuous left edge gains a T junction.
            pixels = bytearray([50, 50, 50, 255])*4096
            ink = bytearray(len(pixels))

            def depth(split, marks=None):
                for y in range(64):
                    tone = 220 if split and y > 31 else 140
                    pixels[(y*64+32)*4:(y+1)*64*4] = bytes([tone]*3+[255])*32
                _, field = cpu.regions(pixels, ink, 64, 64, 64, .1, bytearray(4096),
                                       control=marks)
                return field[0]

            self.assertGreater(depth(True), depth(False))
            marks = bytearray(len(pixels))
            marks[1] = 255
            self.assertGreater(depth(True, marks), 245)
            marks[1], marks[2] = 0, 255
            self.assertLess(depth(True, marks), 10)

    @staticmethod
    def render(cpu, pixels, field, w, direction=(0,0,1), volume=1,
               point=(0,0,0), ambient=None, normal=(0,0,1)):
        n = len(pixels)//4
        normals = cpu.allocate_normal_buffer(w, n//w)
        normals[:] = list(normal)*n
        s = lighting.Lighting((1,1,1,1), (1,1,1,1), (.3,.3,.3,.5),
                              direction, point, w, volume, .45, .1, .8, .15, 1, 1)
        return lighting.shade(cpu, normals, pixels, field, ambient or bytearray(len(pixels)),
                              w, n//w, s)

    def test_cast_follows_light(self):
        for cpu in fixtures():
            pixels = flats()
            _, field = cpu.regions(pixels, bytearray(len(pixels)), 64, 64, 64, .1, bytearray(4096))

            def sample(direction, volume=1):
                passes = self.render(cpu, pixels, field, 64, direction, volume)
                return [p[4*(32*64+23)+3] for p in passes[:2]]

            self.assertEqual(sample((.8,0,.6)), [117,0])
            self.assertEqual(sample((-.8,0,.6)), [0,255])
            self.assertEqual(sample((0,0,1)), [0,255])
            self.assertEqual(sample((.8,0,.6), 0), [0,255])

    def test_shadow_pigment(self):
        pixels = bytearray([20,90,250,255, 250,90,20,255, 8,8,8,255, 230,230,230,255])
        for cpu in fixtures():
            field = bytearray([0,0,0,255])*4
            shadow = self.render(cpu, pixels, field, 4, (0,0,-1))[0]
            self.assertGreater(shadow[2], shadow[0])
            self.assertGreater(shadow[4], shadow[6])
            self.assertLess(shadow[11], shadow[15])
            self.assertEqual(shadow[12], shadow[14])

    def test_contacts_and_reflected_color(self):
        for cpu in fixtures():
            pixels = flats()
            _, field = cpu.regions(pixels, bytearray(len(pixels)), 64, 64, 64, .1, bytearray(4096))
            env = lighting.environment(cpu, pixels, field, 64, 64, 64)
            side = 4*(32*64+23)
            self.assertGreater(env[side+3], 0)
            self.assertEqual(env[side+7], 0)
            self.assertEqual(env[side-13], 0)
            self.assertLess(env[side+2], pixels[side+2])
            before = field[:]
            for direction in ((0,0,1), (-1,0,0)):
                shadow, _, glint = self.render(cpu, pixels, field, 64, direction, ambient=env)
                self.assertGreater(shadow[side+3], 0)
                self.assertEqual(field, before)
            self.assertGreater(glint[side+3], 0)
            self.assertGreater(glint[side+2], glint[side])

    def test_point_and_rim(self):
        for cpu in fixtures():
            pixels = bytearray([150,170,240,255])*32
            field = bytearray([0,0,0,255])*32
            left = self.render(cpu, pixels, field, 32, point=(0,0,12))[1]
            right = self.render(cpu, pixels, field, 32, point=(31,0,12))[1]
            self.assertGreater(left[3], left[4*3+3])
            self.assertGreater(left[3], right[3])
            self.assertEqual(left[3::4], right[3::4][::-1])
            rim = self.render(cpu, pixels, field, 32, (.8,0,-.6), normal=(.96,0,.28))[2]
            dark = self.render(cpu, pixels, field, 32, (-.8,0,-.6), normal=(.96,0,.28))[2]
            self.assertGreater(rim[3], dark[3]+100)
