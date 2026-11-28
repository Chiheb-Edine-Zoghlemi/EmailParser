import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const mode = process.argv[2]
const isWindows = process.platform === 'win32'
const backendScript = path.join(projectRoot, 'start-backend.ps1')
const frontendIndex = path.join(projectRoot, 'frontend', 'dist', 'index.html')

if (!['dev', 'prod'].includes(mode)) {
  console.error('Usage: node scripts/run.mjs <dev|prod>')
  process.exit(2)
}

if (mode === 'prod' && !existsSync(frontendIndex)) {
  console.error('Frontend build is missing. Run "npm run build" first.')
  process.exit(1)
}

const backendArgs = ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', backendScript]
if (mode === 'prod') backendArgs.push('-Production')

const backend = spawn('powershell.exe', backendArgs, {
  cwd: projectRoot,
  stdio: 'inherit',
  env: process.env,
})

let frontend
if (mode === 'dev') {
  if (isWindows) {
    frontend = spawn(process.env.ComSpec || 'cmd.exe', ['/d', '/s', '/c', 'npm.cmd --prefix frontend run dev'], {
      cwd: projectRoot,
      stdio: 'inherit',
      env: process.env,
    })
  } else {
    frontend = spawn('npm', ['--prefix', 'frontend', 'run', 'dev'], {
      cwd: projectRoot,
      stdio: 'inherit',
      env: process.env,
    })
  }
}

const children = frontend ? [backend, frontend] : [backend]
let stopping = false

function stop(child) {
  if (!child?.pid) return
  if (isWindows) {
    spawnSync('taskkill.exe', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
  } else {
    child.kill('SIGTERM')
  }
}

function stopAll(exitCode) {
  if (stopping) return
  stopping = true
  process.exitCode = exitCode
  for (const child of children) stop(child)
}

for (const child of children) {
  child.on('error', (error) => {
    console.error(`Could not start ${child === backend ? 'backend' : 'frontend'}: ${error.message}`)
    stopAll(1)
  })
  child.on('exit', (code, signal) => {
    if (!stopping) {
      if (signal) console.error(`${child === backend ? 'Backend' : 'Frontend'} stopped (${signal}).`)
      stopAll(code ?? 1)
    }
  })
}

process.on('SIGINT', () => stopAll(130))
process.on('SIGTERM', () => stopAll(143))
