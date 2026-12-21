#Requires -Version 5.1
<#
.SYNOPSIS
    AquaScope 一键启动：检查端口 -> 启动 A 的 backend.service -> 构建/启动前端 -> 等待就绪 -> 打印地址。

.DESCRIPTION
    - 端口被占用时给出占用 PID、排查命令与换端口示例，不会盲目再启动。
    - 就绪判定：/api/health 返回 200 且 status=ok；demo 模式还要求 model_loaded=true。
    - 超时打印后端/前端日志末尾与排查清单，并只清理本次启动的进程。
    - 默认前台守候，Ctrl+C 只停止本脚本启动的进程；-Detach 让服务留在后台。

.PARAMETER Mode
    test  普通测试环境：不加载模型（AQUASCOPE_LOADER 置空），predict 返回 503，用于验证错误路径。
    demo  演示环境：加载真实权重，必须等到 model_loaded=true。
    auto  按默认配置启动（权重缺失时页面会提示 503）。

.PARAMETER Dev
    前端使用 Vite 开发服务器而不是构建后的 preview。

.PARAMETER Stop
    停止 .runtime\pids.json 中记录的、由本脚本启动的进程。

.PARAMETER Status
    只查看服务与端口状态。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Mode demo -Detach

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Mode test

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Stop

.NOTES
    退出码：0 就绪；1 启动失败；2 端口被其他程序占用。
#>
[CmdletBinding()]
param(
    [ValidateSet('auto', 'test', 'demo')]
    [string]$Mode = 'auto',
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [ValidateSet('auto', 'preview', 'dev')]
    [string]$FrontendMode = 'auto',
    [int]$TimeoutSeconds = 180,
    [switch]$Detach,
    [switch]$NoBuild,
    [switch]$Stop,
    [switch]$Status,
    [switch]$Force,
    [switch]$Open
)

. "$PSScriptRoot\lib\common.ps1"

$repo = Get-RepoRoot
$runtime = Join-Path $repo '.runtime'
$logDir = Join-Path $runtime 'logs'
$pidFile = Join-Path $runtime 'pids.json'
$frontendDir = Join-Path $repo 'frontend'
$backendUrl = "http://127.0.0.1:$BackendPort"
$frontendUrl = "http://127.0.0.1:$FrontendPort"
$script:services = @()
$script:engineState = 'unknown'
$script:startedAt = (Get-Date).ToString('o')

function Save-State {
    $state = [ordered]@{
        started_at   = $script:startedAt
        mode         = $Mode
        engine       = $script:engineState
        backend_url  = $backendUrl
        frontend_url = $frontendUrl
        services     = $script:services
    }
    Write-Utf8File -Path $pidFile -Content ($state | ConvertTo-Json -Depth 5)
}

function Test-OwnService {
    param(
        [ValidateSet('backend', 'frontend')][string]$Kind,
        [string]$Url
    )
    try {
        if ($Kind -eq 'backend') {
            $payload = Get-HttpJson -Url $Url -TimeoutSec 3
            if ($null -eq $payload) { return $false }
            return ($payload.status -eq 'ok' -and $null -ne $payload.model_loaded)
        }
        $body = Get-HttpBody -Url $Url -TimeoutSec 3
        return ($body -and $body -match 'AquaScope')
    }
    catch { return $false }
}

function Show-PortConflict {
    param([string]$Name, [int]$Port, [string]$ProbeUrl, [string]$Kind)
    Write-Err "端口 $Port 已被占用（$Name 无法启动）"
    $owners = @(Get-PortOwner -Port $Port)
    foreach ($owner in $owners) {
        Write-Detail "占用进程：PID $($owner.ProcessId)（$($owner.ProcessName)）"
        $commandLine = Get-ProcessCommandLine -ProcessId $owner.ProcessId
        if ($commandLine) {
            $preview = if ($commandLine.Length -gt 130) { $commandLine.Substring(0, 130) + '…' } else { $commandLine }
            Write-Detail "命令行：$preview"
        }
    }
    Write-Host ''
    Write-Host '  排查选项：' -ForegroundColor Yellow
    Write-Host "    1) 查看占用：Get-NetTCPConnection -LocalPort $Port | Select-Object OwningProcess" -ForegroundColor Yellow
    Write-Host '    2) 停止上次启动的服务：scripts\start.ps1 -Stop' -ForegroundColor Yellow
    Write-Host "    3) 换端口：scripts\start.ps1 -BackendPort $($BackendPort + 10) -FrontendPort $($FrontendPort + 10)" -ForegroundColor Yellow
    if (Test-OwnService -Kind $Kind -Url $ProbeUrl) {
        Write-Host "    提示：$Port 上已是本项目的服务，可直接访问 $frontendUrl" -ForegroundColor Yellow
    }
    else {
        Write-Host '    提示：占用者不是本项目的服务，结束前请确认。' -ForegroundColor Yellow
    }
}

function Stop-AquaScope {
    param([switch]$Quiet)
    if (-not (Test-Path -LiteralPath $pidFile)) {
        if (-not $Quiet) { Write-Warn '没有由脚本启动的进程记录（.runtime\pids.json 不存在）' }
        return
    }
    $state = Read-JsonFile -Path $pidFile
    $stopped = 0
    if ($state -and $state.services) {
        foreach ($service in @($state.services)) {
            $processId = [int]$service.pid
            $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
            if (-not $process) {
                Write-Info "$($service.name)：进程 $processId 已退出"
                continue
            }
            $commandLine = Get-ProcessCommandLine -ProcessId $processId
            if ($commandLine -and ($commandLine -notmatch 'backend\.service|vite')) {
                Write-Warn "$($service.name)：PID $processId 的命令行与预期不符，已跳过"
                continue
            }
            if (Stop-ProcessTree -ProcessId $processId) {
                Write-Ok "$($service.name) 已停止（PID $processId）"
                $stopped += 1
            }
            else {
                Write-Warn "$($service.name)：PID $processId 停止失败，请手动结束"
            }
        }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    foreach ($service in @($state.services)) {
        if ($null -eq $service) { continue }
        $port = [int]$service.port
        $deadline = (Get-Date).AddSeconds(10)
        while ((Get-Date) -lt $deadline -and (Test-PortOpen -Port $port)) {
            Start-Sleep -Milliseconds 300
        }
        if (Test-PortOpen -Port $port) {
            Write-Warn "端口 $port 仍未释放，请用 Get-NetTCPConnection -LocalPort $port 检查"
        }
    }
    if ($stopped -gt 0) { Write-Ok "已停止 $stopped 个由本脚本启动的进程" }
}

function Show-Status {
    Write-Title 'AquaScope 服务状态'
    $state = Read-JsonFile -Path $pidFile
    if ($state) {
        foreach ($service in @($state.services)) {
            $process = Get-Process -Id ([int]$service.pid) -ErrorAction SilentlyContinue
            $alive = if ($process) { '运行中' } else { '已退出' }
            Write-Info "$($service.name)：PID $($service.pid)（$alive），端口 $($service.port)"
        }
    }
    else {
        Write-Info '没有由脚本启动的进程记录'
    }
    foreach ($port in @($BackendPort, $FrontendPort)) {
        if (Test-PortOpen -Port $port) {
            $owners = @(Get-PortOwner -Port $port)
            $description = ($owners | ForEach-Object { "PID $($_.ProcessId)/$($_.ProcessName)" }) -join '，'
            Write-Info "端口 $port：被占用（$description）"
        }
        else { Write-Info "端口 $port：空闲" }
    }
    $health = Get-HttpJson -Url "$backendUrl/api/health" -TimeoutSec 3
    if ($health) {
        Write-Ok "后端：status=$($health.status)，model_loaded=$($health.model_loaded)，device=$($health.device)"
    }
    else { Write-Info '后端健康检查：无响应' }
    if (Get-HttpStatus -Url "$frontendUrl/" -TimeoutSec 3) {
        Write-Ok "前端：$frontendUrl 可访问"
    }
    else { Write-Info '前端页面：无响应' }
}

function Test-FrontendBuildStale {
    $distIndex = Join-Path $frontendDir 'dist\index.html'
    if (-not (Test-Path -LiteralPath $distIndex)) { return $true }
    $buildTime = (Get-Item -LiteralPath $distIndex).LastWriteTime
    $sources = @()
    foreach ($item in @(Get-ChildItem -LiteralPath (Join-Path $frontendDir 'src') -Recurse -File -ErrorAction SilentlyContinue)) {
        if ($item) { $sources += $item }
    }
    foreach ($extra in @('index.html', 'vite.config.ts', 'package.json')) {
        $path = Join-Path $frontendDir $extra
        if (Test-Path -LiteralPath $path) { $sources += Get-Item -LiteralPath $path }
    }
    foreach ($source in $sources) {
        if ($source.LastWriteTime -gt $buildTime) { return $true }
    }
    return $false
}

if ($Stop) {
    Write-Title '停止 AquaScope 服务'
    Stop-AquaScope
    exit 0
}
if ($Status) {
    Show-Status
    exit 0
}

# ---------------------------------------------------------------------------
# 预检
# ---------------------------------------------------------------------------
Write-Title "AquaScope 一键启动（模式：$Mode）"
Write-Info "仓库：$repo"

$python = Get-BackendPython -RepoRoot $repo
if (-not $python) {
    Write-Err '虚拟环境不存在：.venv\Scripts\python.exe'
    Write-Info '请先运行：scripts\setup.ps1 -Mode test（或 -Mode demo）'
    exit 1
}
$node = Get-NodePath
$npm = Resolve-Npm
if (-not $node -or -not $npm) {
    Write-Err '未找到 node/npm，无法启动前端'
    exit 1
}
$viteEntry = Join-Path $frontendDir 'node_modules\vite\bin\vite.js'
if (-not (Test-Path -LiteralPath $viteEntry)) {
    Write-Err '前端依赖未安装：frontend\node_modules 缺失'
    Write-Info '请先运行：npm.cmd --prefix frontend ci'
    exit 1
}
New-DirectoryIfMissing -Path $logDir

# 端口
$portPlan = @(
    [pscustomobject]@{ Name = '后端（backend.service）'; Kind = 'backend'; Port = $BackendPort; Probe = "$backendUrl/api/health" },
    [pscustomobject]@{ Name = '前端（vite）'; Kind = 'frontend'; Port = $FrontendPort; Probe = "$frontendUrl/" }
)
$occupied = @()
foreach ($item in $portPlan) {
    if (Test-PortOpen -Port $item.Port) {
        $occupied += [pscustomobject]@{
            Name = $item.Name; Kind = $item.Kind; Port = $item.Port; Probe = $item.Probe
            Ours = (Test-OwnService -Kind $item.Kind -Url $item.Probe)
        }
    }
}
if ($occupied.Count -gt 0) {
    $foreign = @($occupied | Where-Object { -not $_.Ours })
    if ($foreign.Count -gt 0) {
        foreach ($item in $foreign) { Show-PortConflict -Name $item.Name -Port $item.Port -ProbeUrl $item.Probe -Kind $item.Kind }
        exit 2
    }
    if (-not $Force) {
        Write-Ok '检测到本项目服务已在运行（非本次脚本启动，脚本不接管这些进程）'
        foreach ($item in $occupied) { Write-Info "$($item.Name)：端口 $($item.Port)" }
        Write-Host ''
        Write-Host "  访问地址：$frontendUrl" -ForegroundColor Green
        exit 0
    }
    Write-Step '按 -Force 停止上次由脚本启动的进程'
    Stop-AquaScope
}

# ---------------------------------------------------------------------------
# 引擎与模式
# ---------------------------------------------------------------------------
if ($Mode -eq 'test') {
    $env:AQUASCOPE_LOADER = ''
    $env:AQUASCOPE_PORT = "$BackendPort"
    $expectedReady = $false
    Write-Info 'test 模式：AQUASCOPE_LOADER 置空，predict 按设计返回 503（用于验证错误路径）'
}
elseif ($Mode -eq 'demo') {
    $weights = @(
        'models\joint-07-p2\fasterrcnn_resnet50_fpn_p2\candidate.pt',
        'models\joint-11-mined\resnet18_debris\verifier.pt',
        'models\joint-13-bloom\resnet18_debris\verifier.pt'
    )
    $missing = @($weights | Where-Object { -not (Test-Path -LiteralPath (Join-Path $repo $_)) })
    if ($missing.Count -gt 0) {
        Write-Err 'demo 模式要求真实权重，但以下文件缺失：'
        $missing | ForEach-Object { Write-Detail $_ }
        Write-Info '先运行：scripts\setup.ps1 -Mode demo（会自动执行 models/routed-parts/restore.py）'
        exit 1
    }
    $env:AQUASCOPE_PORT = "$BackendPort"
    $env:AQUASCOPE_PARALLEL = if ($env:AQUASCOPE_PARALLEL) { $env:AQUASCOPE_PARALLEL } else { '1' }
    $expectedReady = $true
    Write-Info "demo 模式：加载真实权重，AQUASCOPE_PARALLEL=$($env:AQUASCOPE_PARALLEL)"
}
else {
    $env:AQUASCOPE_PORT = "$BackendPort"
    $expectedReady = $null
    Write-Info 'auto 模式：按默认配置启动（权重缺失时页面会提示模型未就绪）'
}

# ---------------------------------------------------------------------------
# 启动后端
# ---------------------------------------------------------------------------
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backendOut = Join-Path $logDir "backend-$stamp.out.log"
$backendErr = Join-Path $logDir "backend-$stamp.err.log"
Write-Step "启动后端（python -m backend.service，端口 $BackendPort）"
$backendProcess = Start-Process -FilePath $python `
    -ArgumentList @('-m', 'backend.service') `
    -WorkingDirectory $repo `
    -RedirectStandardOutput $backendOut `
    -RedirectStandardError $backendErr `
    -PassThru -WindowStyle Hidden
$script:services += [ordered]@{
    name = 'backend'; pid = [int]$backendProcess.Id; port = $BackendPort;
    url = $backendUrl; log = $backendErr; out = $backendOut
}
Save-State
Write-Info "PID $($backendProcess.Id)，日志：$backendErr"

Write-Step "等待后端就绪（/api/health，最长 $TimeoutSeconds 秒）"
$healthResponse = Wait-ForHttp -Url "$backendUrl/api/health" -TimeoutSeconds $TimeoutSeconds -Accept {
    param($response)
    $body = $response.Content | ConvertFrom-Json
    return ($body.status -eq 'ok')
}
if (-not $healthResponse) {
    Write-Err "后端在 $TimeoutSeconds 秒内没有返回健康响应"
    Write-Info "进程状态：$(if ($backendProcess.HasExited) { '已退出，退出码 ' + $backendProcess.ExitCode } else { '仍在运行' })"
    foreach ($logPath in @($backendErr, $backendOut)) {
        if (Test-Path -LiteralPath $logPath) {
            Write-Host ''
            Write-Host "  ---- $logPath（末尾 20 行）----" -ForegroundColor DarkGray
            Get-Content -LiteralPath $logPath -Tail 20 -Encoding UTF8 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
        }
    }
    Write-Host ''
    Write-Host '  排查清单：' -ForegroundColor Yellow
    Write-Host "    - 端口 $BackendPort：Get-NetTCPConnection -LocalPort $BackendPort" -ForegroundColor Yellow
    Write-Host '    - 依赖：scripts\setup.ps1 -Mode test' -ForegroundColor Yellow
    Write-Host '    - 权重：scripts\setup.ps1 -Mode demo' -ForegroundColor Yellow
    Write-Host '    - 已知问题：docs\已知问题与恢复步骤.md' -ForegroundColor Yellow
    Stop-AquaScope -Quiet
    exit 1
}
$health = $healthResponse.Content | ConvertFrom-Json
$script:engineState = if ($health.model_loaded) { "loaded:$($health.device)" } else { 'unavailable' }
Save-State
Write-Ok "后端就绪：model_loaded=$($health.model_loaded)，device=$($health.device)"

if ($expectedReady -eq $true -and -not $health.model_loaded) {
    Write-Err 'demo 模式要求 model_loaded=true，但后端报告模型未加载'
    Write-Info '查看后端日志中的 model_loaded=false reason=…；必要时重新运行 scripts\setup.ps1 -Mode demo'
    Stop-AquaScope -Quiet
    exit 1
}
if ($expectedReady -eq $false -and $health.model_loaded) {
    Write-Warn 'test 模式期望模型不加载，但健康检查显示已加载（检查 AQUASCOPE_LOADER 是否被 backend/.env 覆盖）'
}

# ---------------------------------------------------------------------------
# 前端构建与启动
# ---------------------------------------------------------------------------
$effectiveFrontend = $FrontendMode
if ($effectiveFrontend -eq 'auto') { $effectiveFrontend = if ($NoBuild) { 'preview' } else { 'preview' } }

if ($effectiveFrontend -eq 'preview') {
    $stale = Test-FrontendBuildStale
    if ($NoBuild) {
        if ($stale) { Write-Warn '前端产物缺失或过期，但指定了 -NoBuild，将直接使用现有 dist' }
    }
    elseif ($stale) {
        Write-Step '构建前端（npm run build）'
        $buildCode = Invoke-Npm -NpmPath $npm -Arguments @('run', 'build') -WorkingDirectory $frontendDir
        if ($buildCode -ne 0) {
            Write-Err "前端构建失败（退出码 $buildCode）"
            Stop-AquaScope -Quiet
            exit 1
        }
        Write-Ok '前端构建完成'
    }
    else {
        Write-Info '前端产物是最新的（dist 比源码新）'
    }
}

$env:AQUASCOPE_API_BASE = $backendUrl
$frontendOut = Join-Path $logDir 'frontend.out.log'
$frontendErr = Join-Path $logDir 'frontend.err.log'
$viteArguments = @('node_modules/vite/bin/vite.js')
if ($effectiveFrontend -eq 'preview') { $viteArguments += 'preview' }
$viteArguments += @('--host', '127.0.0.1', '--port', "$FrontendPort", '--strictPort')
Write-Step "启动前端（vite $effectiveFrontend，端口 $FrontendPort，API 代理 $backendUrl）"
$frontendProcess = Start-Process -FilePath $node `
    -ArgumentList $viteArguments `
    -WorkingDirectory $frontendDir `
    -RedirectStandardOutput $frontendOut `
    -RedirectStandardError $frontendErr `
    -PassThru -WindowStyle Hidden
$script:services += [ordered]@{
    name = 'frontend'; pid = [int]$frontendProcess.Id; port = $FrontendPort;
    url = $frontendUrl; log = $frontendErr; out = $frontendOut
}
Save-State
Write-Info "PID $($frontendProcess.Id)，日志：$frontendErr"

Write-Step "等待前端页面就绪（$frontendUrl）"
$pageResponse = Wait-ForHttp -Url "$frontendUrl/" -TimeoutSeconds $TimeoutSeconds -Accept {
    param($response)
    return ($response.Content -match 'AquaScope')
}
if (-not $pageResponse) {
    Write-Err "前端在 $TimeoutSeconds 秒内没有返回页面"
    Write-Info "进程状态：$(if ($frontendProcess.HasExited) { '已退出，退出码 ' + $frontendProcess.ExitCode } else { '仍在运行' })"
    foreach ($logPath in @($frontendErr, $frontendOut)) {
        if (Test-Path -LiteralPath $logPath) {
            Write-Host ''
            Write-Host "  ---- $logPath（末尾 20 行）----" -ForegroundColor DarkGray
            Get-Content -LiteralPath $logPath -Tail 20 -Encoding UTF8 | ForEach-Object { Write-Host "    $_" -ForegroundColor DarkGray }
        }
    }
    Write-Host '  排查：npm.cmd --prefix frontend ci；或 -Dev 使用开发服务器' -ForegroundColor Yellow
    Stop-AquaScope -Quiet
    exit 1
}
Write-Ok '前端页面已就绪'

$proxyStatus = Get-HttpStatus -Url "$frontendUrl/api/health" -TimeoutSec 5
if ($proxyStatus -eq 200) {
    Write-Ok "前端代理可用：$frontendUrl/api/health -> 后端"
}
else {
    Write-Warn "前端代理返回 HTTP $proxyStatus（期望 200）；页面可打开，但识别请求可能失败"
    Write-Info '检查 frontend/vite.config.ts 的 preview.proxy 与 AQUASCOPE_API_BASE'
}

# ---------------------------------------------------------------------------
# 完成
# ---------------------------------------------------------------------------
Write-Title 'AquaScope 已就绪'
Write-Host "  页面地址：$frontendUrl" -ForegroundColor Green
Write-Host "  接口文档：$backendUrl/docs" -ForegroundColor DarkGray
Write-Host "  健康检查：$backendUrl/api/health" -ForegroundColor DarkGray
Write-Host "  模型状态：model_loaded=$($health.model_loaded)，device=$($health.device)" -ForegroundColor DarkGray
Write-Host "  后端日志：$backendErr" -ForegroundColor DarkGray
Write-Host "  前端日志：$frontendErr" -ForegroundColor DarkGray
Write-Host '  停止服务：scripts\start.ps1 -Stop' -ForegroundColor DarkGray

if ($Open) {
    try { Start-Process $frontendUrl | Out-Null } catch { Write-Warn '自动打开浏览器失败，请手动访问上面的地址' }
}
if ($Detach) {
    Write-Host ''
    Write-Ok '脚本退出，服务继续在后台运行；停止请执行 scripts\start.ps1 -Stop'
    exit 0
}

Write-Host ''
Write-Host '  服务运行中，按 Ctrl+C 停止（只停止本脚本启动的进程）…' -ForegroundColor DarkGray
try {
    while ($true) {
        Start-Sleep -Seconds 2
        if ($backendProcess.HasExited) {
            Write-Err "后端进程已退出（退出码 $($backendProcess.ExitCode)），请查看 $backendErr"
            break
        }
        if ($frontendProcess.HasExited) {
            Write-Err "前端进程已退出（退出码 $($frontendProcess.ExitCode)），请查看 $frontendErr"
            break
        }
    }
}
finally {
    Write-Step '停止本脚本启动的进程'
    Stop-AquaScope -Quiet
}
