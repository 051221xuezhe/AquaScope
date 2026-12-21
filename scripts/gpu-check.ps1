#Requires -Version 5.1
<#
.SYNOPSIS
    显卡自检包装脚本：转调 scripts/gpu-check.py。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\gpu-check.ps1 -Json

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\gpu-check.ps1 -RequireGpu
#>
[CmdletBinding()]
param(
    [switch]$Json,
    [switch]$RequireGpu,
    [string]$Out
)

. "$PSScriptRoot\lib\common.ps1"

$repo = Get-RepoRoot
$python = Get-BackendPython -RepoRoot $repo
if (-not $python) {
    Write-Err '虚拟环境不存在，请先运行 scripts\setup.ps1'
    exit 1
}
$arguments = @('scripts\gpu-check.py')
if ($Json) { $arguments += '--json' }
if ($RequireGpu) { $arguments += '--require-gpu' }
if ($Out) { $arguments += @('--out', $Out) }

Push-Location $repo
try {
    & $python @arguments
    $code = $LASTEXITCODE
}
finally {
    Pop-Location
}
exit $code
