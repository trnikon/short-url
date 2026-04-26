import { mkdirSync, rmSync } from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';

const frontendRoot = process.cwd();
const projectRoot = path.resolve(frontendRoot, '..');
const dbDir = path.join(frontendRoot, '.playwright');
const dbPath = path.join(dbDir, 'url-shortener-e2e.sqlite3');

mkdirSync(dbDir, { recursive: true });
rmSync(dbPath, { force: true });

const env = {
  ...process.env,
  DATABASE_URL: `sqlite+aiosqlite:///${dbPath.replace(/\\/g, '/')}`,
  JWT_SECRET_KEY: 'playwright-jwt-secret-key-with-at-least-32-characters',
  ADMIN_USERNAME: 'admin',
  ADMIN_PASSWORD: 'playwright-admin-password'
};

const child = spawn(
  process.env.PYTHON || 'python',
  ['-m', 'uvicorn', 'backend.interfaces.http.main:app', '--host', '127.0.0.1', '--port', '8000'],
  {
    cwd: projectRoot,
    env,
    stdio: 'inherit'
  }
);

const forwardSignal = (signal) => {
  if (!child.killed) {
    child.kill(signal);
  }
};

process.on('SIGINT', () => forwardSignal('SIGINT'));
process.on('SIGTERM', () => forwardSignal('SIGTERM'));
child.on('exit', (code) => process.exit(code ?? 0));

