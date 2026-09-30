"""Overlay images: ground truth and/or predictions drawn over the sheet image.

Colours: walls red, doors blue, windows cyan, rooms green (translucent), other labels grey.
Predictions are drawn as filled translucent shapes with a confidence tag; ground truth as
thin outlines. Output is an RGB PNG next to (never over) the source image.
"""

from __future__ import annotations

from .schemas import SheetAnnotation

COLOURS = {
    "wall": (220, 38, 38),
    "door": (37, 99, 235),
    "window": (6, 182, 212),
    "room": (22, 163, 74),
    "stair": (147, 51, 234),
    "dimension": (234, 88, 12),
}
GREY = (120, 120, 120)


def overlay(image, prediction: SheetAnnotation | None = None, ground_truth: SheetAnnotation | None = None, title: str | None = None, show_conf: bool = True):
    from PIL import Image, ImageDraw

    base = image.convert("L").convert("RGB")
    base = Image.blend(base, Image.new("RGB", base.size, "white"), 0.35)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def shape(o, fill_alpha, outline_w):
        c = COLOURS.get(o.label, GREY)
        p = [tuple(q) for q in o.geometry.points]
        fill = (*c, fill_alpha) if fill_alpha else None
        if o.geometry.type == "box":
            d.rectangle([p[0], p[1]], fill=fill, outline=(*c, 255), width=outline_w)
        elif o.geometry.type == "polygon":
            if o.label == "room" and fill_alpha:
                fill = (*c, 40)
            d.polygon(p, fill=fill, outline=(*c, 255), width=outline_w)
        elif o.geometry.type == "polyline":
            d.line(p, fill=(*c, 255), width=outline_w)
        else:
            for x, y in p:
                d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(*c, 255))
        return p

    if ground_truth is not None:
        for o in ground_truth.objects:
            if o.label in COLOURS:
                shape(o, 0, 1)
    if prediction is not None:
        for o in prediction.objects:
            p = shape(o, 90, 2)
            if show_conf and o.confidence is not None and o.label in ("door", "window", "room"):
                x = min(q[0] for q in p)
                y = min(q[1] for q in p)
                d.text((x + 2, y + 1), f"{o.confidence:.2f}", fill=(0, 0, 0, 255))
    out = Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB")
    if title or prediction is not None or ground_truth is not None:
        legend = Image.new("RGB", (out.width, 22), "white")
        ld = ImageDraw.Draw(legend)
        x = 6
        parts = [title] if title else []
        for label in ("wall", "door", "window", "room"):
            ld.rectangle([x, 6, x + 10, 16], fill=COLOURS[label])
            ld.text((x + 14, 5), label, fill="black")
            x += 20 + 7 * len(label) + 10
        tail = " | ".join(parts + (["filled = prediction"] if prediction is not None else []) + (["outline = ground truth"] if ground_truth is not None else []))
        ld.text((x + 6, 5), tail, fill="black")
        full = Image.new("RGB", (out.width, out.height + 22), "white")
        full.paste(legend, (0, 0))
        full.paste(out, (0, 22))
        out = full
    return out
