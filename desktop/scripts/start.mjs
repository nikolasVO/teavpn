import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
const electron = createRequire(import.meta.url)('electron');
const env = { ...process.env };
// Some developer shells are hosted by Electron and inherit its Node-only mode.
delete env.ELECTRON_RUN_AS_NODE;
const child = spawn(electron, ['.'], { cwd: fileURLToPath(new URL('../', import.meta.url)), env, stdio: 'inherit' });
child.on('error', error => { console.error(error.message); process.exitCode = 1; });
child.on('exit', code => { process.exitCode = code ?? 1; });
