# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 the authors of the krita-agent repository
"""Read, scale and encode canvas images."""

import base64

from PyQt5.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QPainter

from .errors import require


def is_rgba8(item):
    return (item.colorModel(), item.colorDepth()) == ("RGBA", "U8")


def rect_of(value):
    return QRect(value["x"], value["y"], value["width"], value["height"])


def clip(doc, crop):
    full = QRect(0, 0, doc.width(), doc.height())
    rect = rect_of(crop).intersected(full) if crop else full
    require(not rect.isEmpty(), "The region is outside the canvas")
    return rect


def read(doc, rect, layer=None):
    """Return the merged canvas or one layer as a QImage."""
    if layer is None:
        image = doc.projection(rect.x(), rect.y(), rect.width(), rect.height())
        require(not image.isNull(), "Krita returned no canvas image")
        return image.convertToFormat(QImage.Format_ARGB32)
    require(is_rgba8(layer), "Reading single layers needs an 8-bit RGBA document")
    data = bytes(layer.projectionPixelData(rect.x(), rect.y(), rect.width(), rect.height()))
    require(len(data) == rect.width() * rect.height() * 4, "Krita returned no pixels for this layer")
    # Krita stores 8-bit RGBA as BGRA, which is the memory layout of ARGB32 on little-endian machines.
    return QImage(data, rect.width(), rect.height(), rect.width() * 4, QImage.Format_ARGB32).copy()


def pixel_bytes(image):
    image = image.convertToFormat(QImage.Format_ARGB32)
    bits = image.constBits()
    bits.setsize(image.byteCount())
    return bytes(bits)


def encode(image):
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.WriteOnly)
    require(image.save(buffer, "PNG"), "The canvas image could not be encoded")
    return {"mimeType": "image/png", "base64": base64.b64encode(bytes(data)).decode("ascii")}


def observe(doc, layer=None, crop=None, max_size=1024, view_scale=None, grid_step=None):
    rect = clip(doc, crop)
    image = read(doc, rect, layer)
    longest = max(rect.width(), rect.height())
    scale = min(view_scale or 1, max_size / longest)
    if scale != 1:
        size = (max(1, round(rect.width() * scale)), max(1, round(rect.height() * scale)))
        mode = Qt.SmoothTransformation if scale < 1 else Qt.FastTransformation
        image = image.scaled(*size, Qt.IgnoreAspectRatio, mode)
    if grid_step:
        _draw_grid(image, rect, scale, grid_step)
    return encode(image) | {"origin_x": rect.x(), "origin_y": rect.y(), "scale": round(scale, 6),
                            "width": image.width(), "height": image.height()}


def _draw_grid(image, rect, scale, step):
    painter = QPainter(image)
    font = QFont("Helvetica")
    font.setPixelSize(11)
    painter.setFont(font)

    def label(x, y, text):
        painter.fillRect(x, y, 7 * len(text) + 4, 13, QColor(255, 255, 255, 200))
        painter.setPen(QColor(0, 0, 0))
        painter.drawText(x + 2, y + 11, text)

    line = QColor(255, 0, 128, 130)
    for x in range(-(-rect.left() // step) * step, rect.right() + 1, step):
        at = round((x - rect.left()) * scale)
        painter.setPen(line)
        painter.drawLine(at, 0, at, image.height())
        label(at, 0, str(x))
    for y in range(-(-rect.top() // step) * step, rect.bottom() + 1, step):
        at = round((y - rect.top()) * scale)
        painter.setPen(line)
        painter.drawLine(0, at, image.width(), at)
        label(0, at, str(y))
    painter.end()


def average_color(image, center_x, center_y, radius):
    """Return the alpha-weighted mean color around a point and the mean alpha, from 0 to 1."""
    red = green = blue = alpha = count = 0
    for y in range(max(0, center_y - radius), min(image.height(), center_y + radius + 1)):
        for x in range(max(0, center_x - radius), min(image.width(), center_x + radius + 1)):
            if (x - center_x) ** 2 + (y - center_y) ** 2 <= radius ** 2:
                c = image.pixelColor(x, y)
                a = c.alpha()
                red, green, blue = red + c.red() * a, green + c.green() * a, blue + c.blue() * a
                alpha, count = alpha + a, count + 1
    require(count > 0, "The point is outside the canvas")
    if not alpha:
        return None, 0.0
    return "#%02X%02X%02X" % tuple(round(v / alpha) for v in (red, green, blue)), round(alpha / count / 255, 3)
