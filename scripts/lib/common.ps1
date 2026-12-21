# AquaScope 脚本公共函数（Windows PowerShell 5.1 与 PowerShell 7 通用）
# 只放"环境探测 / HTTP 等待 / JSON 读写 / 进程管理"这类无业务逻辑的工具。

Set-StrictMode -Version Latest
# Windows PowerShell 5.1 会把原生命令写入 stderr 当作 NativeCommandError；
# 这里统一用退出码判断成败，避免 uv / npm / node 的正常提示中断脚本。
$ErrorActionPreference = 'Continue'

function Get-RepoRoot {
    <#
      .SYNOPSIS 返回仓库根目录（scripts/lib 的上两级）。
    #>
    $libDir = $PSScriptRoot
    return (Resolve-Path (Join-Path $libDir '..\..')).Path
}

function Write-Title {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host ''
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}

function Write-Step {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "  -> $Text" -ForegroundColor Cyan
}

function Write-Ok {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "  [OK] $Text" -ForegroundColor Green
}

function Write-Warn {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "  [警告] $Text" -ForegroundColor Yellow
}

function Write-Err {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "  [错误] $Text" -ForegroundColor Red
}

function Write-Info {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "  $Text" -ForegroundColor Gray
}

function Write-Detail {
    param([Parameter(Mandatory)][string]$Text)
    Write-Host "    $Text" -ForegroundColor DarkGray
}

function Format-Elapsed {
    param([Parameter(Mandatory)][double]$Milliseconds)
    if ($Milliseconds -lt 1000) {
        return ('{0:N0} ms' -f $Milliseconds)
    }
    return ('{0:N1} s' -f ($Milliseconds / 1000.0))
}

function New-DirectoryIfMissing {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Force -Path $Path | Out-Null
    }
}

function Write-Utf8File {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Content
    )
    $directory = Split-Path -Parent $Path
    if ($directory) { New-DirectoryIfMissing -Path $directory }
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $encoding)
}

function Read-JsonFile {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $raw = Get-Content -LiteralPath $Path -Raw -Encoding UTF8
    if (-not $raw) { return $null }
    return ($raw | ConvertFrom-Json)
}

function Test-PortOpen {
    param(
        [Parameter(Mandatory)][int]$Port,
        [string]$HostName = '127.0.0.1',
        [int]$TimeoutMs = 500
    )
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $task = $client.ConnectAsync($HostName, $Port)
        if (-not $task.Wait($TimeoutMs)) { return $false }
        return $client.Connected
    }
    catch {
        return $false
    }
    finally {
        $client.Close()
    }
}

function Get-PortOwner {
    param([Parameter(Mandatory)][int]$Port)
    $owners = @()
    try {
        $connections = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop
        foreach ($connection in $connections) {
            $processName = 'unknown'
            $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
            if ($process) { $processName = $process.ProcessName }
            $owners += [pscustomobject]@{
                Port        = $Port
                ProcessId   = [int]$connection.OwningProcess
                ProcessName = $processName
                Address     = [string]$connection.LocalAddress
            }
        }
    }
    catch {
        # Get-NetTCPConnection 不可用时退回 netstat
        $netstat = & netstat.exe -ano 2>$null | Select-String -Pattern "LISTENING\s+(\d+)$"
        foreach ($line in $netstat) {
            $parts = ($line.Line -replace '\s+', ' ').Trim().Split(' ')
            if ($parts.Length -ge 5 -and $parts[1] -match ":$Port$") {
                $owners += [pscustomobject]@{
                    Port        = $Port
                    ProcessId   = [int]$parts[4]
                    ProcessName = 'unknown'
                    Address     = $parts[1]
                }
            }
        }
    }
    return $owners
}

function Get-HttpStatus {
    param(
        [Parameter(Mandatory)][string]$Url,
        [int]$TimeoutSec = 5
    )
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSec
        return [int]$response.StatusCode
    }
    catch {
        $response = $_.Exception.Response
        if ($response -and $response.StatusCode) { return [int]$response.StatusCode }
        return 0
    }
}

function Get-HttpBody {
    param(
        [Parameter(Mandatory)][string]$Url,
        [int]$TimeoutSec = 5
    )
    try {
        return (Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec $TimeoutSec).Content
    }
    catch {
        return $null
    }
}

function Get-HttpJson {
    param(
        [Parameter(Mandatory)][string]$Url,
        [int]$TimeoutSec = 5
    )
    $body = Get-HttpBody -Url $Url -TimeoutSec $TimeoutSec
    if (-not $body) { return $null }
    try { return ($body | ConvertFrom-Json) } catch { return $null }
}

function Wait-ForHttp {
    <#
      .SYNOPSIS 轮询 URL 直到返回 2xx 或超时；返回 $null 表示超时。
      .PARAMETER Accept 额外判定（接收 WebResponse，返回布尔）。
    #>
    param(
        [Parameter(Mandatory)][string]$Url,
        [int]$TimeoutSeconds = 60,
        [int]$IntervalMs = 500,
        [scriptblock]$Accept
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastStatus = 0
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            $lastStatus = [int]$response.StatusCode
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 300) {
                if (-not $Accept) { return $response }
                if (& $Accept $response) { return $response }
            }
        }
        catch {
            $candidate = $_.Exception.Response
            if ($candidate -and $candidate.StatusCode) { $lastStatus = [int]$candidate.StatusCode }
        }
        Start-Sleep -Milliseconds $IntervalMs
    }
    Write-Detail "最后一次 HTTP 状态：$lastStatus（URL：$Url）"
    return $null
}

function Get-NodePath {
    $command = Get-Command node -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    return $null
}

function Get-NodeVersion {
    param([string]$NodePath)
    if (-not $NodePath) { return $null }
    try {
        $raw = & $NodePath -v 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        return ([string]$raw).Trim().TrimStart('v')
    }
    catch {
        return $null
    }
}

function Resolve-Npm {
    <#
      .SYNOPSIS 找到 npm.cmd；Windows 上优先 cmd 包装器，避免 .ps1 执行策略问题。
    #>
    foreach ($name in @('npm.cmd', 'npm')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) { return $command.Source }
    }
    return $null
}

function Invoke-Npm {
    <#
      .SYNOPSIS 在指定目录执行 npm 命令；返回退出码（输出直接打印）。
    #>
    param(
        [Parameter(Mandatory)][string]$NpmPath,
        [Parameter(Mandatory)][string[]]$Arguments,
        [Parameter(Mandatory)][string]$WorkingDirectory
    )
    Push-Location $WorkingDirectory
    try {
        & $NpmPath @Arguments | Out-Host
        return [int]$LASTEXITCODE
    }
    finally {
        Pop-Location
    }
}

function Get-BackendPython {
    param([Parameter(Mandatory)][string]$RepoRoot)
    $candidate = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $candidate) { return $candidate }
    return $null
}

function Get-FrontendNodeModules {
    param([Parameter(Mandatory)][string]$RepoRoot)
    return (Join-Path $RepoRoot 'frontend\node_modules')
}

function Get-ProcessCommandLine {
    param([Parameter(Mandatory)][int]$ProcessId)
    try {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction Stop
        if ($process) { return [string]$process.CommandLine }
    }
    catch {
        return $null
    }
    return $null
}

function Stop-ProcessTree {
    param([Parameter(Mandatory)][int]$ProcessId)
    try {
        & taskkill.exe /PID $ProcessId /T /F *> $null
        return ($LASTEXITCODE -eq 0)
    }
    catch {
        try {
            Stop-Process -Id $ProcessId -Force -ErrorAction Stop
            return $true
        }
        catch {
            return $false
        }
    }
}

function Test-CommandAvailable {
    param([Parameter(Mandatory)][string]$Name)
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    return [bool]$command
}
