$ErrorActionPreference = 'Stop'

function Query-Prometheus([string]$Expression) {
    $encoded = [Uri]::EscapeDataString($Expression)
    $response = Invoke-RestMethod "http://127.0.0.1:9090/api/v1/query?query=$encoded" -TimeoutSec 10
    if ($response.status -ne 'success') { throw "Query failed: $Expression" }
    return $response.data.result
}

$required = @('backend', 'frontend', 'postgres', 'prometheus', 'grafana')
$expected = @($required + 'minishop')
$ids = @{}
foreach ($id in (docker ps -q --filter label=com.docker.compose.project=mca-major-project-1)) {
    $container = docker inspect $id | ConvertFrom-Json
    $service = $container.Config.Labels.'com.docker.compose.service'
    if ($expected -contains $service) { $ids[$service] = $container.Id }
}
if ($ids.Count -ne 6) { throw 'Expected six running MCA service identities' }
$targets = (Invoke-RestMethod 'http://127.0.0.1:9090/api/v1/targets' -TimeoutSec 10).data.activeTargets
$target = @($targets | Where-Object { $_.labels.job -eq 'docker-containers' })
if ($target.Count -ne 1 -or $target[0].health -ne 'up') { throw 'Collector target is not UP' }
$selector = '{job="docker-containers"}'
$expressions = @{
    cpu_percent = 'aiops_container_cpu_percent' + $selector
    cpu_seconds = 'aiops_container_cpu_usage_seconds_total' + $selector
    cpu_cores_rate = 'rate(aiops_container_cpu_usage_seconds_total' + $selector + '[2m])'
    memory_bytes = 'aiops_container_memory_usage_bytes' + $selector
    working_set_bytes = 'aiops_container_memory_working_set_bytes' + $selector
    age_seconds = 'time() - aiops_container_sample_timestamp_seconds' + $selector
    collection_success = 'aiops_container_collection_success' + $selector
}
$summary = @{}
foreach ($service in $expected) { $summary[$service] = [ordered]@{ service=$service; id=$ids[$service] } }
foreach ($entry in $expressions.GetEnumerator()) {
    $rows = @(Query-Prometheus $entry.Value)
    if ($rows.Count -ne 6) { throw "Expected six series: $($entry.Key)" }
    $seen = @{}
    foreach ($row in $rows) {
        $service = $row.metric.service
        if ($expected -notcontains $service -or $seen.ContainsKey($service) -or
            $row.metric.project -ne 'mca-major-project-1' -or $row.metric.id -ne $ids[$service]) {
            throw "Invalid/duplicate identity: $($entry.Key)"
        }
        $seen[$service] = $true
        $value = [double]::Parse($row.value[1], [Globalization.CultureInfo]::InvariantCulture)
        if ([double]::IsNaN($value) -or [double]::IsInfinity($value) -or $value -lt 0) { throw 'Invalid measurement' }
        if ($entry.Key -eq 'memory_bytes' -and $value -le 0) { throw 'RAM measurement missing' }
        if ($entry.Key -eq 'age_seconds' -and $value -gt 60) { throw 'Collection stale' }
        if ($entry.Key -eq 'collection_success' -and $value -ne 1) { throw 'Collection unsuccessful' }
        $summary[$service][$entry.Key] = [Math]::Round($value, 4)
    }
}
foreach ($service in $expected) {
    if ($summary[$service].working_set_bytes -gt $summary[$service].memory_bytes) { throw 'Working set exceeds usage' }
}
$up = @(Query-Prometheus ('aiops_collector_up' + $selector))
if ($up.Count -ne 1 -or $up[0].value[1] -ne '1') { throw 'Collector not successful' }
$end = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$start = $end - 120
$query = [Uri]::EscapeDataString('aiops_container_sample_timestamp_seconds' + $selector)
$history = (Invoke-RestMethod "http://127.0.0.1:9090/api/v1/query_range?query=$query&start=$start&end=$end&step=15s" -TimeoutSec 10).data.result
if (@($history).Count -ne 6) { throw 'History missing' }
foreach ($series in $history) {
    if (@($series.values | ForEach-Object { $_[1] } | Select-Object -Unique).Count -lt 2) {
        throw 'Need at least two advancing collection timestamps per service'
    }
}
[pscustomobject]@{
    target = $target[0].scrapeUrl
    health = $target[0].health
    samplesAdvance = $true
    services = @($expected | ForEach-Object { [pscustomobject]$summary[$_] })
    existingTargets = @($targets | Select-Object @{n='job';e={$_.labels.job}},health)
} | ConvertTo-Json -Depth 5
