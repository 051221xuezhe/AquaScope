#Requires -Version 5.1
<#
.SYNOPSIS
    一键自动检查：与 .github/workflows/ci.yml 对应，逐项执行并标注失败步骤。

.DESCRIPTION
    步骤：
      1) 后端接口测试（无显卡）：unittest discover -p test_prediction_api.py
      2) 前端组件测试：npm --prefix frontend run test
      3) 前端构建：npm --prefix frontend run build（vue-tsc + vite build）
      4) 端到端测试：Playwright（固定响应，不需要后端与显卡）
    任一步失败都会打印"[失败] 步骤 x/y"，跑完后返回退出码 1；报告写入 .runtime\ci-report.json。

.PARAMETER SimulateFailure
    仅供验收演练：强制指定步骤失败，证明"故意让测试失败时自动检查能报错"。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\ci.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\ci.ps1 -SimulateFailure e2e
#>
[CmdletBinding()]
param(
    [switch]$FailFast,
    [switch]$SkipE2E,
    [ValidateSet('none', 'backend', 'frontend-test', 'frontend-build', 'e2e')]
    [string]$SimulateFailure = 'none'
)

. "$PSScriptRoot\lib\common.ps1"

$repo = Get-RepoRoot
$runtime = Join-Path $repo '.runtime'
New-DirectoryIfMissing -Path $runtime
$frontendDir = Join-Path $repo 'frontend'
$python = Get-BackendPython -RepoRoot $repo
$npm = Resolve-Npm

if (-not $python) {
    Write-Err '虚拟环境不存在：.venv\Scripts\python.exe；请先运行 scripts\setup.ps1 -Mode test'
    exit 1
}
if (-not $npm) {
    Write-Err '未找到 npm，请安装 Node 20 以上'
    exit 1
}

$startedAll = Get-Date
$results = @()
$commit = $null
try { $commit = (& git -C $repo rev-parse --short HEAD 2>$null | Out-String).Trim() } catch { $commit = $null }

Write-Title 'AquaScope 自动检查'
Write-Info "仓库：$repo"
if ($commit) { Write-Info "提交：$commit" }
if ($SimulateFailure -ne 'none') {
    Write-Warn "演练模式：步骤 $SimulateFailure 将被强制失败（仅用于验收演示）"
}

$steps = @(
    [pscustomobject]@{
        Id = 'backend'; Name = '后端接口测试（无显卡）'
        Detail = 'unittest discover -p test_prediction_api.py'
        FilePath = $python
        Arguments = @('-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_prediction_api.py', '-v')
        WorkDir = $repo
    },
    [pscustomobject]@{
        Id = 'frontend-test'; Name = '前端组件测试'
        Detail = 'npm run test'
        FilePath = $npm
        Arguments = @('run', 'test')
        WorkDir = $frontendDir
    },
    [pscustomobject]@{
        Id = 'frontend-build'; Name = '前端构建'
        Detail = 'npm run build'
        FilePath = $npm
        Arguments = @('run', 'build')
        WorkDir = $frontendDir
    },
    [pscustomobject]@{
        Id = 'e2e'; Name = '端到端测试（固定响应）'
        Detail = 'playwright test'
        FilePath = $npm
        Arguments = @('run', 'e2e')
        WorkDir = $frontendDir
        Skip = [bool]$SkipE2E
    }
)

$total = @($steps | Where-Object { -not $_.Skip }).Count
$index = 0
foreach ($step in $steps) {
    if ($step.Skip) { continue }
    $index += 1
    Write-Title "[$index/$total] $($step.Name)（$($step.Detail)）"
    $stepStarted = Get-Date
    $status = 'passed'
    $message = ''
    try {
        if ($SimulateFailure -eq $step.Id) {
            throw "模拟失败（验收演练）：本步骤被主动标记为失败"
        }
        Push-Location $step.WorkDir
        try {
            & $step.FilePath @($step.Arguments) | Out-Host
            $code = $LASTEXITCODE
        }
        finally {
            Pop-Location
        }
        if ($null -eq $code) { $code = 0 }
        if ($code -ne 0) { throw "命令退出码 $code" }
    }
    catch {
        $status = 'failed'
        $message = $_.Exception.Message
    }
    $elapsed = ((Get-Date) - $stepStarted).TotalMilliseconds
    $results += [ordered]@{
        id = $step.Id; name = $step.Name; status = $status; detail = $step.Detail
        message = $message; seconds = [math]::Round($elapsed / 1000.0, 1)
    }
    if ($status -eq 'passed') {
        Write-Ok "步骤通过：$($step.Name)（$(Format-Elapsed -Milliseconds $elapsed)）"
    }
    else {
        Write-Err "步骤失败：$($step.Name)（$message，$(Format-Elapsed -Milliseconds $elapsed)）"
        Write-Info '失败截图/报告：frontend\test-results、frontend\playwright-report'
        if ($FailFast) {
            Write-Warn '按 -FailFast 提前结束，后续步骤未执行'
            break
        }
    }
}

$failed = @($results | Where-Object { $_.status -eq 'failed' })
$passed = @($results | Where-Object { $_.status -eq 'passed' })
$duration = ((Get-Date) - $startedAll).TotalSeconds

Write-Title '自动检查结果'
foreach ($result in $results) {
    $mark = if ($result.status -eq 'passed') { '[通过]' } else { '[失败]' }
    $color = if ($result.status -eq 'passed') { 'Green' } else { 'Red' }
    Write-Host ("  {0} {1}（{2} s）" -f $mark, $result.name, $result.seconds) -ForegroundColor $color
    if ($result.message) { Write-Host "         原因：$($result.message)" -ForegroundColor Red }
}

$report = [ordered]@{
    started_at = $startedAll.ToString('o')
    finished_at = (Get-Date).ToString('o')
    duration_seconds = [math]::Round($duration, 1)
    commit = $commit
    simulate_failure = $SimulateFailure
    passed = $passed.Count
    failed = $failed.Count
    steps = $results
}
$reportPath = Join-Path $runtime 'ci-report.json'
Write-Utf8File -Path $reportPath -Content ($report | ConvertTo-Json -Depth 6)

if ($failed.Count -gt 0) {
    Write-Err "检查失败：$($failed.Count)/$($results.Count) 个步骤失败，退出码 1"
    Write-Info "报告：$reportPath"
    exit 1
}
Write-Ok "全部 $($results.Count) 个步骤通过（总耗时 $(Format-Elapsed -Milliseconds ($duration * 1000))）"
Write-Info "报告：$reportPath"
exit 0
