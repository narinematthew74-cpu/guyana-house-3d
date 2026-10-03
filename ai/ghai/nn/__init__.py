"""The floor-plan segmentation model (PyTorch) and everything around it.

model (U-Net) · data (augmented loading) · train (runs, selection on validation) ·
extract (probabilities → walls/doors/windows/rooms, no torch) · metrics (no torch) ·
evaluate (pixel / object / geometry / structured metrics + overlays) · viz (overlays, no torch) ·
infer (image → prediction → NormalizedPlan → HouseModel) · runs (run records).

torch is imported only by model/data/train/evaluate/infer; install ai/requirements-train.txt.
"""
