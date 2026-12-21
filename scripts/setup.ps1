#Requires -Version 5.1
<#
.SYNOPSIS
    AquaScope 环境复现：版本检查、按现有锁文件安装依赖、还原权重、显卡自检。

.DESCRIPTION
    复用仓库现有的依赖锁文件，不另外维护一套版本：
      - 普通测试环境：backend/requirements-lock.txt（无 torch、无显卡）
      - 显卡演示环境：requirements.txt（CPU torch）或 requirements-cu126.txt（CUDA 12.6）
    权重由 models/routed-parts/restore.py 拼接并校验 SHA-256，不经过 Git LFS。

.PARAMETER Mode
    test  普通测试环境：只装接口依赖，不还原权重，不要求显卡。
    demo  演示环境：装推理依赖并还原权重；默认 CPU，-Cuda 时安装 cu126 版本。
    auto  只做检查与基础安装（不还原权重）。

.PARAMETER Cuda
    仅 demo 模式有效：安装 requirements-cu126.txt 并在自检中要求 CUDA 可用。

.PARAMETER SkipInstall
    跳过 uv venv / uv pip install，只做检查（适合演示前快速复查）。

.PARAMETER SkipWeights
    demo 模式下跳过权重还原。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Mode test

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Mode demo -Cuda
#>
[CmdletBinding()]
param(
    [ValidateSet('auto', 'test', 'demo')]
    [string]$Mode = 'auto',
    [switch]$Cuda,
    [switch]$SkipInstall,
    [switch]$SkipWeights,
    [switch]$SkipGpuCheck
)

. "$PSScriptRoot\lib\common.ps1"

$repo = Get-RepoRoot
$runtime = Join-Path $repo '.runtime'
$logs = Join-Path $runtime 'logs'
New-DirectoryIfMissing -Path $runtime
New-DirectoryIfMissing -Path $logs

$report = [ordered]@{
    started_at = (Get-Date).ToString('o')
    repo       = $repo
    mode       = $Mode
    cuda       = [bool]$Cuda
    checks     = @()
    warnings   = @()
    errors     = @()
}
$script:hasError = $false

function Add-Check {
    param([string]$Name, [string]$Status, [string]$Detail)
    $report.checks += [ordered]@{ name = $Name; status = $Status; detail = $Detail }
    switch ($Status) {
        'ok' { Write-Ok "$Name：$Detail" }
        'warn' {
            Write-Warn "$Name：$Detail"
            $report.warnings += "$Name：$Detail"
        }
        'error' {
            Write-Err "$Name：$Detail"
            $report.errors += "$Name：$Detail"
            $script:hasError = $true
        }
        default { Write-Info "$Name：$Detail" }
    }
}

function Test-VersionAtLeast {
    param([string]$Actual, [string]$Minimum)
    if (-not $Actual) { return $false }
    try {
        $clean = [regex]::Match($Actual, '\d+(\.\d+){0,3}').Value
        if (-not $clean) { return $false }
        return ([version]$clean -ge [version]$Minimum)
    }
    catch { return $false }
}

function Invoke-External {
    <#
      .SYNOPSIS 执行外部命令并返回退出码，输出实时打印。
    #>
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [Parameter(Mandatory)][string[]]$Arguments,
        [string]$WorkingDirectory = $repo
    )
    Push-Location $WorkingDirectory
    try {
        & $FilePath @Arguments | Out-Host
        return [int]$LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}

Write-Title "AquaScope 环境复现（模式：$Mode）"
Write-Info "仓库：$repo"
Write-Info "主机：$([System.Environment]::OSVersion.VersionString) / PowerShell $($PSVersionTable.PSVersion)"
Write-Info "时间：$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
if ($Cuda -and $Mode -ne 'demo') {
    Write-Warn '-Cuda 只在 demo 模式下生效，本次忽略'
    $Cuda = $false
}

# ---------------------------------------------------------------------------
# 1. 工具链
# ---------------------------------------------------------------------------
Write-Step '检查 Python 3.12 / uv / Node / npm'
$uv = Get-Command uv -ErrorAction SilentlyContinue
$python312 = $null
if ($uv) {
    try {
        $found = & $uv.Source python find 3.12 2>$null
        if ($LASTEXITCODE -eq 0 -and $found) { $python312 = ([string]$found).Trim() }
    }
    catch { $python312 = $null }
}
if (-not $python312) {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $output = & $pyLauncher.Source -3.12 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $output) { $python312 = ([string]$output).Trim() }
        }
        catch { $python312 = $null }
    }
}
if ($python312 -and (Test-Path -LiteralPath $python312)) {
    Add-Check 'Python 3.12' 'ok' "$python312"
}
else {
    Add-Check 'Python 3.12' 'error' '未找到 Python 3.12；执行 `uv python install 3.12` 后重试'
}

$uvVersion = $null
if ($uv) {
    $raw = (& $uv.Source --version 2>$null | Out-String)
    $m = [regex]::Match($raw, '(\d+\.\d+\.\d+)')
    if ($m.Success) { $uvVersion = $m.Groups[1].Value }
}
if ($uvVersion -and (Test-VersionAtLeast -Actual $uvVersion -Minimum '0.4.0')) {
    Add-Check 'uv' 'ok' $uvVersion
}
else {
    Add-Check 'uv' 'error' '未安装 uv 或版本低于 0.4；参考 https://docs.astral.sh/uv/'
}

$node = Get-NodePath
$nodeVersion = Get-NodeVersion -NodePath $node
if ($node -and $nodeVersion -and (Test-VersionAtLeast -Actual $nodeVersion -Minimum '20.0.0')) {
    Add-Check 'Node.js' 'ok' "v$nodeVersion（$node）"
}
elseif ($nodeVersion) {
    Add-Check 'Node.js' 'error' "v$nodeVersion 过低，前端要求 Node 20 以上"
}
else {
    Add-Check 'Node.js' 'error' '未找到 node；安装 Node 20 LTS 后重试'
}

$npm = Resolve-Npm
if ($npm) {
    $npmVersion = (& $npm --version 2>$null | Out-String).Trim()
    Add-Check 'npm' 'ok' "$npmVersion（$npm）"
}
else {
    Add-Check 'npm' 'error' '未找到 npm（随 Node 安装）'
}

# ---------------------------------------------------------------------------
# 2. 锁文件
# ---------------------------------------------------------------------------
Write-Step '检查依赖锁文件'
$locks = @(
    @{ Name = '后端接口锁'; Path = 'backend\requirements-lock.txt' },
    @{ Name = '推理锁'; Path = 'requirements-lock.txt' },
    @{ Name = 'CUDA 依赖'; Path = 'requirements-cu126.txt' },
    @{ Name = '前端锁'; Path = 'frontend\package-lock.json' }
)
foreach ($lock in $locks) {
    $full = Join-Path $repo $lock.Path
    if (Test-Path -LiteralPath $full) {
        Add-Check $lock.Name 'ok' "$($lock.Path) 存在"
    }
    else {
        Add-Check $lock.Name 'warn' "缺少 $($lock.Path)；安装时会重新解析依赖"
    }
}

# ---------------------------------------------------------------------------
# 3. 虚拟环境与依赖
# ---------------------------------------------------------------------------
$venvPython = Join-Path $repo '.venv\Scripts\python.exe'
if (-not $SkipInstall) {
    Write-Step '准备 Python 虚拟环境（uv venv --python 3.12 .venv）'
    if (Test-Path -LiteralPath $venvPython) {
        Add-Check '虚拟环境' 'ok' '.venv 已存在，直接复用'
    }
    elseif ($uv -and $python312) {
        $code = Invoke-External -FilePath $uv.Source -Arguments @('venv', '--python', '3.12', '.venv')
        if ($code -eq 0 -and (Test-Path -LiteralPath $venvPython)) {
            Add-Check '虚拟环境' 'ok' '.venv 创建完成'
        }
        else {
            Add-Check '虚拟环境' 'error' "uv venv 失败（退出码 $code）"
        }
    }
    else {
        Add-Check '虚拟环境' 'error' '缺少 uv 或 Python 3.12，无法创建 .venv'
    }
}

if ($venvPython -and -not $SkipInstall) {
    Write-Step '安装 Python 依赖（复用锁文件）'
    $backendLock = Join-Path $repo 'backend\requirements-lock.txt'
    if ($Mode -eq 'demo') {
        if ($Cuda) {
            $code = Invoke-External -FilePath $uv.Source -Arguments @(
                'pip', 'install', '--python', $venvPython, '--torch-backend', 'cu126',
                '-r', 'requirements-cu126.txt'
            )
            Add-Check '推理依赖（CUDA 12.6）' $(if ($code -eq 0) { 'ok' } else { 'error' }) "uv pip install 退出码 $code"
        }
        else {
            $code = Invoke-External -FilePath $uv.Source -Arguments @(
                'pip', 'install', '--python', $venvPython, '--torch-backend', 'cpu',
                '-r', 'requirements.txt', '-c', 'requirements-lock.txt'
            )
            Add-Check '推理依赖（CPU）' $(if ($code -eq 0) { 'ok' } else { 'error' }) "uv pip install 退出码 $code"
        }
    }
    else {
        $lockFile = if (Test-Path -LiteralPath $backendLock) { $backendLock } else { Join-Path $repo 'requirements-lock.txt' }
        $code = Invoke-External -FilePath $uv.Source -Arguments @(
            'pip', 'install', '--python', $venvPython, '-r', $lockFile
        )
        Add-Check '接口依赖' $(if ($code -eq 0) { 'ok' } else { 'error' }) "uv pip install 退出码 $code（$([System.IO.Path]::GetFileName($lockFile))）"
    }

    if (Test-Path -LiteralPath $venvPython) {
        $checkCode = Invoke-External -FilePath $uv.Source -Arguments @('pip', 'check', '--python', $venvPython)
        Add-Check '依赖一致性' $(if ($checkCode -eq 0) { 'ok' } else { 'warn' }) "uv pip check 退出码 $checkCode"
    }
}

# ---------------------------------------------------------------------------
# 3b. 前端依赖（复用 package-lock.json）
# ---------------------------------------------------------------------------
if ($npm -and -not $SkipInstall) {
    Write-Step '安装前端依赖（npm ci）'
    $frontendDir = Join-Path $repo 'frontend'
    $frontendLock = Join-Path $repo 'frontend\package-lock.json'
    $npmArguments = if (Test-Path -LiteralPath $frontendLock) { @('ci') } else { @('install') }
    $npmCode = Invoke-Npm -NpmPath $npm -Arguments $npmArguments -WorkingDirectory $frontendDir
    Add-Check '前端依赖' $(if ($npmCode -eq 0) { 'ok' } else { 'error' }) "npm $($npmArguments[0]) 退出码 $npmCode"
}

# ---------------------------------------------------------------------------
# 4. 权重还原（仅 demo）
# ---------------------------------------------------------------------------
$weights = @(
    'models\joint-07-p2\fasterrcnn_resnet50_fpn_p2\candidate.pt',
    'models\joint-11-mined\resnet18_debris\verifier.pt',
    'models\joint-13-bloom\resnet18_debris\verifier.pt'
)
if ($Mode -eq 'demo' -and -not $SkipWeights -and (Test-Path -LiteralPath $venvPython)) {
    Write-Step '还原并校验三个推理权重（models/routed-parts/restore.py）'
    $code = Invoke-External -FilePath $venvPython -Arguments @('models\routed-parts\restore.py')
    $missing = @($weights | Where-Object { -not (Test-Path -LiteralPath (Join-Path $repo $_)) })
    if ($code -eq 0 -and $missing.Count -eq 0) {
        Add-Check '推理权重' 'ok' '三个检查点已就位且 SHA-256 校验通过'
    }
    else {
        Add-Check '推理权重' 'error' "还原失败（退出码 $code）；缺失：$($missing -join '，')"
    }
}
elseif ($Mode -eq 'test') {
    Write-Info '测试模式不还原权重：predict 会按设计返回 503，接口测试使用注入的替代函数'
}
else {
    $missing = @($weights | Where-Object { -not (Test-Path -LiteralPath (Join-Path $repo $_)) })
    if ($missing.Count -eq 0) {
        Add-Check '推理权重' 'ok' '三个检查点已存在'
    }
    else {
        Add-Check '推理权重' 'info' '权重尚未还原；运行 -Mode demo 可自动还原'
    }
}

# ---------------------------------------------------------------------------
# 5. 显卡自检
# ---------------------------------------------------------------------------
$gpu = $null
$gpuReportPath = Join-Path $runtime 'gpu-report.json'
if (-not $SkipGpuCheck -and (Test-Path -LiteralPath $venvPython)) {
    Write-Step '显卡自检（scripts/gpu-check.py）'
    $arguments = @('scripts\gpu-check.py', '--json', '--out', $gpuReportPath)
    if ($Mode -eq 'demo' -and $Cuda) { $arguments += '--require-gpu' }
    $code = Invoke-External -FilePath $venvPython -Arguments $arguments
    if (Test-Path -LiteralPath $gpuReportPath) { $gpu = Read-JsonFile -Path $gpuReportPath }
    if ($code -eq 2) {
        Add-Check '显卡自检' 'error' 'demo -Cuda 要求 CUDA 可用，但自检未通过'
    }
    elseif ($gpu) {
        $gpus = @($gpu.nvidia_smi.gpus)
        $detail = if ($gpus.Count -gt 0) { ($gpus | ForEach-Object { "$($_.name)（$($_.memory)）" }) -join '；' } else { '未检测到 NVIDIA 显卡' }
        if ($gpu.inference_gpu_ready) {
            Add-Check '显卡自检' 'ok' "$detail，torch CUDA 可用"
        }
        else {
            Add-Check '显卡自检' 'warn' "$detail，torch CUDA 不可用（CPU 推理）"
        }
        foreach ($note in $gpu.notes) { Write-Detail $note }
    }
    else {
        Add-Check '显卡自检' 'warn' "自检未产出结果（退出码 $code）"
    }
}

# ---------------------------------------------------------------------------
# 6. 结论
# ---------------------------------------------------------------------------
$report.finished_at = (Get-Date).ToString('o')
$report.duration_seconds = [math]::Round(((Get-Date) - [datetime]$report.started_at).TotalSeconds, 1)
$report.python = $python312
$report.uv = $uvVersion
$report.node = $nodeVersion
$report.gpu_ready = if ($gpu) { [bool]$gpu.inference_gpu_ready } else { $null }
$report.weights_restored = -not @($weights | Where-Object { -not (Test-Path -LiteralPath (Join-Path $repo $_)) }).Count
$report.errors = @($report.errors)
$report.warnings = @($report.warnings)
$reportPath = Join-Path $runtime 'setup-report.json'
Write-Utf8File -Path $reportPath -Content ($report | ConvertTo-Json -Depth 6)

Write-Title '环境检查结论'
if ($script:hasError) {
    Write-Err "存在 $($report.errors.Count) 项错误，请修复后重新运行 setup.ps1"
    Write-Info "报告：$reportPath"
    exit 1
}
Write-Ok "环境可用（$(Format-Elapsed -Milliseconds (((Get-Date) - [datetime]$report.started_at).TotalMilliseconds))，报告：$reportPath）"
if ($report.warnings.Count -gt 0) {
    Write-Warn "有 $($report.warnings.Count) 项警告，演示前请逐条确认"
}

Write-Host ''
Write-Host '下一步：' -ForegroundColor Cyan
if ($Mode -eq 'demo') {
    Write-Host '  启动演示：scripts\start.ps1 -Mode demo' -ForegroundColor White
    Write-Host '  自动检查：scripts\ci.ps1' -ForegroundColor DarkGray
}
else {
    Write-Host '  普通联调：scripts\start.ps1 -Mode test' -ForegroundColor White
    Write-Host '  显卡演示：scripts\setup.ps1 -Mode demo [-Cuda]' -ForegroundColor DarkGray
}
exit 0
