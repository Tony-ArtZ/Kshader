"""libkis integration for Krita layer management, BGRA pixel I/O, and guide brush presets."""

from krita import Krita, ManagedColor
from ..qt_compat import Format_RGBA8888, QtCore, QtGui


LAYER_GROUP = "KShader Output"
LAYER_HIGHLIGHT = "KShader Highlight"
LAYER_MAIN_LIGHT = "KShader Main Light"
LAYER_SHADOW = "KShader Shadow"
LAYER_GUIDES = "KShader Guides"
LAYER_NORMAL = "KShader Normal Map"


def get_active_document():
    return Krita.instance().activeDocument()


def list_paint_layers(doc):
    """Returns a flat list of (display_label, node) for paint/vector/group layers in document order."""
    if doc is None:
        return []
    result = []
    managed = {
        LAYER_GROUP,
        LAYER_HIGHLIGHT,
        LAYER_MAIN_LIGHT,
        LAYER_SHADOW,
        LAYER_GUIDES,
        LAYER_NORMAL,
    }

    def walk(node, depth=0):
        for child in reversed(node.childNodes()):
            name = child.name()
            if name in managed:
                continue
            prefix = "  " * depth
            result.append((f"{prefix}{name}", child))
            if child.childNodes():
                walk(child, depth + 1)

    walk(doc.rootNode(), 0)
    return result


def read_node_bgra(node, width: int, height: int) -> bytearray:
    """Reads node pixels as U8 BGRA bytearray of length width * height * 4."""
    if node is None:
        return bytearray(width * height * 4)

    ba = node.pixelData(0, 0, width, height)
    raw = bytearray(bytes(ba))
    expected = width * height * 4

    if len(raw) == expected:
        return raw

    # Handle 16-bit integer documents gracefully by downsampling little-endian U16 -> U8
    if len(raw) == expected * 2:
        out = bytearray(expected)
        out[:] = raw[1::2]
        return out

    # Fallback: composite via projection QImage if node color space differs
    img = node.projectionPixelData(0, 0, width, height)
    proj = bytearray(bytes(img))
    if len(proj) == expected:
        return proj
    return bytearray(expected)


def write_node_bgra(node, bgra_bytes, width: int, height: int):
    """Writes exact BGRA U8 bytes back to a Krita PaintLayer."""
    if node is None:
        return
    ba = QtCore.QByteArray(bytes(bgra_bytes))
    node.setPixelData(ba, 0, 0, width, height)


def ensure_kshader_hierarchy(doc, flat_node=None):
    """Creates or retrieves the non-destructive KShader Output group and child paint layers."""
    root = doc.rootNode()
    group = None
    for child in root.childNodes():
        if child.name() == LAYER_GROUP and child.type() == "grouplayer":
            group = child
            break

    if group is None:
        group = doc.createGroupLayer(LAYER_GROUP)
        try:
            group.setPassThroughMode(True)
        except Exception:
            pass
        group.setInheritAlpha(True)

        parent = (
            flat_node.parentNode() if (flat_node and flat_node.parentNode()) else root
        )
        parent.addChildNode(group, flat_node)

    def get_or_create_paint(
        name: str, blend: str, opacity_pct: int, visible: bool, inherit_alpha: bool
    ):
        for ch in group.childNodes():
            if ch.name() == name:
                return ch
        layer = doc.createNode(name, "paintlayer")
        layer.setBlendingMode(blend)
        layer.setOpacity(int(round((opacity_pct / 100.0) * 255)))
        layer.setVisible(visible)
        layer.setInheritAlpha(inherit_alpha)
        group.addChildNode(layer, None)
        return layer

    # Bottom-to-top inside group: Normal Map -> Guides -> Shadow -> Main Light -> Highlight
    normal_layer = get_or_create_paint(LAYER_NORMAL, "normal", 100, False, True)
    guides_layer = get_or_create_paint(LAYER_GUIDES, "normal", 100, True, True)
    shadow_layer = get_or_create_paint(LAYER_SHADOW, "multiply", 100, True, True)
    main_light_layer = get_or_create_paint(
        LAYER_MAIN_LIGHT, "soft_light", 100, True, True
    )
    high_layer = get_or_create_paint(LAYER_HIGHLIGHT, "screen", 100, True, True)

    return {
        "group": group,
        "highlight": high_layer,
        "main_light": main_light_layer,
        "shadow": shadow_layer,
        "guides": guides_layer,
        "normal": normal_layer,
    }


def activate_guide_brush(doc, flat_node, hex_color: str):
    """Selects KShader Guides layer, sets foreground color, and activates a crisp hard round brush."""
    if doc is None:
        return
    layers = ensure_kshader_hierarchy(doc, flat_node)
    guides = layers["guides"]
    guides.setVisible(True)
    doc.setActiveNode(guides)

    app = Krita.instance()
    win = app.activeWindow()
    if win is None or win.activeView() is None:
        return
    view = win.activeView()

    qc = QtGui.QColor(hex_color)
    mc = None
    if hasattr(ManagedColor, "fromQColor"):
        try:
            mc = ManagedColor.fromQColor(qc)
        except Exception:
            mc = None
    if mc is None:
        mc = ManagedColor("RGBA", "U8", "")
        # ManagedColor RGBA U8 components order is [B, G, R, A] in [0.0..1.0]
        mc.setComponents([qc.blueF(), qc.greenF(), qc.redF(), 1.0])
    view.setForeGroundColor(mc)

    presets = app.resources("preset")
    preferred = (
        "Basic-1",
        "b)_Basic-1",
        "Ink-1_Precision",
        "Basic_tip_default",
        "Basic",
    )
    chosen = None
    for key in preferred:
        if key in presets:
            chosen = presets[key]
            break
    if chosen is None:
        for name, res in presets.items():
            if "basic" in name.lower() or "ink" in name.lower():
                chosen = res
                break
    if chosen is not None:
        view.setCurrentBrushPreset(chosen)

    brush_action = app.action("KritaShape/KisToolBrush")
    if brush_action is not None:
        brush_action.trigger()


def export_normal_png(doc, normal_layer, file_path: str) -> bool:
    """Exports KShader Normal Map layer to an 8-bit RGB PNG file."""
    if doc is None or normal_layer is None:
        return False
    w, h = doc.width(), doc.height()
    bgra = read_node_bgra(normal_layer, w, h)
    # Convert BGRA -> RGBA8888 for QImage
    rgba = bytearray(len(bgra))
    rgba[0::4] = bgra[2::4]  # R
    rgba[1::4] = bgra[1::4]  # G
    rgba[2::4] = bgra[0::4]  # B
    rgba[3::4] = b"\xff" * (w * h)
    img = QtGui.QImage(bytes(rgba), w, h, w * 4, Format_RGBA8888)
    return img.save(file_path, "PNG")


def bake_and_clean_guides(doc):
    """Hides KShader Guides and KShader Normal Map for clean final export."""
    if doc is None:
        return
    layers = ensure_kshader_hierarchy(doc)
    layers["guides"].setVisible(False)
    layers["normal"].setVisible(False)
    doc.refreshProjection()
