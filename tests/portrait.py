"""Capture README examples in Krita from a local two-layer illustration.

Set KSHADER_EXAMPLE_KRA to the source document. Only the visible Color and
Line-art inputs are used. All rendering takes place in a temporary document.
"""

import importlib
import math
import os
from pathlib import Path
import sys

from krita import Krita
from krita_smoke import wait_for_render

PROJECT = Path(__file__).resolve().parents[1]
OUT = PROJECT / "dist" / "examples"
sys.path.insert(0, str(PROJECT.parent))
docker = importlib.import_module(PROJECT.name + ".docker")
bridge = importlib.import_module(PROJECT.name + ".engine.krita_bridge")
QtGui, QtCore = docker.QtGui, docker.QtCore
QImage, QPainter = QtGui.QImage, QtGui.QPainter
ARGB = QImage.Format.Format_ARGB32
SMOOTH = QtCore.Qt.TransformationMode.SmoothTransformation


def copy_artwork(app, path):
    source = app.openDocument(str(path))
    if source is None:
        raise ValueError(f"Could not open {path}")
    try:
        source.waitForDone()
        w, h = source.width(), source.height()
        nodes = {n.name(): n for n in source.rootNode().childNodes()}
        inputs = {name: bridge.read_node_bgra(nodes[name], w, h)
                  for name in ("Color", "Line-art")}
    finally:
        source.close()
    doc = app.createDocument(w, h, "Lighting comparison", "RGBA", "U8", "", 300)
    for name, pixels in inputs.items():
        layer = doc.createNode(name, "paintlayer")
        doc.rootNode().addChildNode(layer, None)
        bridge.write_node_bgra(layer, pixels, w, h)
    doc.refreshProjection()
    doc.waitForDone()
    return doc


def frame(doc, ui=None):
    if ui is not None:
        wait_for_render(ui, docker)
        print(ui.combo_look.currentText(), ui.combo_preset.currentText(),
              ui.lbl_backend.toolTip(), flush=True)
    doc.refreshProjection()
    doc.waitForDone()
    w, h = doc.width(), doc.height()
    data = bytes(doc.pixelData(0, 0, w, h))
    return QImage(data, w, h, ARGB).copy()


def save(image, name):
    if not image.save(str(OUT / name)):
        raise OSError(name)


def crop(tile, width, detail=False):
    # Crop only the presentation. All lighting is calculated on the original canvas.
    w, h = tile.width(), tile.height()
    if detail:
        box = QtCore.QRect(round(.166*w), round(.067*h), round(.668*w), round(.54*h))
    else:
        box = QtCore.QRect(round(.06*w), round(.06*h), round(.88*w), round(.88*h))
    return tile.copy(box).scaledToWidth(width, SMOOTH)


def sheet(tiles, columns, size, name, detail=False):
    """Use identical framing for every lighting choice in a comparison."""
    gap, caption = 12, 64
    tiles = [(title, crop(tile, size, detail)) for title, tile in tiles]
    height = tiles[0][1].height()
    rows = math.ceil(len(tiles)/columns)
    result = QImage(columns*(size+gap)+gap, rows*(height+caption+gap)+gap, ARGB)
    result.fill(QtGui.QColor("#e8edf2"))
    painter = QPainter(result)
    font = QtGui.QFont("DejaVu Sans")
    font.setPixelSize(26)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QtGui.QColor("#19314b"))
    for index, (title, tile) in enumerate(tiles):
        x = gap + index%columns*(size+gap)
        y = gap + index//columns*(height+caption+gap)
        painter.fillRect(x, y, size, height+caption, QtGui.QColor("#ffffff"))
        painter.drawImage(x, y, tile)
        painter.drawText(QtCore.QRect(x, y+height, size, caption),
                         QtCore.Qt.AlignmentFlag.AlignCenter, title)
    painter.end()
    save(result, name)


def dock_view(ui, image):
    panel = ui.widget().widget()
    panel.setFixedSize(310, panel.heightForWidth(310))
    panel.layout().activate()
    dock = panel.grab()
    art = crop(image, dock.height())
    result = QImage(art.width()+dock.width(), dock.height(), ARGB)
    result.fill(QtGui.QColor("#ffffff"))
    painter = QPainter(result)
    painter.drawImage(0, 0, art)
    painter.drawPixmap(art.width(), 0, dock)
    painter.end()
    return result


def sweep(doc, ui):
    """Optionally export a loop of full renders with the actual light control."""
    (OUT / "sweep").mkdir(exist_ok=True)
    ui._reset_light()
    ui.combo_look.setCurrentText("Realistic")
    ui.layer_toggle.setChecked(False)
    wait_for_render(ui, docker)
    for i in range(60):
        angle = 2*math.pi*i/60
        ui.sphere.setLightUV(.75*math.cos(angle), -.38+.22*math.sin(angle))
        ui._commit()
        tile = frame(doc, ui)
        save(dock_view(ui, tile), f"sweep/{i:02d}.png")


def capture(doc, ui):
    ui.combo_flat.setCurrentIndex(ui.combo_flat.findText("Color"))
    ui.combo_line.setCurrentIndex(ui.combo_line.findText("Line-art"))
    ink, flat = ui._selected_nodes()
    assert flat.name() == "Color" and ink.name() == "Line-art"
    tiles = [("Original", frame(doc))]
    ui.combo_preset.setCurrentText("Window")
    ui._sliders["normal_strength"].setValue(85)
    for index, look in enumerate(("Anime", "Illustration", "Realistic"), 1):
        ui.combo_look.setCurrentText(look)
        if index == 1:
            ui._generate()
        tile = frame(doc, ui)
        assert tile != tiles[0][1]
        save(crop(tile, 1280),
             f"example-{index}.png")
        tiles.append((look, tile))
    sheet(tiles, 4, 480, "KShader-looks.png")

    # Reuse one surface so the light placement is the only variable.
    surface = ui._pipeline.scene.surface
    ui.combo_preset.setCurrentText("Rim light")
    ui._commit()
    tiles = [("Rim light", frame(doc, ui))]
    ui.combo_preset.setCurrentText("Golden hour")
    ui.light_type.setCurrentIndex(1)
    ui._sliders["reach"].setValue(52)
    for title, x in (("Point · left", .24), ("Point · right", .76)):
        ui.point_pad.x_pos, ui.point_pad.y_pos = x, .32
        ui._point_drag(x, .32)
        ui._commit()
        tiles.append((title, frame(doc, ui)))
        assert ui._pipeline.scene.surface is surface
    sheet(tiles, 3, 560, "KShader-lights.png", detail=True)

    ui._sliders["highlight_strength"].setValue(40)
    ui._commit()
    tile = frame(doc, ui)
    ui.layer_toggle.setChecked(True)
    save(dock_view(ui, tile), "KShader-dock.png")

    ui.combo_look.setCurrentText("Anime")
    ui._reset_light()
    tiles = []
    for i, recipe in enumerate(docker.LIGHTING_PRESETS, 1):
        ui.combo_preset.setCurrentIndex(i)
        tiles.append((recipe["name"], frame(doc, ui)))
    sheet(tiles, 4, 440, "KShader-presets.png", detail=True)
    if os.environ.get("KSHADER_DEMO_FRAMES"):
        sweep(doc, ui)


def run(*args):
    app = Krita.instance()
    OUT.mkdir(parents=True, exist_ok=True)
    doc = copy_artwork(app, Path(os.environ["KSHADER_EXAMPLE_KRA"]))
    original = docker.get_active_document
    docker.get_active_document = lambda: doc
    try:
        ui = docker.KShaderDocker()
        capture(doc, ui)
        ui.deleteLater()
        print("Saved examples to", OUT, flush=True)
    finally:
        docker.get_active_document = original
        doc.close()
