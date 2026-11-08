"""Seal completed research evidence; never alter production or prior receipts."""
from pathlib import Path
import sys, zipfile, datetime
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ghai.realworld.stage5d import ROOT, CONVERTED, read, dump, sha

WORK = ROOT / '.verification/stage7b'

def main():
    receipt = WORK / 'completion.json'
    assert not receipt.exists(), 'Completion is immutable'
    initial = read(WORK / 'initial.json')
    for name, digest in initial['protected'].items():
        assert sha(ROOT / name) == digest, name
    assert sha(Path(initial['archive'])) == initial['archiveSha256']
    assert sha(ROOT / '.verification/stage7a/completion-v2.json') == initial['stage7aSealSha256']
    frozen = read(WORK / 'frozen.json')
    for name, digest in frozen['codeHashes'].items():
        assert sha(ROOT / name) == digest, name
    for name, field in [('final.json', 'reservationSha256'), ('family-partitions.json', 'familyPartitionsSha256'), ('development-selection.json', 'developmentSelectionSha256')]:
        assert sha(WORK / name) == frozen[field], name
    assert sha(CONVERTED / 'examples.jsonl') == read(WORK / 'family-partitions.json')['sourceConversionSha256']
    images = {}
    for cohort in ['historical', 'development', 'final']:
        for row in read(WORK / (cohort + '.json'))['rows']:
            assert sha(Path(row['image']['file'])) == row['sourceImageSha256'], row['sourceId']
            images[row['sourceId']] = row['sourceImageSha256']
    assert read(WORK / 'baseline-reproduction.json')['passed']
    assert read(WORK / 'summary.json')['finalCases'] == 24
    for name in ['native-stable/report.json', 'native-experimental-v2/report.json', 'desktop-integrity.json', 'inspector-test.json']:
        assert read(WORK / name)['passed'], name
    assert len(read(WORK / 'inspector-test.json')['cases']) == 24
    for name, marker in [('python-tests.log', '236 passed'), ('backend-tests.log', '22 passed'), ('frontend-tests-v2.log', '627 passed')]:
        raw = (WORK / name).read_bytes()
        encoding = 'utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
        assert marker in raw.decode(encoding, errors='replace'), name
    patterns = ['ai/ghai/realworld/stage7b*.py', 'ai/tools/stage7b*.py', 'ai/tests/test_stage7b.py',
                'ai/experiments/stage7b/*', 'tools/stage7b*.mjs', 'docs/AI_STAGE7B_ROOM_TOPOLOGY_REPORT.md',
                'docs/benchmarks/stage7b-v1/*']
    sources = sorted({p for pattern in patterns for p in ROOT.glob(pattern) if p.is_file()})
    archive = ROOT.parent / 'guyana-house-3d-removed-files/checkpoints/stage7b-complete-20261027.zip'
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for p in sources:
            z.write(p, p.relative_to(ROOT).as_posix())
    evidence = {}
    for p in sorted(WORK.rglob('*')):
        if not p.is_file() or p == receipt:
            continue
        parts = p.relative_to(WORK).parts
        if any(part.startswith(('native-data-', 'pytest-', '__pycache__')) for part in parts):
            continue
        if p.name.startswith('finish') and p.suffix == '.log':
            continue
        evidence[p.relative_to(WORK).as_posix()] = sha(p)
    dump(receipt, {
        'completedAtUtc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'protectedFilesVerified': len(initial['protected']), 'sourceImagesVerified': len(images),
        'sourceHashes': {p.relative_to(ROOT).as_posix(): sha(p) for p in sources},
        'evidenceHashes': evidence, 'archive': str(archive), 'archiveSha256': sha(archive),
        'tests': {'python': 236, 'frontend': 627, 'backend': 22, 'offlineInspectorCases': 24,
                  'nativeStablePassed': True, 'nativeExperimentalPersistencePassed': True},
        'productionChanged': False, 'trainingRuns': 0, 'deployed': False,
        'recommendDeployment': False,
        'limitations': ['Room F1 regressed against full coverage; merges unchanged.',
                        'Native mesh pieces become separate labeled rooms; semantic editing is not ready.',
                        'Family isolation covers known duplicates only; no independent adjacency truth.',
                        'Research-only data; no commercial integration.']})
    print(f'Sealed {len(sources)} source files, {len(evidence)} evidence files; production intact; no deployment.')

if __name__ == '__main__':
    main()
