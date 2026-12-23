# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""Tool names, descriptions and argument schemas, shared by MCP discovery and validation."""

from dataclasses import dataclass


def obj(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def about(schema, description):
    return schema | {"description": description}


STRING = {"type": "string"}
NAME = STRING | {"minLength": 1}
PATH = about(NAME, "Absolute path. ~ is expanded.")
INT = {"type": "integer", "minimum": -1000000, "maximum": 1000000}
POS = INT | {"minimum": 1}
SIDE = POS | {"maximum": 10000}
NUMBER = {"type": "number"}
UNIT = NUMBER | {"minimum": 0, "maximum": 1}
BOOL = {"type": "boolean"}
FALSE = BOOL | {"default": False}
TRUE = BOOL | {"default": True}
RGB = STRING | {"pattern": "^#[0-9A-Fa-f]{6}$"}
RECT = obj({"x": INT, "y": INT, "width": POS, "height": POS}, ("x", "y", "width", "height"))
LAYER = about(NAME, "Layer name, or its id from layer_list.")
BLEND = choice("normal", "multiply", "screen", "overlay", "darken", "lighten", "dodge", "burn", "add", "subtract",
               "soft_light", "hard_light", "color", "hue", "saturation", "luminize", "diff", "behind", "erase")
LAYER_BLEND = choice(*(mode for mode in BLEND["enum"] if mode != "behind"))
RETURN_CANVAS = {"return_canvas": about(FALSE, "Also return an image of the canvas after the change.")}
BRUSH = {
    "preset_name": about(NAME, "Exact name from list_presets."),
    "size": about(NUMBER | {"minimum": 0.5, "maximum": 2000}, "Diameter in canvas pixels at full pressure."),
    "opacity": UNIT,
    "flow": UNIT,
    "blend_mode": BLEND,
    "rotation": about(NUMBER | {"minimum": 0, "maximum": 360}, "Brush tip rotation in degrees."),
    "eraser": BOOL,
}
TILT = NUMBER | {"minimum": -60, "maximum": 60, "default": 0}
POINT = obj({"x": NUMBER, "y": NUMBER, "pressure": UNIT | {"default": 0.7}, "x_tilt": TILT, "y_tilt": TILT}, ("x", "y"))
TAPER = NUMBER | {"minimum": 0, "maximum": 0.49, "default": 0}
PLACEMENT = {
    "placement": choice("above", "below", "top", "bottom", "inside") | {"default": "above"},
    "reference_layer": about(NAME, "Layer that above, below or inside refers to. Defaults to the active layer."),
}


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict


def tool(name, description, fields=None, required=()):
    return Tool("krita_" + name, description, obj(fields or {}, required))


METHODS = {
    "agent.ping": tool("ping", "Check that Krita is reachable and read its version and open document."),
    "document.create": tool("doc_create",
                            "Create an sRGB document with one filled layer named Background and show it in Krita.",
                            RETURN_CANVAS | {"width": SIDE, "height": SIDE, "name": NAME | {"default": "Untitled"},
                                             "resolution_ppi": NUMBER | {"minimum": 1, "maximum": 2400, "default": 300},
                                             "fill_color": STRING | {"pattern": "^(transparent|#[0-9A-Fa-f]{6})$",
                                                                     "default": "#FFFFFF"}}, ("width", "height")),
    "document.open": tool("doc_open", "Open a KRA, PNG, JPEG or other image file that Krita supports.",
                          RETURN_CANVAS | {"path": PATH}, ("path",)),
    "document.save": tool("doc_save", "Save the document with its layers as a .kra file. Omit path to save it again "
                                      "where it was saved before.",
                          {"path": PATH, "overwrite": about(FALSE, "Allow replacing a different existing file.")}),
    "document.export": tool("export", "Export the visible canvas, one layer or a region to .png or .jpg. "
                                      "The document itself stays unchanged.",
                            {"path": PATH, "layer_name": LAYER, "crop_rect": RECT,
                             "overwrite": about(FALSE, "Allow replacing an existing file.")}, ("path",)),
    "document.close": tool("doc_close", "Close the active document. Fails when it has unsaved changes unless force is true.",
                           {"force": about(FALSE, "Discard unsaved changes.")}),
    "document.info": tool("doc_info", "Read the size, file, layers and current brush of the active document."),
    "canvas.observe": tool("observe_canvas",
                           "See the canvas or one layer. The reply gives origin and scale: canvas x = origin_x + image x / "
                           "scale. Large canvases are reduced, so use crop_rect to inspect detail.",
                           {"crop_rect": RECT, "layer_name": LAYER,
                            "max_size": about(INT | {"minimum": 64, "maximum": 2048, "default": 1024},
                                              "Longest side of the returned image."),
                            "view_scale": about(INT | {"minimum": 1, "maximum": 16},
                                                "Enlarge a small region this many times, within max_size."),
                            "show_grid": about(FALSE, "Draw labelled grid lines on the returned image only."),
                            "grid_step_px": INT | {"minimum": 10, "maximum": 5000, "default": 100}}),
    "color.set": tool("set_color", "Set the foreground color used for painting, the background color, or both.",
                      {"foreground": RGB, "background": RGB}),
    "color.sample": tool("sample_color", "Read the color at a point, averaged over a circle when radius is above 0.",
                         {"x": INT, "y": INT, "layer_name": LAYER,
                          "radius": INT | {"minimum": 0, "maximum": 64, "default": 0},
                          "set_foreground": FALSE}, ("x", "y")),
    "brush.list_presets": tool("list_presets",
                               "Search the installed brushes by name. responds_to lists what pressure and tilt change. "
                               "The colorsmudge engine blends with paint already on the layer.",
                               {"query": about(STRING, "Text in the name, such as bristle, wet, ink or pencil."),
                                "limit": POS | {"maximum": 500, "default": 50}}),
    "brush.get": tool("get_brush", "Read the current brush, its settings and the current colors."),
    "brush.set": tool("set_brush", "Choose the brush for the following strokes. Selecting a preset resets its settings "
                                   "before the other values apply.", BRUSH),
    "brush.preview": tool("brush_preview",
                          "Try a brush without touching the artwork. Paints light, medium, heavy and tapering strokes "
                          "across a color band in a temporary document and returns the image. The brush is restored.",
                          BRUSH | {"color": RGB}),
    "layer.list": tool("layer_list", "List the layers from top to bottom."),
    "layer.create": tool("layer_create", "Create a uniquely named paint or group layer and make it active.",
                         PLACEMENT | {"name": NAME, "layer_type": choice("paint", "group") | {"default": "paint"},
                                      "opacity": UNIT | {"default": 1}, "blend_mode": LAYER_BLEND,
                                      "alpha_locked": FALSE, "inherit_alpha": FALSE}, ("name",)),
    "layer.select": tool("layer_select", "Make a layer active, so that strokes go to it.", {"name": LAYER}, ("name",)),
    "layer.update": tool("layer_update",
                         "Change layer properties. alpha_locked keeps paint inside existing pixels and inherit_alpha clips "
                         "to the layers below. Undo reverts blend_mode only.",
                         RETURN_CANVAS | {"name": LAYER, "new_name": NAME, "opacity": UNIT, "blend_mode": LAYER_BLEND,
                                          "visible": BOOL, "locked": BOOL, "alpha_locked": BOOL, "inherit_alpha": BOOL},
                         ("name",)),
    "layer.reorder": tool("layer_reorder", "Move a layer. Undoing the move takes two or more undo steps.",
                          RETURN_CANVAS | {"name": LAYER, "reference_layer": NAME,
                                           "placement": choice("up", "down", "top", "bottom", "above", "below", "inside")},
                          ("name", "placement")),
    "layer.delete": tool("layer_delete", "Delete a layer. The last paint layer cannot be deleted.",
                         RETURN_CANVAS | {"name": LAYER}, ("name",)),
    "layer.import_image": tool("layer_import_image", "Place an image file on a new layer, such as a reference.",
                               RETURN_CANVAS | PLACEMENT | {"path": PATH, "name": NAME, "opacity": UNIT | {"default": 1},
                                                            "x": INT | {"default": 0}, "y": INT | {"default": 0},
                                                            "width": SIDE, "height": SIDE,
                                                            "fit_canvas": about(FALSE, "Scale to fit and center the image.")},
                               ("path", "name")),
    "layer.duplicate": tool("layer_duplicate", "Copy a layer directly above itself and make the copy active.",
                            {"name": LAYER, "new_name": NAME}, ("name",)),
    "layer.merge_down": tool("layer_merge_down", "Merge a layer into the paint layer directly below it.",
                             RETURN_CANVAS | {"name": LAYER}, ("name",)),
    "history.undo": tool("undo", "Undo the latest changes. One stroke is one step.",
                         RETURN_CANVAS | {"steps": POS | {"maximum": 100, "default": 1}}),
    "history.redo": tool("redo", "Redo changes that were undone.",
                         RETURN_CANVAS | {"steps": POS | {"maximum": 100, "default": 1}}),
    "input.stroke": tool("stroke",
                         "Paint one continuous brush stroke through points in canvas pixels. Vary pressure along the points "
                         "for lively marks. Brush values and color given here apply to this stroke only. painted is false "
                         "when nothing changed.",
                         RETURN_CANVAS | BRUSH | {
                             "points": {"type": "array", "items": POINT, "minItems": 1, "maxItems": 2000},
                             "color": RGB, "target_layer": LAYER,
                             "smooth": about(TRUE, "Pass a smooth curve through the points instead of straight lines."),
                             "taper_start": about(TAPER, "Share of the stroke that fades in."),
                             "taper_end": about(TAPER, "Share of the stroke that fades out.")}, ("points",)),
}
TOOLS = {spec.name: (method, spec) for method, spec in METHODS.items()}

INSTRUCTIONS = """These tools paint in the user's open Krita window with a simulated pen and Krita's own brushes.

Workflow: krita_ping, create or open a document, find brushes with krita_list_presets, try them with krita_brush_preview, select one with krita_set_brush, paint, and look with krita_observe_canvas every few strokes. Save with krita_doc_save.

Painting well: work from large to small brushes and from blocked-in shapes to detail. Follow the form with curved strokes, overlap them, and vary pressure, size and color. Keep sketch, main forms and details on separate layers.

Brushes: dry bristles (g) Dry Bristles) give visible hair marks. Colorsmudge brushes (names starting with i) and k)) mix only with paint on the same layer, so blend on the layer that holds the paint. Pressure matters: many brushes do little below 0.3, and blenders need about 0.6 to 1. Tilt affects only brushes that list it.

The user should not use the mouse in Krita during a stroke. If painted is false, check the layer, the selection, the pressure and the brush."""
