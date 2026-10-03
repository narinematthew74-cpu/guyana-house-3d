"""datasets prepare: raw dataset → validated, rendered/rasterised, leakage-checked training data.

Output in ``<root>/public/<group>/<dataset>/prepared/``:
- ``images/<exampleId>.png``  grayscale drawing (rendered for vector data, the real drawing for raster data)
- ``masks/<exampleId>.png``   class mask (0 background, 1 wall, 2 door, 3 window, 4 room)
- ``examples.jsonl``          TrainingExamples in image frame (+ fingerprint, final split)
- ``prepared.json``           counts, exclusions with reasons, licence/provenance, source versions,
                              render settings, checksum — the version record a training run cites.
The raw folder is only read.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import checks, render
from .example import SEG_CLASSES, TrainingExample, write_jsonl
from .registry import PublicDataset, prepared_dir, raw_dir

PREPARE_VERSION = "p1"
DEFAULT_SIZE = 512


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _source_examples(d: PublicDataset, root: Path, limits: dict[str, int] | None, log):
    raw = raw_dir(root, d)
    if d.adapter == "resplan":
        from .resplan_adapter import adapt

        return adapt(raw, limit_per_split=limits, log=log)
    if d.adapter == "floorplanqa":
        from .floorplanqa_adapter import adapt

        return adapt(raw, d.id)
    if d.adapter == "cubicasa5k":
        from .cubicasa_adapter import adapt

        return adapt(raw, limit_per_split=limits)
    if d.adapter == "floorplan-vlm":
        from .floorplanvlm_adapter import adapt

        return adapt(raw, prepared_dir(root, d) / "source-images", limit_per_split=limits)
    if d.adapter == "ghai-synthetic":
        from .synthetic_adapter import adapt

        lim = limits or {}
        return adapt(prepared_dir(root, d), {"train": lim.get("train", 400), "validation": lim.get("validation", 60), "test": lim.get("test", 60)})
    raise ValueError(f"no adapter for {d.id}")


def _fit_raster(ex: TrainingExample, size: int, out_file: str):
    """Real drawing → grayscale square canvas of `size` (aspect kept, white padding) + scaled example."""
    import numpy as np
    from PIL import Image

    with Image.open(ex.image.file) as im:
        g = im.convert("L")
    f = size / max(g.width, g.height)
    w, h = max(1, round(g.width * f)), max(1, round(g.height * f))
    g = g.resize((w, h), Image.BOX if f < 1 else Image.BILINEAR)
    canvas = Image.new("L", (size, size), 255)
    ox, oy = (size - w) // 2, (size - h) // 2
    canvas.paste(g, (ox, oy))
    ex2 = render.scale_example(ex, f, f, size, size, out_file)
    if ox or oy:
        from .example import Geom

        objs = [o.model_copy(update={"geometry": Geom(kind=o.geometry.kind, points=[[p[0] + ox, p[1] + oy] for p in o.geometry.points],
                                                      holes=[[[p[0] + ox, p[1] + oy] for p in r] for r in o.geometry.holes])}) for o in ex2.objects]
        ex2 = ex2.model_copy(update={"objects": objs})
    md = dict(ex2.metadata)
    md["transform"] = {"scale": f, "offset": [ox, oy], "sourceImage": ex.image.file, "size": size}
    return np.asarray(canvas), ex2.model_copy(update={"metadata": md})


def prepare(d: PublicDataset, root: Path, *, size: int = DEFAULT_SIZE, limits: dict[str, int] | None = None, log=print) -> dict:
    import numpy as np
    from PIL import Image

    out = prepared_dir(root, d)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "masks").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    kept: list[TrainingExample] = []
    excluded: dict[str, list[str]] = {}
    warn_counts: dict[str, int] = {}
    fps: list[tuple[str, str, dict]] = []
    seen = 0
    for ex in _source_examples(d, root, limits, log):
        seen += 1
        seg = ex.documentKind == "floor_plan"
        errs, warns = checks.validate(ex, for_segmentation=seg)
        for w in warns:
            key = w.split(":")[0] if ":" in w else w
            warn_counts[key[:80]] = warn_counts.get(key[:80], 0) + 1
        if errs:
            excluded[ex.exampleId] = errs
            continue
        if not seg:  # room layouts etc.: structured data only
            kept.append(ex)
            continue
        file = f"images/{ex.exampleId}.png"
        try:
            if ex.frame == "source":
                im_ex = render.to_image_frame(ex, size)
                img, style = render.draw_plan(im_ex)
                im_ex = im_ex.model_copy(update={"metadata": {**im_ex.metadata, "renderStyle": style}})
            else:
                img, im_ex = _fit_raster(ex, size, file)
            mask = render.rasterize_mask(im_ex)
        except Exception as e:  # noqa: BLE001 - one bad plan must not stop the dataset
            excluded[ex.exampleId] = [f"render/rasterise failed: {type(e).__name__}: {e}"]
            continue
        counts = np.bincount(mask.ravel(), minlength=len(SEG_CLASSES))
        if counts[1] == 0:
            excluded[ex.exampleId] = ["mask has no wall pixels"]
            continue
        Image.fromarray(img).save(out / file)
        Image.fromarray(mask).save(out / "masks" / f"{ex.exampleId}.png")
        fp = checks.fingerprint(mask)
        im_ex = im_ex.model_copy(update={"metadata": {**im_ex.metadata, "fingerprint": fp, "pixelCounts": counts.tolist()}})
        fps.append((im_ex.exampleId, im_ex.split, fp))
        kept.append(im_ex)
        if len(kept) % 500 == 0:
            log(f"  {d.id}: {len(kept)} prepared ({time.time() - t0:.0f} s)")
    # splits & leakage
    split_note = "canonical splits kept"
    if kept and all(e.split == "unassigned" for e in kept):
        if fps:
            assign = checks.group_split([(i, f) for i, _, f in fps], salt=d.id)
        else:  # structured-only data: group by hash of source id
            assign = {e.exampleId: ("train" if int(hashlib.sha1(e.sourceId.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < 0.8 else
                                    "validation" if int(hashlib.sha1(e.sourceId.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < 0.9 else "test") for e in kept}
        kept = [e.model_copy(update={"split": assign.get(e.exampleId, "train"), "splitSource": "group-hash"}) for e in kept]
        fps = [(i, assign.get(i, "train"), f) for i, _, f in fps]
        split_note = "no published split: duplicate-aware group split 80/10/10"
    dups = checks.remove_cross_split_duplicates(fps) if fps else {}
    final: list[TrainingExample] = []
    for e in kept:
        if e.exampleId in dups:
            m, dist = dups[e.exampleId]
            final.append(e.model_copy(update={"split": "excluded", "warnings": e.warnings + [f"near-duplicate of {m} (pHash distance {dist}); removed from {e.split}"],
                                              "metadata": {**e.metadata, "excludedFrom": e.split}}))
        else:
            final.append(e)
    n = write_jsonl(out / "examples.jsonl", final)
    by_split: dict[str, int] = {}
    for e in final:
        by_split[e.split] = by_split.get(e.split, 0) + 1
    raw_log = raw_dir(root, d) / "downloads.json"
    versions = json.loads(raw_log.read_text(encoding="utf-8")).get("versions", []) if raw_log.exists() else []
    rec = {
        "schema": "ghx.prepared-dataset/1",
        "dataset": d.id,
        "name": d.name,
        "group": d.group,
        "license": d.license,
        "commercialUse": d.commercialUse,
        "derivativeStatus": d.derivativeStatus,
        "upstreamDataset": d.upstreamDataset,
        "reviewFlags": d.reviewFlags,
        "preparedAt": _now(),
        "prepareVersion": PREPARE_VERSION,
        "imageSize": size,
        "limits": limits,
        "sourceVersions": versions,
        "examplesSeen": seen,
        "examples": n,
        "bySplit": by_split,
        "splitPolicy": split_note,
        "nearDuplicatesRemovedFromEval": len(dups),
        "excluded": len(excluded),
        "excludedReasons": _top_reasons(excluded),
        "warnings": dict(sorted(warn_counts.items(), key=lambda kv: -kv[1])[:20]),
        "segClasses": list(SEG_CLASSES),
        "examplesSha256": hashlib.sha256((out / "examples.jsonl").read_bytes()).hexdigest(),
        "seconds": round(time.time() - t0, 1),
    }
    (out / "prepared.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    if excluded:
        (out / "excluded.json").write_text(json.dumps(excluded, indent=1), encoding="utf-8")
    return rec


def refresh_metadata(d: PublicDataset, root: Path, log=print) -> dict:
    """Recompute example metadata (units, scale, objects in image frame) from the raw data after
    an adapter fix, WITHOUT re-rendering: images, masks, splits, fingerprints and render styles
    are kept, so a model trained on them can be re-evaluated on exactly the same pictures.
    The image-frame fit does not depend on units, so object pixels stay where they were."""
    from .example import read_jsonl

    out = prepared_dir(root, d)
    old = {e.exampleId: e for e in read_jsonl(out / "examples.jsonl")}
    size = json.loads((out / "prepared.json").read_text(encoding="utf-8"))["imageSize"]
    new: dict[str, TrainingExample] = {}
    for ex in _source_examples(d, root, None, log):
        o = old.get(ex.exampleId)
        if o is None or ex.frame != "source":
            continue
        im = render.to_image_frame(ex, size, flip_y=bool(o.metadata.get("transform", {}).get("flipY", False)))
        keep = {k: o.metadata[k] for k in ("fingerprint", "pixelCounts", "renderStyle", "excludedFrom") if k in o.metadata}
        new[ex.exampleId] = im.model_copy(update={"split": o.split, "splitSource": o.splitSource, "warnings": o.warnings, "metadata": {**im.metadata, **keep}})
        if len(new) == len(old):
            break
    final = [new.get(i, e) for i, e in old.items()]
    write_jsonl(out / "examples.jsonl", final)
    rec = json.loads((out / "prepared.json").read_text(encoding="utf-8"))
    with_scale = sum(1 for e in final if e.metresPerPixel)
    rec.update({"examplesSha256": hashlib.sha256((out / "examples.jsonl").read_bytes()).hexdigest(), "metadataRefreshedAt": _now(),
                "examplesWithScale": with_scale})
    (out / "prepared.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    log(f"{d.id}: metadata refreshed for {len(new)}/{len(old)} examples; {with_scale} now have a scale")
    return rec


def _top_reasons(excluded: dict[str, list[str]]) -> dict[str, int]:
    c: dict[str, int] = {}
    for errs in excluded.values():
        for e in errs:
            k = e.split(":")[-1].strip()[:80] if e.startswith("o") else e[:80]
            c[k] = c.get(k, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: -kv[1])[:15])


def load_prepared(root: Path, d: PublicDataset) -> tuple[dict, list[TrainingExample]]:
    from .example import read_jsonl

    out = prepared_dir(root, d)
    p = out / "prepared.json"
    if not p.exists():
        raise FileNotFoundError(f"{d.id} is not prepared yet: python -m ghai datasets prepare {d.id}")
    return json.loads(p.read_text(encoding="utf-8")), list(read_jsonl(out / "examples.jsonl"))
