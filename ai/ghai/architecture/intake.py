"""Versioned original-drawing intake atop the Stage 4A adapters and split guards.

No downloads, rasterized training masks, optimizer or promotion operations exist here.
Metadata claims must come from a reviewed local receipt, not guessed from pixels.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from PIL import Image

from ..datasets.example import read_jsonl, write_jsonl
from ..preparation.ingest import stage, digest, contained
from ..preparation.audit import audit


KINDS = ('original-drawing', 'derived-geometry-render', 'synthetic-contract-fixture')


def ingest(raw, output, spec, reference_manifests=()):
    raw, output = Path(raw).resolve(), Path(output).resolve()
    root = Path(__file__).resolve().parents[3]
    forbidden = (root/'ai/datasets/public', root/'ai/runs', root/'frontend', root/'desktop-runtime')
    if output.exists() or output.is_relative_to(raw) or raw.is_relative_to(output) or any(output.is_relative_to(p) for p in forbidden):
        raise ValueError('New separate versioned output required')
    if spec.get('sourceKind') not in KINDS:
        raise ValueError('Explicit original/derived/synthetic source kind required')
    uses = spec.get('permittedUses', [])
    if 'benchmark' not in uses or spec.get('purpose') != 'benchmark':
        raise ValueError('Explicit permitted benchmark use required; training is disabled')
    if spec.get('commercialUse') not in ('allowed', 'not-allowed', 'unresolved'):
        raise ValueError('Record commercial-use restriction explicitly')
    if not spec.get('familyReviewBy') or not spec.get('globalBuildingFamilies'):
        raise ValueError('Reviewed cross-source building-family identities required')
    coverage = spec.get('labelCoverage', {})
    for target in set(spec.get('labelMap', {}).values())-{None}:
        c = coverage.get(target, {})
        if c.get('coverage') not in ('complete', 'partial', 'unknown') or c.get('representation') not in (
            'filled-polygon', 'bounding-box', 'centreline', 'source-primitives', 'mixed'):
            raise ValueError(f'Explicit annotation coverage/representation required: {target}')
    refs = [Path(p).resolve() for p in reference_manifests]
    if any(not p.is_file() for p in refs):
        raise ValueError('Reference manifest unavailable')
    # Validate in a private temporary sibling. Nothing is published on a failed intake.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='stage5a-intake-', dir=output.parent) as temp:
        staged = Path(temp)/'staged'
        legacy_spec = {**spec, 'coverage': spec.get('coverage', 'partial-unknown')}
        stage(raw, staged, legacy_spec)
        rows = list(read_jsonl(staged/'examples.jsonl'))
        for ex in rows:
            family = spec['globalBuildingFamilies'].get(ex.sourceId)
            if not isinstance(family, str) or not family.strip():
                raise ValueError('Missing reviewed global building family')
            if not ex.image or ex.frame != 'image' or ex.units != 'px':
                raise ValueError('Resolved image-pixel coordinate frame required')
            ids = {o.id for o in ex.objects}
            if len(ids) != len(ex.objects):
                raise ValueError('Duplicate object identity')
            if any(r.source not in ids or r.target not in ids or (r.via and r.via not in ids) for r in ex.relationships):
                raise ValueError('Orphan annotation relationship')
            # Decoding and orientation are part of coordinate validation, not preprocessing.
            with Image.open(ex.image.file) as im:
                im.verify()
            with Image.open(ex.image.file) as im:
                if im.getexif().get(274, 1) != 1:
                    raise ValueError('EXIF orientation requires a reviewed annotation transform')
                if im.width*im.height > 40_000_000 or im.width < 2 or im.height < 2:
                    raise ValueError('Image dimensions outside offline intake safety limits')
                im.load()
            if spec['sourceKind'] == 'original-drawing' and ex.image.rendered:
                raise ValueError('Rendered geometry cannot be labeled an original drawing')
            eligibility = {}
            for label, c in coverage.items():
                objects = ex.of(label)
                eligibility[label] = {
                    'pixelMetrics': c['coverage']=='complete' and c['representation']=='filled-polygon'
                                    and all(o.geometry.kind=='polygon' for o in objects),
                    'instanceDetectionMetrics': c['coverage']=='complete'
                                    and c['representation'] in ('filled-polygon','bounding-box'),
                    'declaredCoverage': c, 'reviewRequired': True}
            ex.metadata.update(sourceKind=spec['sourceKind'], globalBuildingFamily=family,
                               sourceStyle=spec.get('style', {}), labelCoverage=coverage,
                               metricEligibility=eligibility, trainingAuthorized=False,
                               permittedUses=uses, commercialUse=spec['commercialUse'],
                               independentlyValidatedOriginal=False)
        write_jsonl(staged/'examples.jsonl', rows)
        manifest = json.loads((staged/'manifest.json').read_text())
        manifest.update(schema='ghx.stage5a-ingestion/1', annotationsSha256=digest(staged/'examples.jsonl'),
                        sourceKind=spec['sourceKind'], independentRealWorldEvidence=False,
                        canonicalPartitionsPreserved=True,
                        referenceManifestHashes={str(p):digest(p) for p in refs})
        (staged/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        result = audit([*refs, staged/'manifest.json'])
        # Family identities deliberately cross dataset namespaces; human review resolves aliases.
        families = {}
        for path in [*refs, staged/'manifest.json']:
            for ex in read_jsonl(path.parent/'examples.jsonl'):
                family = ex.metadata.get('globalBuildingFamily')
                if family:
                    if family in families and families[family] != ex.split:
                        result['errors'].append(f'Global building family crosses partitions: {family}')
                    families[family] = ex.split
        if result['errors']:
            raise ValueError(f'Partition or source-integrity audit failed: {result["errors"]}')
        readiness = {'schema':'ghx.stage5a-dataset-readiness/1', 'passed':True,
                     'sourceKind':spec['sourceKind'], 'examples':len(rows),
                     'trainingAuthorized':False, 'sourceUnchanged':True,
                     'independentRealOriginalCount':0,
                     'originalDrawingCount':sum(e.metadata['sourceKind']=='original-drawing' for e in rows),
                     'independenceReviewRequired':True, 'crossSourceAudit':result,
                     'limitations':['A receipt records reviewed assertions; it cannot independently prove rights.',
                         'Exact/rotated perceptual hashes are screening, not proof of building independence.',
                         'Canonical test data stays test; every staged partition remains training-disabled.',
                         'Native CAD curves, RLE and arbitrary SVG paths require a reviewed converter.']}
        (staged/'readiness.json').write_text(json.dumps(readiness,indent=2), encoding='utf-8')
        staged.rename(output)
    return readiness
