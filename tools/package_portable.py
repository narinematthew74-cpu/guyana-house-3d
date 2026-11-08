"""Package the verified release executable and offline runtime as a portable Windows ZIP."""
from pathlib import Path
import argparse
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TAURI = ROOT / 'frontend' / 'src-tauri'
OUTPUT = ROOT / '.verification' / 'desktop' / 'GuyanaHouse-3D-Windows-x64-portable.zip'


def main(output=None):
    executable = TAURI / 'target' / 'release' / 'guyana-house-3d.exe'
    runtime = TAURI / 'target' / 'release' / 'runtime'
    from runtime_identity import verify
    identity = verify(runtime)
    output = Path(output) if output else OUTPUT.with_name(f'GuyanaHouse-3D-{identity["frontendBuild"]}-Windows-x64-portable.zip')
    if output.exists():
        raise FileExistsError('Use a new portable output filename; preserve previous verified builds')
    manifest = json.loads((runtime / 'manifest.json').read_text(encoding='utf-8'))
    selected = json.loads((ROOT / 'ai' / 'runs' / 'active-model.json').read_text(encoding='utf-8'))
    if manifest['model']['runId'] != selected['runId'] or manifest['model']['sha256'] != selected['sha256']:
        raise RuntimeError('The packaged runtime does not match the selected model')
    if not executable.is_file() or not (runtime / 'frontend' / 'server.js').is_file():
        raise RuntimeError('Build and verify the desktop application first')
    output.parent.mkdir(parents=True, exist_ok=True)
    prefix = 'GuyanaHouse 3D'
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
        archive.write(executable, f'{prefix}/guyana-house-3d.exe')
        for source in sorted(runtime.rglob('*')):
            if source.is_file() and '__pycache__' not in source.parts and not source.name.startswith('.env'):
                archive.write(source, f'{prefix}/runtime/{source.relative_to(runtime).as_posix()}')
        archive.writestr(f'{prefix}/Start App.cmd', '@echo off\r\nstart "" "%~dp0guyana-house-3d.exe"\r\n')
        archive.writestr(f'{prefix}/README.txt', 'Extract this entire folder before launching GuyanaHouse 3D.\nDouble-click Start App.cmd or guyana-house-3d.exe.\nKeep the executable and runtime folder together.\nWindows x64 and Microsoft WebView2 are required. Core use is offline.\nProjects and images save to the local application data folder shown in Settings.\nMaps and search need internet access. AI drafts require review; model accuracy is unchanged.\n')
    with zipfile.ZipFile(output) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f'ZIP integrity check failed: {bad}')
    with output.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output.with_suffix('.zip.sha256')).write_text(f'{digest}  {output.name}\n', encoding='utf-8')
    print(json.dumps({'portable': str(output), 'bytes': output.stat().st_size, 'sha256': digest, 'integrity': 'passed', 'runtimeIdentity': identity}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    main(parser.parse_args().output)
