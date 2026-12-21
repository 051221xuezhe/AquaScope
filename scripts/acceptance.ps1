#Requires -Version 5.1
<#
.SYNOPSIS
    真实验收：对六张样图与八张纯负样本调用 POST /api/predict，核对接口契约并记录误检。

.DESCRIPTION
    需要先启动服务（scripts\start.ps1 -Mode demo）。脚本会：
      1) 读取 /api/health，确认 model_loaded=true（未加载时默认中止，-AllowUnready 可强制继续）；
      2) 逐张上传 samples/positives 六张样图，校验响应字段、计数一致性、坐标边界、id 唯一、分数阈值；
      3) 逐张上传 samples/negatives 八张纯负样本，按图片编号记录误检框；
      4) 检查 400 / 415 / 422 错误路径；
      5) 可选 -WithBrowser：用 Playwright 核对页面计数与接口计数一致；
      6) 输出 docs\acceptance\auto-report.json 与 auto-report.md。

.PARAMETER WithBrowser
    额外运行前端端到端验收（页面计数核对）。需要前端已启动且 npm 依赖已安装。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\acceptance.ps1 -WithBrowser
#>
[CmdletBinding()]
param(
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [string]$FrontendUrl = 'http://127.0.0.1:5173',
    [string]$OutDir = '',
    [switch]$WithBrowser,
    [switch]$AllowUnready,
    [int]$TimeoutSeconds = 300
)

. "$PSScriptRoot\lib\common.ps1"

$repo = Get-RepoRoot
if (-not $OutDir) { $OutDir = Join-Path $repo 'docs\acceptance' }
New-DirectoryIfMissing -Path $OutDir
$manifestPath = Join-Path $repo 'samples\manifest.json'
if (-not (Test-Path -LiteralPath $manifestPath)) {
    Write-Err "缺少样图清单：$manifestPath（先运行 python tools\make_samples.py）"
    exit 1
}
$manifest = @(Read-JsonFile -Path $manifestPath)
$npm = Resolve-Npm

Add-Type -AssemblyName System.Net.Http
$script:httpClient = New-Object System.Net.Http.HttpClient
$script:httpClient.Timeout = [System.TimeSpan]::FromSeconds($TimeoutSeconds)

function Send-Predict {
    param(
        [byte[]]$Bytes,
        [string]$FileName,
        [string]$ContentType = 'image/png'
    )
    $multipart = New-Object System.Net.Http.MultipartFormDataContent
    $filePart = New-Object System.Net.Http.ByteArrayContent -ArgumentList @(, $Bytes)
    $filePart.Headers.ContentType = [System.Net.Http.Headers.MediaTypeHeaderValue]::Parse($ContentType)
    $multipart.Add($filePart, 'file', $FileName)
    $stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
    $status = 0
    $body = ''
    $requestId = $null
    try {
        $response = $script:httpClient.PostAsync("$BaseUrl/api/predict", $multipart).Result
        $status = [int]$response.StatusCode
        $body = $response.Content.ReadAsStringAsync().Result
        $values = $null
        if ($response.Headers.TryGetValues('X-Request-ID', [ref]$values)) { $requestId = @($values)[0] }
        $response.Dispose()
    }
    catch {
        $body = "请求失败：$($_.Exception.Message)"
    }
    finally {
        $stopwatch.Stop()
        $multipart.Dispose()
    }
    $json = $null
    if ($body) {
        try { $json = $body | ConvertFrom-Json } catch { $json = $null }
    }
    return [pscustomobject]@{
        Status = $status
        Body = $body
        Json = $json
        Ms = [math]::Round($stopwatch.Elapsed.TotalMilliseconds)
        RequestId = $requestId
    }
}

function Test-PredictionContract {
    <#
      .SYNOPSIS 校验响应是否符合 docs/api/README.md 的约定，返回问题列表。
    #>
    param($Payload)
    $problems = @()
    if ($null -eq $Payload) { return @('响应不是合法 JSON') }
    foreach ($field in @('width', 'height', 'threshold', 'boxes', 'target_count', 'non_target_count')) {
        if ($Payload.PSObject.Properties.Name -notcontains $field) { $problems += "缺少字段 $field" }
    }
    if ($problems.Count -gt 0) { return $problems }

    $width = [double]$Payload.width
    $height = [double]$Payload.height
    if ($width -le 0 -or $height -le 0) { $problems += '宽高必须为正数' }
    $threshold = [double]$Payload.threshold
    if ($threshold -lt 0 -or $threshold -gt 1) { $problems += "threshold 超出 0..1：$threshold" }

    $boxes = @($Payload.boxes)
    $targets = @($boxes | Where-Object { $_.label -eq 'target' }).Count
    $others = @($boxes | Where-Object { $_.label -eq 'non-target' }).Count
    if ($targets -ne [int]$Payload.target_count) { $problems += "target_count=$($Payload.target_count) 与框数 $targets 不一致" }
    if ($others -ne [int]$Payload.non_target_count) { $problems += "non_target_count=$($Payload.non_target_count) 与框数 $others 不一致" }
    if ($targets + $others -ne $boxes.Count) { $problems += '存在既非 target 也非 non-target 的框' }

    $ids = @()
    foreach ($box in $boxes) {
        if ($null -eq $box.id -or [int]$box.id -le 0) { $problems += '框 id 必须为正整数' }
        else { $ids += [int]$box.id }
        if ($box.label -notin @('target', 'non-target')) { $problems += "非法 label：$($box.label)" }
        $score = [double]$box.score
        if ($score -lt 0 -or $score -gt 1) { $problems += "框 $($box.id) 分数越界：$score" }
        if ($score + 1e-9 -lt $threshold) { $problems += "框 $($box.id) 分数 $score 低于阈值 $threshold" }
        $coords = @($box.xyxy)
        if ($coords.Count -ne 4) { $problems += "框 $($box.id) 坐标不是 4 个数"; continue }
        $x1 = [double]$coords[0]; $y1 = [double]$coords[1]; $x2 = [double]$coords[2]; $y2 = [double]$coords[3]
        if ($x1 -lt 0 -or $y1 -lt 0 -or $x2 -gt $width + 0.5 -or $y2 -gt $height + 0.5) {
            $problems += "框 $($box.id) 超出图片边界"
        }
        if ($x1 -ge $x2 -or $y1 -ge $y2) { $problems += "框 $($box.id) 的 左/上 不小于 右/下" }
        if ($box.label -eq 'target' -and $box.class_name -and $null -eq $box.class_score) {
            $problems += "框 $($box.id) 有 class_name 但缺少 class_score"
        }
        if ($box.label -eq 'non-target' -and ($null -ne $box.class_name -or $null -ne $box.class_score)) {
            $problems += "干扰框 $($box.id) 不应带分类字段"
        }
        if ($null -ne $box.verifier -and $box.label -ne 'target') {
            $problems += "干扰框 $($box.id) 不应带 verifier"
        }
    }
    if (($ids | Sort-Object -Unique).Count -ne $ids.Count) { $problems += '框 id 不唯一' }
    return $problems
}

# ---------------------------------------------------------------------------
# 1. 健康检查
# ---------------------------------------------------------------------------
Write-Title '真实验收（接口 + 页面计数）'
Write-Info "接口：$BaseUrl"
Write-Info "前端：$FrontendUrl"
Write-Info "清单：$manifestPath（$($manifest.Count) 张）"

$health = Get-HttpJson -Url "$BaseUrl/api/health" -TimeoutSec 10
if (-not $health) {
    Write-Err "无法访问 $BaseUrl/api/health，请先运行 scripts\start.ps1 -Mode demo -Detach"
    exit 1
}
Write-Info "健康检查：status=$($health.status)，model_loaded=$($health.model_loaded)，device=$($health.device)"
if (-not $health.model_loaded) {
    if (-not $AllowUnready) {
        Write-Err 'model_loaded=false：真实权重未加载，无法做真实验收'
        Write-Info '先运行 scripts\setup.ps1 -Mode demo 还原权重，再 scripts\start.ps1 -Mode demo -Detach'
        Write-Info '若只想验证错误路径（503），可加 -AllowUnready'
        exit 1
    }
    Write-Warn '按 -AllowUnready 继续：所有预测预期返回 503，仅验证错误路径'
}

# ---------------------------------------------------------------------------
# 2. 六张样图 + 八张负样本
# ---------------------------------------------------------------------------
$rows = @()
$problems = @()
$byId = @{}
foreach ($item in $manifest) {
    $relative = [string]$item.file
    $full = Join-Path $repo $relative
    if (-not (Test-Path -LiteralPath $full)) {
        $problems += "$($item.id)：缺少文件 $relative"
        continue
    }
    $bytes = [System.IO.File]::ReadAllBytes($full)
    $result = Send-Predict -Bytes $bytes -FileName ([System.IO.Path]::GetFileName($full))
    $issues = @()
    if ($result.Status -eq 200) {
        $issues = @(Test-PredictionContract -Payload $result.Json)
    }
    elseif ($AllowUnready) {
        $issues = @()
    }
    else {
        $issues = @("HTTP $($result.Status)：$($result.Body)")
    }
    foreach ($issue in $issues) { $problems += "$($item.id)：$issue" }

    $payload = $result.Json
    $boxCount = if ($payload) { @($payload.boxes).Count } else { $null }
    $row = [ordered]@{
        id = [string]$item.id
        kind = [string]$item.kind
        source = [string]$item.source
        file = $relative
        status = $result.Status
        width = if ($payload) { $payload.width } else { $null }
        height = if ($payload) { $payload.height } else { $null }
        threshold = if ($payload) { $payload.threshold } else { $null }
        targets = if ($payload) { $payload.target_count } else { $null }
        non_targets = if ($payload) { $payload.non_target_count } else { $null }
        boxes = $boxCount
        ms = $result.Ms
        request_id = $result.RequestId
        truth_targets = if ($null -ne $item.truth) { $item.truth.targets } else { $null }
        issues = @($issues)
    }
    $rows += [pscustomobject]$row
    $byId[[string]$item.id] = $row

    if ($item.kind -eq 'negative') {
        $mark = if ($result.Status -eq 200 -and $boxCount -gt 0) { '误检' } else { '无框' }
        Write-Info "$($item.id)：HTTP $($result.Status)，框 $boxCount（$mark）"
    }
    else {
        Write-Info "$($item.id)：HTTP $($result.Status)，目标 $($row.targets)，干扰 $($row.non_targets)，$($row.ms) ms"
    }
}

# ---------------------------------------------------------------------------
# 3. 错误路径
# ---------------------------------------------------------------------------
$errorCases = @()
function Add-ErrorCase {
    param([string]$Name, [byte[]]$Bytes, [string]$FileName, [string]$ContentType, [int[]]$Expected)
    $result = Send-Predict -Bytes $Bytes -FileName $FileName -ContentType $ContentType
    $ok = $Expected -contains $result.Status
    $hasCounts = $false
    if ($result.Json) {
        $hasCounts = ($result.Json.PSObject.Properties.Name -contains 'target_count') -or
                     ($result.Json.PSObject.Properties.Name -contains 'non_target_count')
    }
    $detail = if ($result.Json) { [string]$result.Json.detail } else { '' }
    $script:errorCases += [pscustomobject]@{
        name = $Name; expected = ($Expected -join '/'); actual = $result.Status
        detail = $detail; passed = $ok; leaked_counts = $hasCounts; request_id = $result.RequestId
    }
    if ($ok -and -not $hasCounts) { Write-Ok "$Name：HTTP $($result.Status)（符合预期）" }
    elseif ($ok) { Write-Err "$Name：HTTP $($result.Status)，但错误体包含计数字段"; $script:problems += "$Name：错误体泄漏计数" }
    else { Write-Err "$Name：期望 $($Expected -join '/')，实际 HTTP $($result.Status)"; $script:problems += "$Name：状态码不符" }
}

$brokenPng = [byte[]](0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A) + [byte[]](1..40)
$gif = [System.Text.Encoding]::ASCII.GetBytes('GIF89a') + [byte[]](1..40)
if (-not $AllowUnready) {
    Add-ErrorCase -Name '损坏 PNG' -Bytes $brokenPng -FileName 'broken.png' -ContentType 'image/png' -Expected @(400)
    Add-ErrorCase -Name '不支持的 GIF' -Bytes $gif -FileName 'x.gif' -ContentType 'image/gif' -Expected @(415)
    Add-ErrorCase -Name '空文件' -Bytes ([byte[]]@()) -FileName 'empty.png' -ContentType 'image/png' -Expected @(400, 422)
}

# ---------------------------------------------------------------------------
# 4. 页面计数核对（可选）
# ---------------------------------------------------------------------------
$browser = [ordered]@{ requested = [bool]$WithBrowser; status = 'skipped'; detail = '' }
if ($WithBrowser) {
    if (-not $npm) {
        $browser.status = 'skipped'
        $browser.detail = '未找到 npm'
    }
    elseif (-not (Get-HttpStatus -Url "$FrontendUrl/" -TimeoutSec 5)) {
        $browser.status = 'failed'
        $browser.detail = "前端不可访问：$FrontendUrl"
        $problems += '页面计数核对：前端不可访问'
    }
    else {
        Write-Step '页面计数核对（Playwright 真实验收用例）'
        $env:AQUASCOPE_ACCEPTANCE_URL = $FrontendUrl
        $env:AQUASCOPE_REAL_STACK = '1'
        $env:AQUASCOPE_API_BASE = $BaseUrl
        Push-Location (Join-Path $repo 'frontend')
        try {
            & $npm run e2e:acceptance | Out-Host
            $browserCode = $LASTEXITCODE
        }
        finally {
            Pop-Location
        }
        $browser.status = if ($browserCode -eq 0) { 'passed' } else { 'failed' }
        $browser.detail = "playwright 退出码 $browserCode"
        if ($browserCode -ne 0) { $problems += '页面计数核对：Playwright 用例未通过' }
    }
}

# ---------------------------------------------------------------------------
# 5. 汇总与报告
# ---------------------------------------------------------------------------
$positives = @($rows | Where-Object { $_.kind -eq 'positive' })
$negatives = @($rows | Where-Object { $_.kind -eq 'negative' })
$targetSum = ($positives | Measure-Object -Property targets -Sum).Sum
$otherSum = ($positives | Measure-Object -Property non_targets -Sum).Sum
$negativeWithBoxes = @($negatives | Where-Object { $_.status -eq 200 -and [int]$_.boxes -gt 0 })
$falseBoxes = ($negatives | Measure-Object -Property boxes -Sum).Sum

$report = [ordered]@{
    generated_at = (Get-Date).ToString('o')
    base_url = $BaseUrl
    frontend_url = $FrontendUrl
    commit = (& git -C $repo rev-parse --short HEAD 2>$null | Out-String).Trim()
    health = [ordered]@{
        status = $health.status; model_loaded = $health.model_loaded
        device = $health.device; models = @($health.models)
    }
    samples = $rows
    error_cases = $errorCases
    browser_check = $browser
    summary = [ordered]@{
        positives = $positives.Count
        negatives = $negatives.Count
        targets = $targetSum
        non_targets = $otherSum
        negative_images_with_boxes = $negativeWithBoxes.Count
        false_boxes = $falseBoxes
        problems = @($problems)
    }
}
$jsonPath = Join-Path $OutDir 'auto-report.json'
Write-Utf8File -Path $jsonPath -Content ($report | ConvertTo-Json -Depth 8)

$lines = New-Object System.Collections.Generic.List[string]
$lines.Add('# 真实验收记录（自动生成）')
$lines.Add('')
$lines.Add("- 时间：$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))")
$lines.Add("- 提交：$($report.commit)")
$lines.Add("- 接口：$BaseUrl")
$lines.Add("- 前端：$FrontendUrl")
$lines.Add("- 模型：model_loaded=$($health.model_loaded)，device=$($health.device)")
$lines.Add('')
$lines.Add('## 六张样图')
$lines.Add('')
$lines.Add('| 编号 | 来源 | 尺寸 | 目标数 | 干扰数 | 框数 | 耗时 | 校验 |')
$lines.Add('|---|---|---|---:|---:|---:|---:|---|')
foreach ($row in $positives) {
    $verdict = if ($row.issues.Count -eq 0) { '通过' } else { '见问题清单' }
    $lines.Add("| $($row.id) | $($row.source) | $($row.width)×$($row.height) | $($row.targets) | $($row.non_targets) | $($row.boxes) | $($row.ms) ms | $verdict |")
}
$lines.Add('')
$lines.Add("合计：目标 $targetSum 个，干扰 $otherSum 个。")
$lines.Add('')
$lines.Add('## 八张纯负样本（真值 0）')
$lines.Add('')
$lines.Add('| 编号 | 误检框数 | 说明 |')
$lines.Add('|---|---:|---|')
foreach ($row in $negatives) {
    $note = if ([int]$row.boxes -gt 0) { "误检：$($row.targets) 个 target / $($row.non_targets) 个 non-target" } elseif ($row.status -ne 200) { "HTTP $($row.status)" } else { '无框' }
    $lines.Add("| $($row.id) | $($row.boxes) | $note |")
}
$lines.Add('')
$lines.Add("合计：$($negativeWithBoxes.Count)/$($negatives.Count) 张出现误检，共 $falseBoxes 个框。")
$lines.Add('')
$lines.Add('## 错误路径')
$lines.Add('')
$lines.Add('| 场景 | 期望 | 实际 | 错误体含计数 | 结论 |')
$lines.Add('|---|---:|---:|---|---|')
foreach ($case in $errorCases) {
    $verdict = if ($case.passed -and -not $case.leaked_counts) { '通过' } else { '失败' }
    $lines.Add("| $($case.name) | $($case.expected) | $($case.actual) | $(if ($case.leaked_counts) { '是' } else { '否' }) | $verdict |")
}
$lines.Add('')
$lines.Add('## 页面计数核对')
$lines.Add('')
$lines.Add("- 状态：$($browser.status)")
$lines.Add("- 说明：$($browser.detail)")
$lines.Add('')
if ($problems.Count -gt 0) {
    $lines.Add('## 问题清单（需负责人确认）')
    $lines.Add('')
    foreach ($problem in $problems) { $lines.Add("- $problem") }
}
$mdPath = Join-Path $OutDir 'auto-report.md'
Write-Utf8File -Path $mdPath -Content (($lines -join [Environment]::NewLine) + [Environment]::NewLine)

Write-Title '验收结论'
Write-Info "六张样图：目标 $targetSum 个，干扰 $otherSum 个"
Write-Info "八张负样本：$($negativeWithBoxes.Count)/$($negatives.Count) 张出现误检，共 $falseBoxes 个框"
Write-Info "页面计数核对：$($browser.status)"
Write-Info "报告：$mdPath"
Write-Info "JSON：$jsonPath"
if ($problems.Count -gt 0) {
    Write-Err "发现 $($problems.Count) 个问题，请按报告逐条确认"
    exit 1
}
Write-Ok '全部检查通过'
exit 0
