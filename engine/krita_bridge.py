"""libkis integration for Krita layer management, BGRA pixel I/O and corrections."""

from krita import Krita
from ..qt_compat import QtCore


LAYER_GROUP = "KShader Output"
LAYER_HIGHLIGHT = "KShader Highlight"
LAYER_MAIN_LIGHT = "KShader Main Light"
LAYER_SHADOW = "KShader Shadow"
CORRECTIONS = ("Raise", "Lower", "Protect")
TOUCH_UP = "KShader Touch-ups"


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
        "KShader Guides", "KShader Normal Map",
    }

    def walk(node, depth=0):
        for child in reversed(node.childNodes()):
            name = child.name()
            if name in managed:
                continue
            prefix = "  " * depth
            if child.type() in ("paintlayer", "vectorlayer", "grouplayer"):
                result.append((f"{prefix}{name}", child))
            if child.type() == "grouplayer":
                walk(child, depth + 1)

    walk(doc.rootNode(), 0)
    return result


def read_node_bgra(node, width: int, height: int) -> bytearray:
    """Reads node pixels as U8 BGRA bytearray of length width * height * 4."""
    if node is None:
        return bytearray(width * height * 4)

    if node.colorModel() != "RGBA" or node.colorDepth() not in ("U8", "U16"):
        raise ValueError("Use an RGB/Alpha layer with 8 or 16 bit integer channels.")
    if node.type() == "grouplayer":
        def contains_output(group):
            return any(child.name() == LAYER_GROUP or contains_output(child)
                       for child in group.childNodes())

        if contains_output(node):
            raise ValueError("Choose a layer or group that does not contain KShader Output.")
    read = node.pixelData if node.type() == "paintlayer" else node.projectionPixelData
    raw = bytearray(read(0, 0, width, height))
    if node.colorDepth() == "U16":
        raw = raw[1::2]
    if len(raw) != width * height * 4:
        raise ValueError("Could not read the selected layer. Refresh the layer list.")
    return raw


def write_node_bgra(node, bgra_bytes, width: int, height: int):
    """Writes exact BGRA U8 bytes back to a Krita PaintLayer."""
    if node is None:
        return
    if node.colorModel() != "RGBA" or node.colorDepth() not in ("U8", "U16"):
        raise ValueError("Use RGB/Alpha output layers with 8 or 16 bit integer channels.")
    if node.colorDepth() == "U16":
        expanded = bytearray(len(bgra_bytes) * 2)
        expanded[::2] = expanded[1::2] = bgra_bytes
        bgra_bytes = expanded
    ba = QtCore.QByteArray(bytes(bgra_bytes))
    if node.setPixelData(ba, 0, 0, width, height) is False:
        raise ValueError("Could not write the KShader output layers.")


def ensure_kshader_hierarchy(doc, flat_node=None, brush=None):
    """Creates or retrieves the non-destructive KShader Output group and child paint layers."""
    root = doc.rootNode()
    parent = (flat_node.parentNode() if flat_node else None) or root
    # Bind outputs to the source so switching between sibling layers never
    # transfers depth marks or overwrites another painting's lighting.
    children = parent.childNodes()
    outputs = {str(n.uniqueId()): n for n in children
               if n.name() == LAYER_GROUP and n.type() == "grouplayer"}
    if flat_node is None:
        group = next(iter(outputs.values()), None)
    else:
        key = "kshader-output-" + str(flat_node.uniqueId())
        bound = bytes(doc.annotation(key)).decode("ascii", "ignore") if hasattr(doc, "annotation") else ""
        group = outputs.get(bound)
        if group is None and not bound:
            # Older documents have no binding. Adopt an unclaimed adjacent output.
            above = next((b for a, b in zip(children, children[1:]) if a == flat_node), None)
            if above in outputs.values():
                owner = "kshader-source-" + str(above.uniqueId())
                if not hasattr(doc, "annotation") or not bytes(doc.annotation(owner)):
                    group = above

    if group is None:
        group = doc.createGroupLayer(LAYER_GROUP)
        try:
            group.setPassThroughMode(True)
        except Exception:
            pass
        group.setInheritAlpha(True)

        parent.addChildNode(group, flat_node)

    if flat_node is not None and hasattr(doc, "setAnnotation") and str(group.uniqueId()) != bound:
        for label, value in ((key, group), ("kshader-source-" + str(group.uniqueId()), flat_node)):
            doc.setAnnotation(label, "KShader source link",
                              QtCore.QByteArray(str(value.uniqueId()).encode("ascii")))

    existing = {child.name(): child for child in group.childNodes()}

    def paint(name, blend, visible=True):
        if name in existing:
            if existing[name].type() != "paintlayer":
                raise ValueError(f"Rename the non-paint layer named {name}.")
            return existing[name]
        layer = doc.createNode(name, "paintlayer")
        layer.setBlendingMode(blend)
        layer.setVisible(visible)
        layer.setInheritAlpha(True)
        group.addChildNode(layer, None)
        return layer

    layers = {"group": group,
              "shadow": paint(LAYER_SHADOW, "multiply"),
              "main_light": paint(LAYER_MAIN_LIGHT, "soft_light"),
              "highlight": paint(LAYER_HIGHLIGHT, "screen")}
    # Do not touch existing paint, including maps from earlier versions.
    for name in (*CORRECTIONS, "Touch-ups"):
        key = "KShader " + name
        if key in existing:
            layers[name] = existing[key]
        elif name == brush:
            layers[name] = paint(key, "normal", name == "Touch-ups")
    return layers


def read_controls(flat, layers, w, h, merge):
    """Pack visible layer rank, raise, lower and protect into four byte planes."""
    def leaves(group):
        for child in group.childNodes():
            if not child.visible() or child.opacity() == 0 or child.inheritAlpha():
                continue
            if child.type() == "grouplayer":
                yield from leaves(child)
            elif child.type() in ("paintlayer", "vectorlayer"):
                yield child

    nodes = list(leaves(flat)) if flat.type() == "grouplayer" else []
    if len(nodes) < 2 and not any(name in layers for name in CORRECTIONS):
        return None
    control = bytearray(w*h*4)
    if len(nodes) > 1:
        # Krita lists siblings bottom first. Higher layers replace lower ones so hidden pixels
        # never vote for the depth of an opaque layer above them.
        rank = bytearray(w*h)
        for index, node in enumerate(nodes):
            alpha = read_node_bgra(node, w, h)[3::4]
            level = round(32 + 191 * index / (len(nodes)-1))
            merge(rank, alpha, level, node.opacity())
        control[::4] = rank
    for channel, name in enumerate(CORRECTIONS, 1):
        if name in layers:
            control[channel::4] = read_node_bgra(layers[name], w, h)[3::4]
    return control


def selection_mask(doc, w, h):
    selection = doc.selection() if hasattr(doc, "selection") else None
    if selection is None:
        return None
    mask = bytearray(selection.pixelData(0, 0, w, h))
    if len(mask) != w*h:
        raise ValueError("Refresh the selection before shading.")
    return mask


def activate_brush(doc, flat, name):
    """Use the artist's current brush. Only alpha is used for corrections."""
    layers = ensure_kshader_hierarchy(doc, flat, name)
    for key in CORRECTIONS:
        if key in layers:
            layers[key].setVisible(key == name)
    layers["group"].setVisible(True)
    doc.setActiveNode(layers[name])
    action = Krita.instance().action("KritaShape/KisToolBrush")
    if action:
        action.trigger()
    doc.refreshProjection()
    return layers[name]


def finish_brush(doc, flat, layers):
    for name in CORRECTIONS:
        if name in layers:
            layers[name].setVisible(False)
    if doc.activeNode() in [layers[k] for k in CORRECTIONS if k in layers]:
        doc.setActiveNode(flat)
