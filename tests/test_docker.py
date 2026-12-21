"""Offscreen interaction tests. Requires PyQt and a simulated Krita layer tree."""
import os
from pathlib import Path
import sys
import types
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
package = types.ModuleType("kshader")
package.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules["kshader"] = package
from kshader.qt_compat import QtWidgets


class Node:
    def __init__(self, name, kind="paintlayer"):
        self.label = name
        self.kind = kind
        self.parent = None
        self.children = []
        self.data = bytes(4 * 64 * 64)
        self._visible = True

    def addChildNode(self, child, above):
        if above is None:
            self.children.append(child)
        else:
            self.children.insert(self.children.index(above)+1, child)
        child.parent = self

    def setPixelData(self, data, *args):
        self.data = bytes(data)
        return True

    def setVisible(self, state):
        self._visible = state

    def visible(self): return self._visible
    def uniqueId(self): return id(self)
    def childNodes(self): return self.children
    def parentNode(self): return self.parent
    def pixelData(self, *args): return self.data
    def name(self): return self.label
    def type(self): return self.kind
    def colorModel(self): return "RGBA"
    def colorDepth(self): return "U8"
    def setBlendingMode(self, mode): pass
    def setInheritAlpha(self, state): pass
    def setOpacity(self, amount): pass


class Document:
    def __init__(self):
        self.root = Node("root", "grouplayer")
        self.layer = Node("Painting")
        self.root.addChildNode(self.layer, None)
        self.layer.data = bytes(c for y in range(64) for x in range(64)
                                for c in (x*4,)*3 + (255,))

    def rootNode(self): return self.root
    def activeNode(self): return self.layer
    def width(self): return 64
    def height(self): return 64
    def createNode(self, name, kind): return Node(name, kind)
    def createGroupLayer(self, name): return Node(name, "grouplayer")
    def refreshProjection(self): pass


class Krita:
    @staticmethod
    def instance(): return Krita

    @staticmethod
    def activeDocument(): return Krita.doc


sys.modules["krita"] = types.SimpleNamespace(
    DockWidget=QtWidgets.QDockWidget, Krita=Krita, ManagedColor=object
)
from kshader.docker import KShaderDocker
from kshader.engine.krita_bridge import ensure_kshader_hierarchy


class DockerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        Krita.doc = Document()
        self.ui = KShaderDocker()

    def test_single_layer(self):
        ui = self.ui
        ui.combo_preset.setCurrentIndex(2)
        self.assertEqual(len(Krita.doc.root.children), 1)
        self.assertEqual(ui.combo_line.currentIndex(), 0)
        ui.btn_generate.click()
        self.assertIn("Realistic", ui.hint.text())
        layers = ensure_kshader_hierarchy(Krita.doc)
        old = ui._pipeline.scene.surface.normals
        ui._sphere_drag(-0.8, 0, True)
        ui._render(proxy=True)
        ui._commit()
        self.assertIs(ui._pipeline.scene.surface.normals, old)
        ui._sliders["amount"].setValue(0)
        ui._commit()
        for name in ("highlight", "main_light", "shadow"):
            self.assertFalse(any(layers[name].data[3::4]))
        ui._reset_light()
        self.assertEqual(ui.combo_look.findText("Classic"), -1)
        ui.combo_look.setCurrentText("Anime")
        self.assertIsNot(ui._pipeline.scene.surface.normals, old)
        self.assertTrue(any(layers["shadow"].data[3::4]))
        self.assertEqual(len(Krita.doc.root.children), 2)
        ui.combo_line.setCurrentIndex(1)
        self.assertFalse(ui.btn_generate.isEnabled())

    def test_flat_color_shading_and_protect(self):
        doc = Krita.doc
        ui = self.ui
        pixels = bytes(c for y in range(64) for x in range(64)
                       for c in (60, 120 if x < 32 else 170, 200,
                                 255 if (x-32)**2 + (y-32)**2 < 28**2 else 0))
        doc.layer.data = pixels
        ui._generate()
        self.assertIn("Anime", ui.hint.text())
        layers = ensure_kshader_hierarchy(doc)
        ui.combo_look.setCurrentText("Realistic")
        first = layers["shadow"].data[3::4]
        self.assertGreater(len(set(first)), 20)
        ui._sphere_drag(-0.64, -0.62, True)
        ui._commit()
        second = layers["shadow"].data[3::4]
        self.assertGreater(first[32*64+10], second[32*64+10])
        self.assertFalse(any(a for a,b in zip(second,pixels[3::4]) if not b))
        self.assertNotIn("guides", layers)
        self.assertNotIn("normal", layers)
        mark = ensure_kshader_hierarchy(doc, doc.layer, "Protect")["Protect"]
        paint = bytearray(len(pixels))
        center = 32*64+32
        paint[4*center+3] = 255
        mark.data = paint
        old = ui._pipeline.scene.surface
        ui._generate()
        self.assertIs(old, ui._pipeline.scene.surface)
        for name in ("main_light", "highlight", "shadow"):
            self.assertEqual(layers[name].data[4*center+3], 0)
        self.assertFalse(mark.visible())
        self.assertEqual(doc.layer.data, pixels)

    def test_proxy_reuses_region_fields(self):
        from test_regions import flats
        ui = self.ui
        pipeline = ui._pipeline
        pipeline.PROXY_MAX_DIM = 32
        Krita.doc.layer.data = flats()
        ui._generate()
        self.assertEqual(pipeline.scene.region_count, 2)
        field = pipeline.scene.surface.field
        self.assertTrue(any(pipeline.scene.surface.ambient[3::4]))
        ui._sphere_drag(0.9, 0.1, True)
        ui._render(proxy=True)
        proxy = pipeline.scene.proxy
        self.assertEqual(len(proxy.field), 32*32*4)
        ui._sphere_drag(-0.9, 0.1, True)
        ui._render(proxy=True)
        ui._commit()
        self.assertIs(pipeline.scene.surface.field, field)
        self.assertIs(pipeline.scene.proxy, proxy)
        Krita.doc.layer.data = bytes([20, 60, 180, 255])*4096
        ui._generate()
        self.assertEqual(pipeline.scene.region_count, 1)
        self.assertIsNone(pipeline.scene.proxy)

    def test_compare_restores_visibility(self):
        self.ui._generate()
        group = ensure_kshader_hierarchy(Krita.doc)["group"]
        self.ui.compare.pressed.emit()
        self.assertFalse(group.visible())
        self.ui.compare.released.emit()
        self.assertTrue(group.visible())
        group.setVisible(False)
        self.ui.compare.click()
        self.assertFalse(group.visible())

    def test_source_outputs_stay_separate(self):
        doc = Krita.doc
        sibling = Node("Second")
        doc.root.addChildNode(sibling, None)
        a = ensure_kshader_hierarchy(doc, doc.layer, "Raise")
        b = ensure_kshader_hierarchy(doc, sibling)
        self.assertNotEqual(a["group"], b["group"])
        self.assertNotIn("Raise", b)
        self.assertIs(ensure_kshader_hierarchy(doc, doc.layer)["group"], a["group"])

    def test_queued_changes_and_document_switch(self):
        ui = self.ui
        ui.ASYNC_PIXELS = 1
        ui._generate()
        ui._sliders["amount"].setValue(0)
        ui._commit()
        for _ in range(2):
            ui._job[0].result(timeout=5)
            ui._finish_job()
        self.assertFalse(any(ui._pipeline.layers["shadow"].data[3::4]))
        ui._reset_light()
        old_layers = ui._pipeline.layers
        Krita.doc = Document()
        ui._refresh_layers()
        ui._job[0].result(timeout=5)
        ui._finish_job()
        self.assertIsNone(ui._pipeline.scene)
        self.assertEqual(len(Krita.doc.root.children), 1)
        self.assertFalse(any(old_layers["shadow"].data[3::4]))

    def test_preset_reset_and_palette(self):
        from kshader.engine import presets
        from kshader.engine.pipeline import RenderParams
        ui = self.ui
        ui.combo_look.setCurrentText("Realistic")
        ui.light_type.setCurrentIndex(1)
        ui._sliders["amount"].setValue(145)
        ui._sliders["normal_strength"].setValue(253)
        for i, data in enumerate(presets.LIGHTING_PRESETS, 1):
            ui.combo_preset.setCurrentIndex(i)
            self.assertFalse(ui.combo_preset.itemIcon(i).isNull())
            self.assertEqual(ui._params.look, "Realistic")
            self.assertFalse(ui._params.point)
            self.assertEqual(ui._params.amount, 1)
            self.assertEqual(ui._params.normal_strength, 1)
            self.assertEqual(ui.direction.text(), ui.sphere.direction_name())
            restored = presets.restore(presets.settings(ui._params))
            self.assertEqual(restored, ui._params)
        ui.combo_preset.setCurrentIndex(1)
        self.assertEqual(ui._params, RenderParams(look="Realistic"))

    def test_saved_light_angle_and_controls(self):
        from kshader.engine import presets
        from kshader.engine.direction import light_vector
        from kshader.qt_compat import QtCore, QtGui
        import math
        for u,v in [(0.,0.),(.64,-.62),(-.8,.6),(-1.04,.0)]:
            saved = presets.restore({"light_u":u, "light_v":v})
            vector = light_vector(saved.light_u, saved.light_v)
            r = math.hypot(u,v)
            z = math.sqrt(max(0, 1-r*r)) if r<=1 else -math.sin((r-1)*math.pi/.7)
            self.assertAlmostEqual(vector[2], z, places=5)
        sphere = self.ui.sphere
        self.assertEqual(sphere.direction_name(), "Upper right")
        sphere.setLightUV(0,0)
        self.assertEqual(sphere.direction_name(), "Front")
        sphere.setLightUV(-1.2,0)
        self.assertIn("Rim", sphere.direction_name())
        sphere.keyPressEvent(QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Right,
                                             QtCore.Qt.KeyboardModifier.NoModifier))
        self.assertAlmostEqual(self.ui._params.light_u, -1.16)
        sphere.resetLight()
        self.assertEqual(sphere.direction_name(), "Upper right")
        self.assertLess(math.dist(light_vector(.999,0),light_vector(1.001,0)), .006)
        self.assertLess(light_vector(-2,0)[0], -.6)

    def test_balanced_looks_and_colored_light(self):
        from kshader.engine.artwork import analyze
        from kshader.engine import presets, lighting
        from kshader.engine.pipeline import RenderParams
        from kshader.engine.direction import light_vector
        from test_regions import fixtures
        w = 32
        pixels = bytearray([135, 180, 220, 255])*w
        art = analyze(pixels, None, w, 1)
        strong = RenderParams(look="Anime", shadow_opacity=.85, highlight_intensity=1.0)
        self.assertLess(art.settings(strong).shadow_opacity, .45)
        self.assertLess(art.settings(strong).highlight_intensity, .4)
        real = art.settings(RenderParams(look="Realistic"))
        self.assertGreater(real.shadow_opacity, .4)
        self.assertGreater(real.highlight_intensity, .22)
        for recipe in presets.LIGHTING_PRESETS:
            results = []
            p = art.settings(presets.restore(recipe))
            for cpu in fixtures():
                normals = cpu.allocate_normal_buffer(w,1)
                for i in range(w):
                    normals[3*i:3*i+3] = [(i-16)/16, .2, .75]
                s = lighting.Lighting.from_params(p,light_vector(p.light_u,p.light_v),w,1,w,False)
                field = bytearray([0,0,0,255])*w
                passes = lighting.shade(cpu,normals,pixels,field,pixels,w,1,s)
                results.append(b"".join(passes))
            if len(results) == 2:
                self.assertLessEqual(max(abs(a-b) for a,b in zip(*results)), 1, recipe["name"])
        self.assertGreater(s.tint[3], .1)
        self.ui.combo_preset.setCurrentText("Neon")
        self.ui._sliders["amount"].setValue(0)
        self.ui._generate()
        for name in ("shadow", "main_light", "highlight"):
            self.assertFalse(any(self.ui._pipeline.layers[name].data[3::4]))

    def test_layer_strength_is_independent(self):
        from kshader.engine import presets
        ui = self.ui
        self.assertTrue(ui.layer_controls.isHidden())
        ui.layer_toggle.click()
        self.assertFalse(ui.layer_controls.isHidden())
        ui.combo_preset.setCurrentText("Neon")
        ui._generate()
        surface = ui._pipeline.scene.surface
        layers = ui._pipeline.layers
        passes = ("shadow", "main_light", "highlight")
        initial = {key: layers[key].data for key in passes}
        for key in passes:
            self.assertTrue(any(initial[key][3::4]))
            slider = ui._sliders[key + "_strength"]
            for percent in (0, 50, 150, 100):
                slider.setValue(percent)
                ui._commit()
                self.assertIs(ui._pipeline.scene.surface, surface)
                expected = bytes(min(255, (a*percent+50)//100) for a in initial[key][3::4])
                self.assertEqual(layers[key].data[3::4], expected)
                for other in passes:
                    if other != key:
                        self.assertEqual(layers[other].data, initial[other])
        ui._sliders["highlight_strength"].setValue(67)
        restored = presets.restore(presets.settings(ui._params))
        self.assertEqual(restored.highlight_strength, .67)
        ui._reset_light()
        self.assertTrue(all(ui._sliders[k+"_strength"].value() == 100 for k in passes))

    def test_empty(self):
        Krita.doc.layer.data = bytes(64*64*4)
        self.ui._generate()
        self.assertIn("visible pixels", self.ui.lbl_backend.text())
        self.assertEqual(len(Krita.doc.root.children), 1)


if __name__ == "__main__":
    unittest.main()
