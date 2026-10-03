"""Public floor-plan datasets: licence/provenance registry, adapters and preparation.

raw dataset (never modified) → adapter → TrainingExample (ghai.datasets.example) → validation →
drawing + class mask → duplicate/leakage check → prepared/examples.jsonl

Adapters: resplan_adapter (ResPlan, commercial-compatible), floorplanqa_adapter (FloorplanQA;
synthetic part / HSSD research part), cubicasa_adapter (CubiCasa5K, research only),
floorplanvlm_adapter (FloorplanVLM, research only — derived from CubiCasa5K),
synthetic_adapter (our generator).
"""
