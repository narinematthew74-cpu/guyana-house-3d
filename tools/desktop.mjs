/** Load the Windows compiler environment without changing the user's global PATH. */
import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const env = { ...process.env };
if (process.platform !== 'win32') throw new Error('The desktop target is Windows.');
const originalPathKey = Object.keys(env).find(key => key.toLowerCase() === 'path');
const originalPath = originalPathKey ? env[originalPathKey] : '';
if (originalPathKey) delete env[originalPathKey];
env.PATH = `${path.join(env.USERPROFILE, '.cargo', 'bin')};${originalPath}`;
const vswhere = path.join(env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)', 'Microsoft Visual Studio', 'Installer', 'vswhere.exe');
if (!existsSync(vswhere)) throw new Error('Microsoft C++ Build Tools are missing. See docs/DESKTOP.md.');
const found = spawnSync(vswhere, ['-latest', '-products', '*', '-requires', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'], { encoding: 'utf8', windowsHide: true });
const install = found.stdout.trim();
if (!install || /["\r\n]/.test(install)) throw new Error('Microsoft C++ build tools are not ready. Finish installation first.');
const devcmd = path.join(install, 'Common7', 'Tools', 'VsDevCmd.bat');
const configured = spawnSync(env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', `""${devcmd}" -no_logo -arch=x64 -host_arch=x64 >nul && set"`], { encoding: 'utf8', env, windowsHide: true, windowsVerbatimArguments: true });
if (configured.status !== 0) throw new Error(`Could not configure C++ tools: ${configured.stderr || configured.stdout}`);
for (const line of configured.stdout.split(/\r?\n/)) {
  const split = line.indexOf('=');
  if (split > 0) {
    const key = line.slice(0, split), value = line.slice(split + 1);
    // Windows environment names are case insensitive; avoid duplicate Path/PATH entries.
    const existing = Object.keys(env).find(k => k.toLowerCase() === key.toLowerCase());
    if (existing) delete env[existing];
    env[key] = value;
  }
}
const [mode, ...args] = process.argv.slice(2);
if (mode === 'build' || mode === 'bundle') {
  const profile = args.includes('--debug') ? 'debug' : 'release';
  const executable = path.join(root, 'frontend', 'src-tauri', 'target', profile, 'guyana-house-3d.exe');
  const running = spawnSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
    `Get-CimInstance Win32_Process -Filter "Name = 'guyana-house-3d.exe'" | Where-Object { $_.ExecutablePath -eq $env:GHAI_BUILD_EXECUTABLE } | ForEach-Object { $_.ProcessId }`],
    { encoding: 'utf8', windowsHide: true, env: { ...env, GHAI_BUILD_EXECUTABLE: executable } });
  if (running.status !== 0) throw new Error('Could not check the build executable for Windows file locks.');
  if (running.stdout.trim()) throw new Error('Close the application running from this build directory before rebuilding/bundling it. Projects are not modified.');
}
const program = mode === 'cargo' ? path.join(process.env.USERPROFILE, '.cargo', 'bin', 'cargo.exe') : process.execPath;
const command = mode === 'cargo' ? args : [path.join(root, 'frontend', 'node_modules', '@tauri-apps', 'cli', 'tauri.js'), mode, ...args];
const child = spawn(program, command, { cwd: path.join(root, 'frontend', ...(mode === 'cargo' ? ['src-tauri'] : [])), env, stdio: 'inherit', windowsHide: true });
child.on('error', error => { console.error(error.message); process.exitCode = 1; });
child.on('exit', async code => {
  process.exitCode = code ?? 1;
  if (code === 0 && (mode === 'build' || mode === 'bundle')) {
    // Tauri bundles resources from src-tauri/runtime, but an existing adjacent
    // target/release/runtime can survive a shell rebuild. Refresh it explicitly.
    const profile = args.includes('--debug') ? 'debug' : 'release';
    const sync = spawn(path.join(root, 'backend', '.venv', 'Scripts', 'python.exe'),
      [path.join(root, 'tools', 'sync_desktop_runtime.py'), '--profile', profile],
      { cwd: root, env, stdio: 'inherit', windowsHide: true });
    sync.on('error', error => { console.error(error.message); process.exitCode = 1; });
    sync.on('exit', result => { process.exitCode = result ?? 1; });
  }
});
