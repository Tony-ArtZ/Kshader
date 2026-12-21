"""Run with kritarunner -s krita_smoke -f run and tests on PYTHONPATH."""
import sys
import time
from pathlib import Path
from krita import Krita


def run(*args):
    import traceback
    try:
        verify("U8")
        verify("U16")
    except Exception:
        traceback.print_exc()
        raise
    finally:
        sys.stdout.flush()
        sys.stderr.flush()


def wait_for_render(ui, docker):
    """Both large native frames and Python-only renders finish asynchronously."""
    deadline = time.monotonic() + (120 if ui._pipeline.cpu.is_native else 600)
    while ui._job:
        if time.monotonic() > deadline:
            raise TimeoutError("Timed out while shading artwork")
        docker.QtCore.QCoreApplication.processEvents()
        time.sleep(.005)
    assert ui._ready, ui.lbl_backend.text()


def verify(depth):
    import importlib
    project = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project.parent))
    docker = importlib.import_module(project.name + ".docker")
    bridge = importlib.import_module(project.name + ".engine.krita_bridge")

    app = Krita.instance()
    doc = app.createDocument(128, 128, "Shading test", "RGBA", depth, "", 72)
    original = docker.get_active_document
    docker.get_active_document = lambda: doc
    try:
        source = doc.createNode("Flats", "paintlayer")
        doc.rootNode().addChildNode(source, None)
        pixels = bytearray(c for y in range(128) for x in range(128)
                           for c in (90, 122, 221, 255 if (x-64)**2+(y-64)**2 < 50**2 else 0))
        bridge.write_node_bgra(source, pixels, 128, 128)
        doc.refreshProjection()
        doc.waitForDone()
        before = bytes(doc.pixelData(0, 0, 128, 128))
        ui = docker.KShaderDocker()
        ui.combo_flat.setCurrentIndex(ui.combo_flat.findText("Flats"))
        ui._generate()
        wait_for_render(ui, docker)
        layers = bridge.ensure_kshader_hierarchy(doc, source)
        for look in ("Auto", "Anime", "Illustration", "Realistic"):
            ui.combo_look.setCurrentText(look)
            wait_for_render(ui, docker)
            doc.waitForDone()
            shadow = bridge.read_node_bgra(layers["shadow"], 128, 128)
            assert any(shadow[3::4]) and not shadow[3], look
            print(look, ui.lbl_backend.toolTip(), sum(shadow[3::4]))
            after = bytes(doc.pixelData(0, 0, 128, 128))
            assert before != after, "Lighting passes did not affect the canvas"
        ui.compare.pressed.emit()
        doc.waitForDone()
        assert bytes(doc.pixelData(0, 0, 128, 128)) == before
        ui.compare.released.emit()
        doc.waitForDone()
        assert bytes(doc.pixelData(0, 0, 128, 128)) == after
        assert bridge.read_node_bgra(source, 128, 128) == pixels
        ui._layers_map.clear()
        ui.deleteLater()
        del layers, source, ui
        print(depth, "Krita smoke test passed")
        if depth == "U8":
            workflow(app, docker, bridge)
    finally:
        docker.get_active_document = original
        QtCore = docker.QtCore
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        doc.close()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        QtCore.QCoreApplication.processEvents()


def workflow(app, docker, bridge):
    from krita import Selection
    doc = app.createDocument(96, 96, "Stack", "RGBA", "U8", "", 72)
    original = docker.get_active_document
    docker.get_active_document = lambda: doc
    try:
        group = doc.createGroupLayer("Clothing")
        doc.rootNode().addChildNode(group, None)
        for index in range(2):
            layer = doc.createNode(f"Flat {index}", "paintlayer")
            group.addChildNode(layer, None)
            raw = bytearray([50, 90, 210, 255])*96**2
            if index:
                raw[3:96*48*4:4] = bytes(96*48)
            bridge.write_node_bgra(layer, raw, 96, 96)
        doc.refreshProjection()
        doc.waitForDone()
        ui = docker.KShaderDocker()
        ui.combo_flat.setCurrentIndex(ui.combo_flat.findText("Clothing"))
        ui._generate()
        wait_for_render(ui, docker)
        scene = ui._pipeline.scene
        assert scene.region_count == 2, scene.region_count
        assert scene.surface.field[0] < scene.surface.field[-4]
        ui._brush("Lower")
        correction = bridge.ensure_kshader_hierarchy(doc, group)["Lower"]
        marks = bytearray(96*96*4)
        marks[-5] = 255
        bridge.write_node_bgra(correction, marks, 96, 96)
        ui._generate()
        wait_for_render(ui, docker)
        assert ui._pipeline.scene.surface.field[-4] < 10
        assert not correction.visible()
        ui._brush("Touch-ups")
        line = bridge.ensure_kshader_hierarchy(doc, group)["Touch-ups"]
        bridge.write_node_bgra(line, marks, 96, 96)
        selection = Selection()
        selection.select(0, 0, 48, 96, 255)
        doc.setSelection(selection)
        ui._generate()
        ui.light_type.setCurrentIndex(1)
        ui._point_drag(.2,.5)
        ui.layer_toggle.click()
        ui._sliders["shadow_strength"].setValue(65)
        ui._sliders["main_light_strength"].setValue(120)
        ui._sliders["highlight_strength"].setValue(0)
        ui._commit()
        wait_for_render(ui, docker)
        doc.waitForDone()
        assert ui._ready, ui.lbl_backend.text()
        assert bridge.read_node_bgra(line, 96, 96) == marks
        output = ui._pipeline.layers
        for key in ("shadow", "main_light", "highlight"):
            buf = bridge.read_node_bgra(output[key], 96, 96)
            assert not any(buf[4*65+3::4*96])
        assert not any(bridge.read_node_bgra(output["highlight"], 96, 96)[3::4])
        assert docker.presets.read_document(doc)["point"]
        previous = docker.presets.saved_presets()
        try:
            values = dict(previous, Test=docker.presets.settings(ui._params))
            assert docker.presets.store_presets(values)
            assert docker.presets.saved_presets()["Test"]["point"]
        finally:
            docker.presets.store_presets(previous)
        # Verify the annotation and source associations survive a real KRA round trip.
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            path = str(Path(folder) / "relight.kra")
            assert doc.saveAs(path)
            doc.waitForDone()
            opened = app.openDocument(path)
            try:
                opened.waitForDone()
                docker.get_active_document = lambda: opened
                restored = docker.KShaderDocker()
                assert restored._sliders["shadow_strength"].value() == 65
                assert restored._sliders["main_light_strength"].value() == 120
                assert restored._sliders["highlight_strength"].value() == 0
                assert restored._params.point and restored._params.point_x == .2
                assert restored.combo_flat.currentText().strip() == "Clothing"
                restored._generate()
                wait_for_render(restored, docker)
                assert len([n for n in opened.rootNode().childNodes()
                            if n.name() == bridge.LAYER_GROUP]) == 1
                assert bridge.read_node_bgra(restored._pipeline.layers["Touch-ups"], 96, 96) == marks
                restored.deleteLater()
            finally:
                docker.get_active_document = lambda: doc
                opened.close()
        print("PASS: layer order, edits, selection, point, settings and KRA reopen")
        ui.deleteLater()
    finally:
        docker.get_active_document = original
        doc.close()
