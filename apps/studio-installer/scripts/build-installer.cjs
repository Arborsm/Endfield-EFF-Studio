#!/usr/bin/env node
/* Build Endfield Studio's application payload, embed it, then compile the custom installer. */
const crypto = require('node:crypto')
const fs = require('node:fs')
const path = require('node:path')
const { execFileSync, execSync } = require('node:child_process')

const appRoot = path.resolve(__dirname, '..')
const repoRoot = path.resolve(appRoot, '..', '..')
const skipAppBuild = process.argv.includes('--skip-app-build')

function run(command, args, cwd, options = {}) {
  console.log(`\n=== ${command} ${args.join(' ')} ===`)
  execFileSync(command, args, { cwd, stdio: 'inherit', shell: process.platform === 'win32', ...options })
}

function readVersion() {
  try {
    return execFileSync('python', ['-c', 'from studio.version import APP_VERSION; print(APP_VERSION)'], { cwd: repoRoot, encoding: 'utf8' }).trim()
  } catch {
    return '1.1.2'
  }
}

function walk(dir, base = dir, files = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) walk(full, base, files)
    else if (entry.isFile()) files.push(path.relative(base, full).replaceAll(path.sep, '/'))
  }
  return files.sort()
}

function copyDir(source, target) {
  fs.mkdirSync(target, { recursive: true })
  for (const entry of fs.readdirSync(source, { withFileTypes: true })) {
    const src = path.join(source, entry.name)
    const dst = path.join(target, entry.name)
    if (entry.isDirectory()) copyDir(src, dst)
    else if (entry.isFile()) fs.copyFileSync(src, dst)
  }
}

const version = readVersion()
const releaseDir = path.join(repoRoot, 'release', `Endfield-Studio-v${version}-win64-tauri`)

if (!skipAppBuild || !fs.existsSync(path.join(releaseDir, 'Endfield-Studio.exe'))) {
  const script = path.join(repoRoot, 'packaging', 'build_tauri_release.ps1')
  if (process.platform !== 'win32') {
    throw new Error('Building the Windows application payload currently requires Windows PowerShell.')
  }
  run('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script, '-Version', version], repoRoot)
}

if (!fs.existsSync(path.join(releaseDir, 'Endfield-Studio.exe'))) {
  throw new Error(`Application payload missing: ${releaseDir}`)
}

const payloadDir = path.join(appRoot, 'src-tauri', 'payload')
fs.rmSync(payloadDir, { recursive: true, force: true })
fs.mkdirSync(payloadDir, { recursive: true })
console.log(`\n=== Staging payload from ${releaseDir} ===`)
copyDir(releaseDir, payloadDir)

const files = walk(payloadDir).map((relative) => {
  const full = path.join(payloadDir, relative)
  const body = fs.readFileSync(full)
  return {
    path: relative,
    size: body.length,
    sha256: crypto.createHash('sha256').update(body).digest('hex'),
  }
})
const manifest = {
  version,
  generatedAt: new Date().toISOString(),
  files,
}
fs.writeFileSync(path.join(payloadDir, 'payload-manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`)
console.log(`payload files: ${files.length}`)

console.log('\n=== Building installer (no bundle) ===')
execSync('pnpm exec tauri build --no-bundle', { cwd: appRoot, stdio: 'inherit', shell: process.platform === 'win32' })
const builtInstaller = path.join(appRoot, 'src-tauri', 'target', 'release', 'endfield-studio-installer.exe')
if (process.platform === 'win32' && fs.existsSync(builtInstaller)) {
  const output = path.join(repoRoot, 'release', `Endfield-Studio-Installer-v${version}-win64.exe`)
  fs.copyFileSync(builtInstaller, output)
  console.log(`INSTALLER_WRITTEN ${output}`)
}
console.log('\nINSTALLER_BUILD_OK')
