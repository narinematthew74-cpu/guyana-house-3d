# AI architecture: separate parts, one canonical model

The goal is not "pixels that look like walls" but "a 150 mm exterior wall between the living
room and the veranda, with a door that connects them". One giant end-to-end model would be
impossible to debug and would invent geometry. Instead the work is split into parts with
explicit data between them; each part can be measured and replaced on its own.

```
                      REAL PLAN (scan, PDF, photo)
                                │  intake, redaction, preprocessing
                ┌───────────────┴───────────────┐
                ▼                               ▼
     Model A: vision                  Model B: OCR / document
     segmentation + detection         room names, dimension text,
     walls, doors, windows,           scale notes, titles, levels
     stairs, rooms, columns…
                │                               │
                └──────► ghx.annotation/1 ◄─────┘   (labelled shapes + confidence;
                                │                    same format as human labels,
                                │                    reviewed in CVAT)
                                ▼
                Deterministic geometry engine  (ghai/normalize.py)
                scale, wall centre-lines, units, dimension text ↔ line
                                ▼
                Relationship engine  (ghai/graph.py)
                located_on · bounds · contains · connects · belongs_to ·
                labels · dimension_measures · stair_connects_levels
                                ▼
                     NormalizedPlan (ghx.normalized-plan/1)
                                ▼
                Validation  (+ human review of low confidence)
                                ▼
                HouseModel  (ghai/to_house.py — assumptions recorded)
                                ▼
                        3D house in the app
```

| Part | What it does | Status |
|---|---|---|
| **Model A — vision** | Finds walls, doors, windows, stairs, rooms, columns… as shapes with confidences. | Phase 2.2: U-Net segmentation (`ghai/nn/`, PyTorch) trained on licence-checked public data (ResPlan first), with deterministic extraction (`ghai/nn/extract.py`) into `ghx.annotation/1`. The Phase 2 pixel-classifier baseline (`ghai/baseline/`) stays for comparison. See [AI_TRAINING.md](AI_TRAINING.md). |
| **Model B — OCR** | Reads room names, dimensions, scale notes, titles, level names; classifies each text. | Foundation (`ghai/ocr.py`, `ghai/dimensions.py`): optional tesseract engine, text classification, dimension and scale parsing, conversion to reviewable annotation objects. |
| **Geometry engine** | Cleans and measures: centre-lines and thickness from wall bands, dimension values with units, dimension text linked to its line, scale from dimensions (flagged as estimated), openings clamped to walls, walls joined and snapped. | Implemented, deterministic (`normalize.py`, `to_house.py`). |
| **Relationship engine** | Builds the architectural graph: which walls bound which room, which doors connect which rooms (or the exterior), which room contains which window, which level a room belongs to, which levels a stair connects. | Implemented, deterministic (`graph.py`), tested on the two-storey fixture and synthetic plans. |
| **Reasoning (future)** | Higher-level interpretation: cross-sheet matching (same stair on two floors), elevations for heights, plausibility checks (a bedroom with no door), multi-storey assembly. | Not started (AI-8). Must consume the graph, never write geometry directly. |

## Rules

- **No model writes HouseModel geometry.** Models and OCR only produce annotations with
  confidences. Metres, joints and openings come from the deterministic engine, which records
  its assumptions.
- **Unknown stays unknown.** A bare number has no unit until the drawing says so; a room with
  no readable name gets no invented name; a missing scale is reported, not guessed.
- **Same format for people, OCR and models** (`ghx.annotation/1`), so predictions can be
  reviewed and corrected in CVAT and flow back as training data.
- **Measured separately:** Model A by pixel/object metrics, Model B by text accuracy, the
  geometry/relationship engines by exact tests on hand-made fixtures, the whole chain by
  geometric reconstruction error (walls within 0.3 m, room areas) on held-out real houses.

## Resolution robustness

Real uploads come at any resolution. Before Model A sees a drawing it is brought to a canonical
scale (40 px per metre): exactly when the scale is known, otherwise estimated from the typical
thickness of solid strokes (`ghai/resolution.py`) — and its lighting is evened out (paper tone,
shadows and fading divided out, contrast stretched). Training adds degraded copies (scale
jitter, blur, noise, JPEG, line weight, contrast, fading; `ghai/augment.py`). The robustness
suite evaluates every model under resolutions 512–2048 px, DPI change, JPEG, blur, noise, line
weight, contrast, fading, rotation, perspective skew, shadow, screenshot framing and phone
capture (`python -m ghai robustness`).

## Input sources meet at NormalizedPlan

```
SVGImporter        → PlanDrawing → HouseModel                     (deterministic)
AIInference        → ghx.annotation/1 → NormalizedPlan → HouseModel  (ghai/nn/infer.py)
FuturePDFPipeline  → … → NormalizedPlan
FutureCADPipeline  → … → NormalizedPlan
```

The model only proposes labelled shapes with confidences; geometry, relationships, validation and the HouseModel are
produced by the deterministic engines above. An LLM/VLM may later help with semantics (room names, ambiguous labels)
but is never the source of geometry.
