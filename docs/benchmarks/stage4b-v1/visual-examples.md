# Stage 4B visual regression examples

Actual model outputs; no illustrative AI images. Real-derived examples are local ResPlan geometry renders (CC BY 4.0, Abouagour et al.); synthetic examples are project-generated. These are not original scans or Guyanese drawings.

## resplan-6717

Native room-instance F1: baseline 0.8571; uniform pilot 0.3529. Inspect boundaries and missed/matched room IDs in the viewer; this metric alone does not establish the cause.

| Original | Ground truth |
|---|---|
| ![Original](examples/resplan-6717/original.png) | ![Ground truth](examples/resplan-6717/truth.png) |

| Production baseline | Uniform pilot |
|---|---|
| ![Baseline](examples/resplan-6717/baseline.png) | ![Uniform](examples/resplan-6717/uniform.png) |

![Uniform recognition errors](examples/resplan-6717/uniform-errors.png)

## ghai-synthetic-400002

Synthetic wall IoU: baseline 0.7714; uniform pilot 0.6795. This is one generated drawing, not a real-world robustness score.

| Original | Ground truth |
|---|---|
| ![Original](examples/ghai-synthetic-400002/original.png) | ![Ground truth](examples/ghai-synthetic-400002/truth.png) |

| Production baseline | Uniform pilot |
|---|---|
| ![Baseline](examples/ghai-synthetic-400002/baseline.png) | ![Uniform](examples/ghai-synthetic-400002/uniform.png) |

![Uniform recognition errors](examples/ghai-synthetic-400002/uniform-errors.png)

Overlay colors: walls red, doors green, windows blue, rooms yellow. Error colors: correct foreground green, missing cyan, extra red, incorrect class magenta.

All five evaluated checkpoints and all 66 examples per checkpoint can be inspected in `.verification/stage4b/evaluation-final/index.html`, including generated 3D wall/opening geometry.