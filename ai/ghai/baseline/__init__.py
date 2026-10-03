"""Baseline wall / door / window / room detector (AI-3 skeleton).

What it is: a per-pixel classifier (scikit-learn gradient boosting on hand-made image
features) followed by deterministic post-processing that turns pixel masks into wall
rectangles, door/window boxes and enclosed room polygons.

What it is NOT: it does not read text, does not know room types, and does not "understand"
architecture. It segments pixels and applies simple geometric rules. Its output is a
ghx.annotation/1 prediction (producedBy.kind = "model", every object has a confidence,
reviewStatus "unreviewed") that must go through review before it can become a HouseModel.

It exists so the train → infer → evaluate → review loop can be built and measured now,
and replaced by a real model (AI-4+) without changing the data formats around it.

Needs ai/requirements-cv.txt (numpy, Pillow, opencv-python-headless, scikit-learn, joblib).
"""

CLASSES = ("background", "wall", "door", "window")
FEATURE_VERSION = "hf-2"  # hf-2: background flattening before features
