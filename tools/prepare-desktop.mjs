import { cp, mkdir, readFile, copyFile, rm, writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const frontend = path.join(root, 'frontend');
const output = path.join(frontend, 'src-tauri', 'runtime');
function run(program, args, cwd, env = process.env) {
  return new Promise((resolve, reject) => {
    const child = spawn(program, args, { cwd, env, stdio: 'inherit', windowsHide: true });
    child.on('error', reject);
    child.on('exit', code => code === 0 ? resolve() : reject(new Error(`${program} exited with ${code}`)));
  });
}
if (process.platform !== 'win32') throw new Error('Windows desktop packaging must run on Windows.');
// An offline desktop build must not inherit a developer's cloud configuration.
const env = { ...process.env, NEXT_PUBLIC_SUPABASE_URL: '', NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: '', NEXT_TELEMETRY_DISABLED: '1', NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON:'0', GHAI_RESEARCH_COMPARISON:'0' };
await run(process.execPath, ['node_modules/next/dist/bin/next', 'build'], frontend, env);
if (output !== path.join(root, 'frontend', 'src-tauri', 'runtime')) throw new Error('Unexpected runtime output directory');
// Preserve the large, verified Python dependency cache between builds.
await rm(path.join(output, 'frontend'), { recursive: true, force: true });
await mkdir(output, { recursive: true });
const filter = source => !/^\.env(?:\.|$)/.test(path.basename(source)) && path.basename(source) !== 'src-tauri';
await cp(path.join(frontend, '.next', 'standalone'), path.join(output, 'frontend'), { recursive: true, filter });
await cp(path.join(frontend, '.next', 'static'), path.join(output, 'frontend', '.next', 'static'), { recursive: true });
await cp(path.join(frontend, 'public'), path.join(output, 'frontend', 'public'), { recursive: true });
await mkdir(path.join(output, 'node'), { recursive: true });
await copyFile(process.execPath, path.join(output, 'node', 'node.exe'));
const licence = await fetch(`https://raw.githubusercontent.com/nodejs/node/${process.version}/LICENSE`);
if (!licence.ok) throw new Error('Could not retrieve the bundled Node runtime licence');
await writeFile(path.join(output, 'node', 'LICENSE'), await licence.text());
if (!process.argv.includes('--service-only')) {
  await run(path.join(root, 'backend', '.venv', 'Scripts', 'python.exe'), [path.join(root, 'tools', 'package_desktop_runtime.py')], root);
}
const manifest = JSON.parse(await readFile(path.join(output, 'manifest.json'), 'utf8'));
const selected = JSON.parse(await readFile(path.join(root, 'ai', 'runs', 'active-model.json'), 'utf8'));
if (manifest.model.runId !== selected.runId || manifest.model.sha256 !== selected.sha256) throw new Error('Packaged model changed; run a full desktop preparation.');
// A service-only refresh changes the standalone frontend too; refresh its identity
// only when the cached Python contract still matches current production source.
if (process.argv.includes('--service-only')) {
  await run(path.join(root, 'backend', '.venv', 'Scripts', 'python.exe'),
    ['-c', 'import sys; from pathlib import Path; sys.path.insert(0, str(Path("tools").resolve())); from runtime_identity import assert_source_match,write; assert_source_match(Path(sys.argv[1]),Path.cwd()); print(write(Path(sys.argv[1])))', output], root);
}
console.log(`Desktop resources ready. Model remains ${manifest.model.runId}.`);
