"""GuyanaHouse AI (ghai): dataset registry, annotation, conversion and training tooling for
floor-plan understanding.

Core modules (schemas, registry, intake, splits, manifests, report, taxonomy, cvat, validate,
dimensions, normalize, graph, to_house) need only the standard library and pydantic. Image work
(image quality checks, perceptual hashing, preprocess, augment, resolution, synthetic, baseline,
evaluate, visualize, ocr) needs the optional packages in ai/requirements-cv.txt.
"""

__version__ = "0.2.0"
