[CmdletBinding()]
param(
    [string]$Container = 'docprep-ollama-demo',
    [string]$DockerContext = 'desktop-linux'
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$demoConfigPath = Join-Path $PSScriptRoot '.env'
if (Test-Path -LiteralPath $demoConfigPath) {
    foreach ($configLine in Get-Content -LiteralPath $demoConfigPath) {
        if ($configLine -match '^\s*(DEMO_OLLAMA_URL|DEMO_OLLAMA_MODEL)\s*=\s*(.*?)\s*$') {
            $settingName = $Matches[1]
            $settingValue = $Matches[2].Trim().Trim([char[]]@(34, 39))
            if (-not [Environment]::GetEnvironmentVariable($settingName, 'Process')) {
                [Environment]::SetEnvironmentVariable($settingName, $settingValue, 'Process')
            }
        }
    }
}
if (-not $env:DEMO_OLLAMA_URL) { $env:DEMO_OLLAMA_URL = 'http://127.0.0.1:11434' }
if (-not $env:DEMO_OLLAMA_MODEL) { $env:DEMO_OLLAMA_MODEL = 'qwen2.5:7b' }

$running = & docker --context $DockerContext inspect --format '{{.State.Running}}' $Container 2>$null
if ($LASTEXITCODE) { throw "Khong tim thay container $Container. Hay mo Docker Desktop va kiem tra container Ollama." }
if ($running -ne 'true') {
    & docker --context $DockerContext start $Container
    if ($LASTEXITCODE) { throw 'Khong khoi dong duoc Ollama. Kiem tra Docker Desktop.' }
}

$ready = $false
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    try {
        $catalog = Invoke-RestMethod "$($env:DEMO_OLLAMA_URL.TrimEnd('/'))/api/tags" -TimeoutSec 2
        $ready = $true
        break
    } catch { Start-Sleep -Seconds 1 }
}
if (-not $ready) { throw "Chua ket noi duoc Ollama tai $env:DEMO_OLLAMA_URL." }
if ($env:DEMO_OLLAMA_MODEL -notin @($catalog.models.name)) {
    throw "Ollama chua cai model $env:DEMO_OLLAMA_MODEL. Model hien co: $($catalog.models.name -join ', ')."
}
Write-Host "Dang nap model $env:DEMO_OLLAMA_MODEL truoc khi mo demo..."
$warmupBody = @{ model = $env:DEMO_OLLAMA_MODEL; stream = $false; keep_alive = '2m'; options = @{ num_ctx = 4096 } } | ConvertTo-Json -Compress
try {
    Invoke-RestMethod "$($env:DEMO_OLLAMA_URL.TrimEnd('/'))/api/generate" -Method Post -ContentType 'application/json' -Body $warmupBody -TimeoutSec 180 | Out-Null
} catch { throw "Khong nap duoc model local: $($_.Exception.Message)" }
Write-Host "Ollama local: $env:DEMO_OLLAMA_MODEL"
Write-Host 'Demo: http://127.0.0.1:4180 (Ctrl+C de dung giao dien; Ollama tiep tuc chay).'
Push-Location $repoRoot
try {
    & node 'demo/adaptive-chat/server.mjs'
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
} finally { Pop-Location }
