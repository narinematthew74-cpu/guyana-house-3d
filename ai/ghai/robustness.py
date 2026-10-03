"""Robustness evaluation: the same annotated sheets under the conditions real uploads bring
(resolutions 512–2048 px, DPI change, JPEG, blur, noise, line weight, contrast, fading, rotation,
perspective/skew, shadow, screenshot, phone photo) — with the scale hidden, as for an upload.

It reports object F1 for walls/doors/windows/rooms and wall recall within 0.3 m for each
condition, so a weakness shows up as a row, not as one averaged number.
"""

from __future__ import annotations

from PIL import Image

from . import augment
from .evaluate import evaluate


def run(model, samples, conditions=None, normalise: bool = True, hide_scale: bool = True, label: str = "") -> list[dict]:
    import numpy as np

    rows = []
    for name, fn in (conditions or augment.robustness_suite()):
        aug = []
        for gray, ann in samples:
            img, a = fn(Image.fromarray(gray), ann)
            aug.append((np.asarray(img.convert("L")), a))
        r = evaluate(model, aug, data_label=f"{label} / {name}", hide_scale=hide_scale, normalise=normalise)
        o = r["objects"]
        rows.append({"condition": name, "wall": o["wall"]["f1"], "door": o["door"]["f1"], "window": o["window"]["f1"], "room": o["room"]["f1"],
                     "wallsWithin0_3m": r["geometry"]["wallRecallWithin_0_3m"], "sheets": r["sheets"]})
    return rows


def markdown(rows: list[dict], title: str) -> str:
    out = [f"### {title}", "", "| condition | wall F1 | door F1 | window F1 | room F1 | walls within 0.3 m |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['condition']} | {r['wall']} | {r['door']} | {r['window']} | {r['room']} | {r['wallsWithin0_3m']} |")
    out += ["", "Notes: F1 at IoU ≥ 0.5. *walls within 0.3 m* is measured after conversion to a HouseModel; `None` means it can't be",
            "measured (after a perspective warp the drawing no longer has one scale). The baseline only finds near-horizontal/vertical",
            "walls, so any rotation defeats it. These are synthetic drawings: real scans will score lower."]
    return "\n".join(out) + "\n"
