$ErrorActionPreference = 'Stop'
$repoRoot = $PSScriptRoot
$node = Get-Command node -ErrorAction SilentlyContinue
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (-not $node -or -not $npm) {
    throw 'Node.js 20.19+ and npm are required. Install Node.js and try again.'
}

Set-Location (Join-Path $repoRoot 'frontend')
if (-not (Test-Path 'node_modules')) {
    & $npm.Source install
}
& $npm.Source run dev
