"""Draw a two-layer flat fixture and capture the real Krita composite for each look."""
from pathlib import Path
from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import QColor, QFont, QImage, QPainter, QPainterPath


def portrait(ink=False):
    image = QImage(512, 512, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)
    p.setPen(Qt.NoPen)
    dark = "#292139"
    hair = "#244760"
    skin = "#ffbc8d"
    gold = "#ffd674"

    def oval(color, x, y, w, h):
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(x, y, w, h))

    def path(color, x, y, *segments):
        shape = QPainterPath()
        shape.moveTo(x, y)
        for segment in segments:
            if len(segment) == 2:
                shape.lineTo(*segment)
            else:
                shape.cubicTo(*segment)
        p.fillPath(shape, QColor(color))

    if ink:
        for x in (101, 155):
            path(dark, x-14, 109, (x-10,102,x+7,101,x+12,107),
                 (x+5,106,x-4,105,x-14,109))
            path(dark, x-15, 124, (x-9,110,x+10,113,x+14,122),
                 (x+4,118,x-4,116,x-15,124))
        path("#a84951", 117, 154, (124,158,131,157,139,151), (135,159,123,162,117,154))
        path("#d4775b", 128, 131, (125,141), (131,141), (127,139))
    else:
        oval(hair, 32, 7, 82, 78)
        oval("#ef6051", 60, 40, 47, 52)
        path(hair, 58, 187, (68,149,24,85,84,45), (129,11,208,34,206,107),
             (205,146,191,146,209,183), (148,205), (71,189))
        path("#4b92a1", 23, 256, (37,201,78,209,104,185), (150,185),
             (176,209,218,197,235,256))
        path(skin, 107, 155, (148,155), (153,207), (104,207))
        oval(skin, 55, 113, 33, 34)
        oval(skin, 170, 113, 33, 34)
        path(skin, 70, 112, (67,32,186,28,186,108),
             (186,152,160,167,133,180), (128,182,125,182,120,180),
             (94,168,68,152,70,112))
        for x in (101,155):
            oval("#fff8e9", x-12, 116, 24, 15)
            oval(dark, x-6, 115, 13, 17)
            oval("#ffffff", x+1, 118, 4, 4)
        for x in (76,157):
            oval("#ef8b75", x, 135, 21, 6)
        path(hair, 63, 148, (31,54,100,16,142,39), (200,43,206,106,189,149),
             (179,124,185,112,165,87), (167,94,167,98,173,104),
             (148,99,138,84,129,68), (129,83,113,98,98,103),
             (102,97,105,90,104,84), (87,100,76,98,75,143))
        path("#39718a", 72, 86, (83,49,111,43,126,52), (101,52,90,73,72,86))
        path(gold, 177, 70, (181,82), (192,86), (181,90), (177,103), (173,90),
             (162,86), (173,82))
        oval(gold, 63, 141, 9, 15)
        oval(gold, 185, 141, 9, 15)
        path("#bc3946", 85, 180, (134,196,169,175,178,182),
             (196,208,163,231,112,233), (54,216))
        path("#f96350", 80, 174, (108,194,153,191,174,209),
             (167,228,140,241,109,230), (81,221,61,199,80,174))
        path("#ffb446", 76, 183, (100,208,139,203,169,218), (166,221),
             (131,207,98,211,75,187))
        path("#126074", 71, 202, (108,251), (90,239), (94,256), (51,212))
        path("#126074", 185, 202, (150,251), (168,239), (164,256), (207,212))
    p.end()
    return image


def capture(app, docker, bridge):
    doc = app.createDocument(512, 512, "KShader portrait", "RGBA", "U8", "", 72)
    original = docker.get_active_document
    docker.get_active_document = lambda: doc
    out = Path(__file__).resolve().parents[1] / "dist"
    out.mkdir(exist_ok=True)
    try:
        for name in ("Flats", "Ink"):
            node = doc.createNode(name, "paintlayer")
            doc.rootNode().addChildNode(node, None)
            img = portrait(name == "Ink")
            bridge.write_node_bgra(node, img.constBits().asstring(512*512*4), 512, 512)
        ui = docker.KShaderDocker()
        ui.combo_flat.setCurrentIndex(ui.combo_flat.findText("Flats"))
        ui.combo_line.setCurrentIndex(ui.combo_line.findText("Ink"))
        ui._sliders["amount"].setValue(100)
        sheet = QImage(1440, 436, QImage.Format_ARGB32)
        sheet.fill(QColor("#f4efe7"))
        for i, label in enumerate(("Flats", "Anime", "Illustration", "Realistic")):
            if i:
                ui.combo_look.setCurrentText(label)
                if i == 1:
                    ui._generate()
                while ui._job:
                    docker.QtCore.QCoreApplication.processEvents()
                assert ui._ready and ui._pipeline.scene.region_count >= 6, ui.lbl_backend.text()
                print(label, ui._pipeline.scene.region_count, ui.lbl_backend.toolTip())
            doc.refreshProjection()
            doc.waitForDone()
            data = bytes(doc.pixelData(0, 0, 512, 512))
            tile = QImage(data, 512, 512, QImage.Format_ARGB32)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(i*360+8, 8, 344, 344), tile)
            p.setPen(QColor("#203146"))
            p.setFont(QFont("DejaVu Sans", 15, QFont.Bold))
            p.drawText(i*360, 352, 360, 84, Qt.AlignCenter, label)
            p.end()
        assert sheet.save(str(out / "KShader-looks.png"))
        scene = ui._pipeline.scene
        sheet = QImage(1080, 436, QImage.Format_ARGB32)
        sheet.fill(QColor("#f4efe7"))
        for i, label in enumerate(("Rim light", "Point · left", "Point · right")):
            if i == 0:
                ui._sphere_drag(-1.04, -.46, False)
            else:
                ui.light_type.setCurrentIndex(1)
                ui._sliders["reach"].setValue(56)
                ui.point_pad.x_pos = .30 if i == 1 else .72
                ui.point_pad.y_pos = .49
                ui._point_drag(ui.point_pad.x_pos, ui.point_pad.y_pos)
            ui._commit()
            while ui._job:
                docker.QtCore.QCoreApplication.processEvents()
            assert ui._pipeline.scene.surface is scene.surface
            doc.waitForDone()
            data = bytes(doc.pixelData(0, 0, 512, 512))
            tile = QImage(data,512,512,QImage.Format_ARGB32)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(i*360+8, 8, 344, 344), tile)
            p.setPen(QColor("#203146"))
            p.setFont(QFont("DejaVu Sans", 15, QFont.Bold))
            p.drawText(i*360, 352, 360, 84, Qt.AlignCenter, label)
            p.end()
        assert sheet.save(str(out / "KShader-lights.png"))
        ui.combo_look.setCurrentText("Anime")
        ui._reset_light()
        while ui._job:
            docker.QtCore.QCoreApplication.processEvents()
        recipes = docker.LIGHTING_PRESETS
        sheet = QImage(1200, 700, QImage.Format_ARGB32)
        sheet.fill(QColor("#f4efe7"))
        for i, recipe in enumerate(recipes):
            ui.combo_preset.setCurrentIndex(i+1)
            while ui._job:
                docker.QtCore.QCoreApplication.processEvents()
            assert ui._ready and not ui._params.point
            doc.waitForDone()
            data = bytes(doc.pixelData(0,0,512,512))
            tile = QImage(data,512,512,QImage.Format_ARGB32)
            x, y = (i%4)*300, (i//4)*350
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(x+8,y+8,284,284), tile)
            p.setPen(QColor("#203146"))
            p.setFont(QFont("DejaVu Sans", 14, QFont.Bold))
            p.drawText(x,y+292,300,58,Qt.AlignCenter,recipe["name"])
            p.end()
            if i == 3:
                ui.layer_toggle.click()
                panel = ui.widget().widget()
                panel.setFixedSize(300, max(510, panel.heightForWidth(300)))
                panel.layout().activate()
                assert panel.grab().save(str(out / "KShader-dock.png"))
        assert sheet.save(str(out / "KShader-presets.png"))
        ui._layers_map.clear()
        ui.deleteLater()
    finally:
        docker.get_active_document = original
        doc.close()
        del doc
