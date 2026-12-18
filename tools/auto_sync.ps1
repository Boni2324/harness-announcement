# Hidden scheduled-task entry point for the local harness archive.
# Authentication stays outside every repository in ~/.config/harness-github/token.
$ErrorActionPreference = 'Stop'
$python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe' }
$logDir = Join-Path $env:USERPROFILE '.config\harness-github'
$log = Join-Path $logDir 'sync.log'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
try {
    $env:PYTHONIOENCODING = 'utf-8'
    $output = & $python (Join-Path $PSScriptRoot 'harness_sync.py') sync --message 'sync: automatic harness snapshot' 2>&1
    $code = $LASTEXITCODE
    $entry = "[$stamp] exit=$code`n$($output -join "`n")`n"
    Add-Content -LiteralPath $log -Value $entry -Encoding UTF8
    if ($code -ne 0) { exit $code }
} catch {
    Add-Content -LiteralPath $log -Value "[$stamp] wrapper-error: $($_.Exception.Message)`n" -Encoding UTF8
    exit 1
}
