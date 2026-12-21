"""Lighting recipes and bounded settings for KRA documents and user presets."""

import json
from dataclasses import asdict
from ..qt_compat import QtCore, QtGui
from .direction import clamp_pad, legacy_pad, DEFAULT_U, DEFAULT_V
from .pipeline import RenderParams


def recipe(name, description, direction, palette, powers, threshold, wrap, glint=.82):
    key, shine, shadow = palette
    u, v = direction
    light, specular, shade = powers
    return dict(name=name, description=description, pad_version=2, light_u=u, light_v=v,
                main_light_color=key, highlight_color=shine, shadow_color=shadow,
                main_light_intensity=light, highlight_intensity=specular,
                shadow_opacity=shade, shadow_thresh=threshold, terminator_wrap=wrap,
                highlight_thresh=glint)


# A recipe pairs a palette with a specific light position and fill.
LIGHTING_PRESETS = [
    recipe("Studio", "Warm light from the upper right with neutral violet shadows.",
           (DEFAULT_U, DEFAULT_V), ("#FFF2DC", "#FFF9E6", "#59587D"),
           (.32, .39, .36), .44, .16),
    recipe("Window", "Soft daylight from the left with a cool reflected fill.",
           (-.71, -.29), ("#E4F4FF", "#F3FCFF", "#687398"),
           (.31, .26, .32), .46, .24, .89),
    recipe("Noon", "Overhead sun with short, defined shadows under overlapping shapes.",
           (.08, -.84), ("#FFF0BF", "#FFFBDA", "#4D5987"),
           (.42, .43, .41), .41, .12),
    recipe("Golden hour", "Low amber sunlight from the left with muted plum shadows.",
           (-.86, -.19), ("#FFAE5D", "#FFE3A0", "#683B68"),
           (.58, .48, .43), .40, .19, .77),
    recipe("Moonlight", "Blue light from the upper right and deep indigo shadows.",
           (.74, -.50), ("#80B7FF", "#BDEAFF", "#292D61"),
           (.47, .41, .52), .48, .13, .85),
    recipe("Rose dusk", "Low rose light from the right with a lavender fill.",
           (.88, .12), ("#FF8B97", "#FFD2BF", "#534473"),
           (.52, .39, .43), .42, .23),
    recipe("Rim light", "Warm light from behind the upper left edge.",
           (-.96, -.52), ("#FFA362", "#FFDB96", "#484462"),
           (.45, .88, .41), .35, .22, .78),
    recipe("Neon", "Cyan light from below with violet shadows.",
           (-.54, .72), ("#3DE5EB", "#A4FFFC", "#642B75"),
           (.68, .57, .53), .46, .16, .78),
]


LOOKS = {
    "Auto": "Match shading to your flats. Ink is optional.",
    "Anime": "Crisp two-tone shadows.",
    "Illustration": "Three levels of shade.",
    "Realistic": "Soft, rounded forms.",
}



COLORS = ("main_light_color", "highlight_color", "shadow_color")
LIMITS = {
    "amount": (0, 1.5), "normal_strength": (0, 3), "reach": (.1, 1.5),
    "shadow_strength": (0, 1.5), "main_light_strength": (0, 1.5),
    "highlight_strength": (0, 1.5),
    "light_u": (-1.35, 1.35), "light_v": (-1.35, 1.35),
    "point_x": (0, 1), "point_y": (0, 1), "main_light_intensity": (0, 2),
    "highlight_intensity": (0, 2), "shadow_opacity": (0, 1),
    "shadow_thresh": (0, 1), "highlight_thresh": (0, 1), "terminator_wrap": (0, 1),
}
ANNOTATION = "kshader-settings-v1"


def settings(params):
    data = {k: v for k, v in asdict(params).items() if k in (*LIMITS, *COLORS, "look", "point")}
    return dict(data, pad_version=2)


def restore(data, params=None):
    params = params or RenderParams()
    if not isinstance(data, dict):
        return params
    for key, (lo, hi) in LIMITS.items():
        v = data.get(key)
        if isinstance(v, (float, int)) and lo <= v <= hi:
            setattr(params, key, float(v))
    if "pad_version" not in data and "light_u" in data and "light_v" in data:
        params.light_u, params.light_v = legacy_pad(params.light_u, params.light_v)
    params.light_u, params.light_v = clamp_pad(params.light_u, params.light_v)
    for key in COLORS:
        v = data.get(key)
        if isinstance(v, str) and len(v) == 7 and QtGui.QColor(v).isValid():
            v = QtGui.QColor(v).getRgbF()[:3]
        if isinstance(v, (list, tuple)) and len(v) == 3 and all(
                isinstance(c, (float, int)) and 0 <= c <= 1 for c in v):
            setattr(params, key, tuple(v))
    if isinstance(data.get("look"), str) and data["look"] in LOOKS:
        params.look = data["look"]
    if isinstance(data.get("point"), bool):
        params.point = data["point"]
    return params


def saved_presets():
    try:
        raw = QtCore.QSettings().value("KShader/lighting", "{}")
        values = json.loads(raw)
        if isinstance(values, dict):
            return {k: v for k, v in values.items() if isinstance(v, dict)}
    except (TypeError, ValueError):
        pass
    return {}


def store_presets(values):
    store = QtCore.QSettings()
    store.setValue("KShader/lighting", json.dumps(values))
    store.sync()
    return store.status() == QtCore.QSettings.Status.NoError


def read_document(doc):
    if not doc or not hasattr(doc, "annotation"):
        return {}
    try:
        data = json.loads(bytes(doc.annotation(ANNOTATION)))
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError, RuntimeError):
        return {}


def write_document(doc, params, flat, ink, preset):
    if hasattr(doc, "setAnnotation"):
        data = dict(settings(params), flat=str(flat.uniqueId()),
                    ink=str(ink.uniqueId()) if ink else "", preset=preset)
        raw = json.dumps(data).encode()
        if raw != bytes(doc.annotation(ANNOTATION)):
            doc.setAnnotation(ANNOTATION, "KShader lighting", QtCore.QByteArray(raw))
