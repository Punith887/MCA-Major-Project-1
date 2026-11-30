# Static validation only: never contacts the Docker daemon or starts/builds images.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$emptyEnv = [IO.Path]::GetTempFileName()
$names = @('POSTGRES_DB', 'POSTGRES_USER', 'POSTGRES_PASSWORD', 'SECRET_KEY', 'COMPOSE_PROJECT_NAME')
$saved = @{}
foreach ($name in $names) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
function Assert-Config($condition, $message) {
    if (-not $condition) { throw $message }
}
try {
    # Synthetic values only; never load or print a real .env or rendered configuration.
    $env:POSTGRES_DB = 'validation'
    $env:POSTGRES_USER = 'validation'
    $env:POSTGRES_PASSWORD = 'validation-only'
    $env:SECRET_KEY = 'validation-only-secret-with-at-least-32-characters'
    $env:COMPOSE_PROJECT_NAME = 'mca-major-project-1'
    $rendered = & docker compose --env-file $emptyEnv -f (Join-Path $root 'compose.gcp.yml') config --format json
    Assert-Config ($LASTEXITCODE -eq 0) 'Compose configuration validation failed'
    $config = ($rendered -join "`n") | ConvertFrom-Json
    Assert-Config ($config.name -eq 'mca-major-project-1') 'Incorrect project scope'
    foreach ($entry in $config.services.PSObject.Properties) {
        $service = $entry.Value
        foreach ($port in $service.ports) {
            Assert-Config ($port.host_ip -eq '127.0.0.1') 'Non-loopback published port'
        }
        Assert-Config ($service.image -match ':[^:]+$' -and $service.image -notmatch ':latest$') 'Unpinned service image'
        Assert-Config ($service.mem_limit -and $service.cpus -and $service.pids_limit) 'Missing resource limit'
    }
    foreach ($name in @('postgres', 'prometheus', 'node-exporter', 'docker-stats-broker', 'docker-stats-collector')) {
        Assert-Config (-not $config.services.$name.ports) "Internal service publishes ports: $name"
    }
    Assert-Config ($config.networks.data.internal -and $config.networks.monitoring.internal) 'Internal network missing'
    $backend = $config.services.backend
    Assert-Config ($backend.environment.HOST_METRICS_PROVIDER -eq 'node-exporter') 'Incorrect Linux provider'
    Assert-Config ($backend.environment.INSIGHT_PROVIDER -eq 'deterministic') 'Gemini enabled'
    Assert-Config ($backend.environment.PREDICTIVE_MONITOR_ENABLED -eq 'false') 'Automatic prediction enabled'
    Assert-Config (-not $backend.command) 'Backend migration startup overridden'
    $dockerfile = Get-Content (Join-Path $PSScriptRoot 'Dockerfile.backend') -Raw
    Assert-Config ($dockerfile.Contains('COPY backend/alembic ./alembic')) 'Migration files omitted'
    Assert-Config ($dockerfile.Contains('alembic upgrade head && uvicorn')) 'Migration startup omitted'
    $exporter = $config.services.'node-exporter'
    Assert-Config ($exporter.command -contains '--path.procfs=/host/proc') 'Host procfs flag missing'
    $hostProc = @($exporter.volumes | Where-Object { $_.target -eq '/host/proc' })
    Assert-Config ($hostProc.Count -eq 1 -and $hostProc[0].source -eq '/proc' -and $hostProc[0].read_only) 'Host procfs mount incorrect'
    Assert-Config ($config.services.'docker-stats-broker'.network_mode -eq 'none') 'Broker has network access'
    $collectorMounts = $config.services.'docker-stats-collector'.volumes | ConvertTo-Json -Compress
    Assert-Config ($collectorMounts -notmatch 'docker.sock') 'Collector can access Docker socket'
    Write-Output 'PASS: Compose syntax, private ports/networks, provider defaults, resource limits, host procfs, broker isolation and migration startup.'
} finally {
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
    Remove-Item -LiteralPath $emptyEnv
}
