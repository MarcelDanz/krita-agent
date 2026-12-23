# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 VVittgenstein (krita-mcp)
# Copyright (C) 2026 the authors of the krita-agent repository
# Modified in the krita-agent repository in December 2026. See NOTICE.md.
"""Request validation against the published tool schemas."""

import math
import re
from pathlib import Path

from .models import METHODS


def check(schema, value, path="params"):
    """Validate the property types and bounds used in the published tool schemas."""
    expected = schema["type"]
    actual = {dict: "object", list: "array", str: "string", bool: "boolean",
              int: "integer", float: "number"}.get(type(value))
    if actual != expected and not (actual == "integer" and expected == "number"):
        raise ValueError(f"{path} must have type {expected}")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                raise ValueError(f"{path}.{key} is required")
        for key, item in value.items():
            if key not in props:
                raise ValueError(f"{path}.{key} is not a recognized field")
            check(props[key], item, f"{path}.{key}")
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", math.inf):
            raise ValueError(f"{path} must hold {schema.get('minItems', 0)} to {schema.get('maxItems')} items")
        for index, item in enumerate(value):
            check(schema["items"], item, f"{path}[{index}]")
    elif isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            raise ValueError(f"{path} must not be empty")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise ValueError(f"{path} must match {schema['pattern']}")
        if "enum" in schema and value not in schema["enum"]:
            raise ValueError(f"{path} must be one of {', '.join(schema['enum'])}")
    elif type(value) in (float, int):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f"{path} must be finite")
        if "minimum" in schema and value < schema["minimum"]:
            raise ValueError(f"{path} must be at least {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValueError(f"{path} must be at most {schema['maximum']}")


def with_defaults(schema, value):
    if schema["type"] == "object":
        props = schema.get("properties", {})
        filled = {key: spec["default"] for key, spec in props.items() if "default" in spec}
        return filled | {key: with_defaults(props[key], item) for key, item in value.items()}
    if schema["type"] == "array":
        return [with_defaults(schema["items"], item) for item in value]
    return value


def validate_params(method: str, params: dict) -> dict:
    """Return a copy with defaults filled in and paths made absolute, or raise ValueError."""
    schema = METHODS[method].schema
    check(schema, params)

    def require(condition, message):
        if not condition:
            raise ValueError(message)

    result = with_defaults(schema, params)
    if "path" in result:
        path = Path(result["path"]).expanduser()
        require(path.is_absolute(), "path must be absolute")
        result["path"] = str(path)
        suffixes = {"document.save": (".kra",), "document.export": (".png", ".jpg", ".jpeg")}.get(method)
        require(suffixes is None or path.suffix.lower() in suffixes, f"path must end with {' or '.join(suffixes or ())}")
    if method == "color.set":
        require(params, "Supply foreground, background or both")
    if method == "brush.set":
        require(params, "Supply at least one brush setting")
    if method == "layer.update":
        require(len(params.keys() - {"name", "return_canvas"}) > 0, "Supply at least one property to change")
    if method in ("layer.create", "layer.import_image"):
        require(result["placement"] not in ("top", "bottom") or "reference_layer" not in params,
                "top and bottom do not take a reference_layer")
        require(result["placement"] != "inside" or "reference_layer" in params, "inside requires a reference_layer")
    if method == "layer.import_image":
        require(("width" in params) == ("height" in params), "Supply width and height together")
        require(not params.get("fit_canvas") or not params.keys() & {"x", "y", "width", "height"},
                "Choose fit_canvas or an explicit position and size")
    if method == "layer.reorder":
        require((params["placement"] in ("above", "below", "inside")) == ("reference_layer" in params),
                "Supply reference_layer for above, below or inside, and only for those")
    return result
