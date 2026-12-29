import { cpSync, existsSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { spawn } from 'node:child_process';

const standalone = resolve('.next/standalone');
const server = resolve(standalone, 'server.js');

if (!existsSync(server)) {
  throw new Error(
    'Standalone production build missing. Run npm run build first.'
  );
}

mkdirSync(resolve(standalone, '.next'), { recursive: true });

cpSync(
  resolve('.next/static'),
  resolve(standalone, '.next/static'),
  { recursive: true, force: true }
);

if (existsSync('public')) {
  cpSync(resolve('public'), resolve(standalone, 'public'), {
    recursive: true,
    force: true,
  });
}

const child = spawn(process.execPath, [server], {
  cwd: standalone,
  stdio: 'inherit',
  env: {
    ...process.env,
    NODE_ENV: 'production',
    HOSTNAME: '127.0.0.1',
    PORT: '3100',
  },
});

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => child.kill(signal));
}

child.on('error', (error) => {
  console.error(error);
  process.exitCode = 1;
});

child.on('exit', (code) => {
  process.exitCode = code ?? 1;
});
