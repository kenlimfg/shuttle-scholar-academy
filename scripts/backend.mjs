import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const projectDirectory = dirname(dirname(fileURLToPath(import.meta.url)));
const backendDirectory = join(projectDirectory, 'backend');
const python = join(
  projectDirectory,
  '.venv',
  process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
);

if (!existsSync(python)) {
  console.error('Create the project Python environment first. See README.md for setup commands.');
  process.exit(1);
}

function runPython(args) {
  return new Promise((resolve, reject) => {
    const child = spawn(python, args, {
      cwd: backendDirectory,
      stdio: 'inherit',
      env: { ...process.env, PYTHONUNBUFFERED: '1' },
      windowsHide: true,
    });

    let stopping = false;
    function stopBackendProcessTree(signal) {
      if (stopping || child.exitCode !== null || child.pid === undefined) return;
      stopping = true;

      if (process.platform === 'win32') {
        const termination = spawn('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {
          stdio: 'ignore',
          windowsHide: true,
        });
        termination.once('error', (error) => {
          console.error(`Unable to stop the backend process tree: ${error.message}`);
          child.kill(signal);
        });
      } else {
        child.kill(signal);
      }
    }

    function handleInterrupt() {
      stopBackendProcessTree('SIGINT');
    }

    function handleTermination() {
      stopBackendProcessTree('SIGTERM');
    }

    process.once('SIGINT', handleInterrupt);
    process.once('SIGTERM', handleTermination);
    if (process.platform === 'win32') process.once('SIGBREAK', handleInterrupt);

    function removeShutdownHandlers() {
      process.removeListener('SIGINT', handleInterrupt);
      process.removeListener('SIGTERM', handleTermination);
      if (process.platform === 'win32') process.removeListener('SIGBREAK', handleInterrupt);
    }

    child.once('error', (error) => {
      removeShutdownHandlers();
      reject(error);
    });
    child.once('exit', (code, signal) => {
      removeShutdownHandlers();
      resolve(code ?? (signal === 'SIGINT' ? 130 : 1));
    });
  });
}

const [command, ...extraArguments] = process.argv.slice(2);

try {
  if (command === 'check') {
    for (const args of [
      ['-m', 'ruff', 'check', '.'],
      ['-m', 'ruff', 'format', '--check', '.'],
      ['-m', 'mypy'],
      ['-m', 'pytest'],
    ]) {
      const code = await runPython(args);
      if (code !== 0) {
        process.exitCode = code;
        break;
      }
    }
  } else if (command === 'serve' || command === 'dev') {
    process.exitCode = await runPython([
      '-m',
      'uvicorn',
      'shuttle_scholar.main:app',
      '--host',
      '127.0.0.1',
      '--port',
      '8000',
      ...(command === 'dev' ? ['--reload'] : []),
      ...extraArguments,
    ]);
  } else {
    console.error('Usage: node scripts/backend.mjs <dev|serve|check> [uvicorn options]');
    process.exitCode = 1;
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
