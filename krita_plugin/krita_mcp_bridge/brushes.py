# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Read brush presets and apply brush settings to a view."""

import re

from krita import Krita, ManagedColor, Preset

SENSORS = {"pressure": "pressure", "declination": "tilt", "ascension": "tilt", "xtilt": "tilt", "ytilt": "tilt"}
_info = {}


def presets():
    return Krita.instance().resources("preset")


def describe(name, resource):
    """Return the engine of a preset and what pen pressure and tilt change in it."""
    if name not in _info:
        xml = Preset(resource).toXML()
        engine = re.search(r'paintopid="([^"]*)"', xml)
        values = dict(re.findall(r'<param[^>]*?name="([^"]*)"[^>]*><!\[CDATA\[(.*?)\]\]></param>', xml, re.S))
        responds = {"pressure": [], "tilt": []}
        for key, sensor in values.items():
            option = key[:-len("Sensor")]
            if not key.endswith("Sensor") or not re.fullmatch(r"\w+", option):
                continue
            # Opacity and flow have no on/off entry of their own. Their curve switch decides.
            enabled = values.get("Pressure" + option)
            if enabled is None and option in ("Opacity", "Flow"):
                enabled = values.get(option + "UseCurve")
            if enabled != "true":
                continue
            for kind in {SENSORS[i] for i in re.findall(r'id="(\w+)"', sensor) if i in SENSORS}:
                responds[kind].append(option)
        _info[name] = {"name": name, "engine": engine.group(1) if engine else "",
                       "responds_to": {k: sorted(v) for k, v in responds.items() if v}}
    return _info[name]


def managed(color):
    """Convert #RRGGBB to a Krita color."""
    result = ManagedColor("RGBA", "U8", "")
    red, green, blue = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    result.setComponents([blue, green, red, 1.0])  # Krita orders 8-bit RGBA as BGRA.
    return result


def hex_of(color):
    if color is None or color.colorModel() != "RGBA":
        return None
    return "#%02X%02X%02X" % tuple(round(max(0.0, min(1.0, v)) * 255) for v in color.componentsOrdered()[:3])


def current(view):
    preset = view.currentBrushPreset()
    name = preset.name() if preset else None
    known = presets().get(name) if name else None
    info = describe(name, known) if known else {"name": name}
    return info | {"size": round(view.brushSize(), 2), "opacity": round(view.paintingOpacity(), 3),
                   "flow": round(view.paintingFlow(), 3), "blend_mode": view.currentBlendingMode(),
                   "rotation": round(view.brushRotation(), 1), "eraser": view.eraserMode(),
                   "foreground": hex_of(view.foregroundColor()), "background": hex_of(view.backgroundColor())}


def snapshot(view):
    return {"preset": view.currentBrushPreset(), "size": view.brushSize(), "opacity": view.paintingOpacity(),
            "flow": view.paintingFlow(), "blend_mode": view.currentBlendingMode(), "rotation": view.brushRotation(),
            "eraser": view.eraserMode(), "color": view.foregroundColor()}


def apply_values(view, values):
    """Apply every brush value except the preset itself."""
    for key, setter in (("size", view.setBrushSize), ("opacity", view.setPaintingOpacity),
                        ("flow", view.setPaintingFlow), ("blend_mode", view.setCurrentBlendingMode),
                        ("rotation", view.setBrushRotation), ("eraser", view.setEraserMode)):
        if key in values:
            setter(values[key])


def restore(view, saved, preset_changed):
    if preset_changed and saved["preset"] is not None:
        view.setCurrentBrushPreset(saved["preset"])
    apply_values(view, saved)
    if saved["color"] is not None:
        view.setForeGroundColor(saved["color"])
