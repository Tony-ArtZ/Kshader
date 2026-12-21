"""Exercise the packaged renderer with only the Python standard library."""

import math
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from package_plugin import create_release_zip


class PortableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        # Use a clean package directory so a developer's existing library can
        # neither hide a fallback bug nor be overwritten by this test.
        with patch("package_plugin.build_native_library", side_effect=AssertionError):
            bundle = create_release_zip(root / "portable.zip", python_only=True)
        with ZipFile(bundle) as archive:
            assert not any(name.startswith("kshader/bin/") for name in archive.namelist())
            archive.extractall(root)
        # Bypass only the dock registration, which needs a running Krita host.
        pkg = types.ModuleType("portable_kshader")
        pkg.__path__ = [str(root / "kshader")]
        sys.modules[pkg.__name__] = pkg
        from portable_kshader.engine import pipeline
        cls.engine = pipeline

    def test_cutout(self):
        w, h = 47, 38
        flat = bytearray(4*w*h)
        ink = bytearray(len(flat))
        for i in range(w*h):
            y, x = divmod(i, w)
            if (x-23)**2 + (y-19)**2 < 17**2:
                flat[4*i:4*i+4] = bytes((40, 80, 180 if x < 22 else 70, 255))
                if x == 22:
                    ink[4*i+3] = 255
        with patch("subprocess.run", side_effect=AssertionError("Compiler invoked")) as run:
            pipeline = self.engine.KShaderPipeline()
            run.assert_not_called()
        self.assertFalse(pipeline.cpu.is_native)
        self.assertIsNone(pipeline.gl)
        for look in ("Auto", "Anime", "Illustration", "Realistic"):
            with self.subTest(look=look):
                identity = (1, 2, 3, w, h, look)
                params = self.engine.RenderParams(look=look)
                request = self.engine.Request(identity, params, (flat, ink, None, None), False, None)
                scene, layers, _ = pipeline.compute(request)
                self.assertEqual(scene.region_count, 2)
                self.assertFalse(scene.gpu)
                n = scene.surface.normals
                self.assertLess(n[3*(19*w+9)], 0)
                self.assertGreater(n[3*(19*w+37)], 0)
                for i in range(w*h):
                    self.assertAlmostEqual(math.hypot(*n[3*i:3*i+3]), 1, places=5)
                self.assertTrue(any(layers[0][3::4]))
                self.assertTrue(any(layers[1][3::4]))
                for layer in layers:
                    self.assertEqual(len(layer), len(flat))
                    self.assertFalse(any(a for a, m in zip(layer[3::4], flat[3::4]) if not m))
                params.point = True
                params.highlight_strength = 0
                moved = self.engine.Request(identity, params, None, False, scene)
                cached, relit, _ = pipeline.compute(moved)
                self.assertIs(cached.surface, scene.surface)
                self.assertNotEqual(layers[1], relit[1])
                self.assertFalse(any(relit[2][3::4]))

                # Exercise the same reduced preview used while dragging on a large canvas.
                pipeline.PROXY_MAX_DIM = 24
                drag = self.engine.Request(identity, params, None, True, cached)
                preview, passes, _ = pipeline.compute(drag)
                self.assertEqual(preview.proxy.w, 24)
                for layer in passes:
                    self.assertEqual(len(layer), len(flat))
                    self.assertFalse(any(a for a, m in zip(layer[3::4], flat[3::4]) if not m))


if __name__ == "__main__":
    unittest.main()
