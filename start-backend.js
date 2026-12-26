import { spawn, spawnSync } from 'child_process';
import { existsSync } from 'fs';
import { resolve } from 'path';

const rootDir = import.meta.dirname;
const backendDir = resolve(rootDir, 'backend');

function findPython() {
  const venvCandidates = [
    resolve(backendDir, '.venv', 'Scripts', 'python.exe'),
    resolve(backendDir, 'venv', 'Scripts', 'python.exe'),
    resolve(rootDir, '.venv', 'Scripts', 'python.exe'),
    resolve(rootDir, 'venv', 'Scripts', 'python.exe'),
  ];
  for (const candidate of venvCandidates) {
    if (existsSync(candidate)) return candidate;
  }

  for (const cmd of ['python', 'py', 'python3']) {
    const check = spawnSync(cmd, ['--version'], { stdio: 'ignore' });
    if (check.status === 0) return cmd;
  }
  return null;
}

const pythonCmd = findPython();
if (!pythonCmd) {
  console.error('[start-backend] Python was not found in PATH or a local .venv.');
  process.exit(1);
}

const child = spawn(
  pythonCmd,
  ['-m', 'uvicorn', 'main:app', '--host', '0.0.0.0', '--port', '8000'],
  {
    cwd: backendDir,
    stdio: 'inherit',
    env: process.env,
  }
);

const shutdown = (signal) => {
  if (!child.killed) {
    child.kill(signal);
  }
};

process.on('SIGINT', () => shutdown('SIGINT'));
process.on('SIGTERM', () => shutdown('SIGTERM'));

child.on('exit', (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
    return;
  }
  process.exit(code ?? 0);
});

child.on('error', (err) => {
  console.error('[start-backend] Failed to start FastAPI backend:', err.message);
  process.exit(1);
});
