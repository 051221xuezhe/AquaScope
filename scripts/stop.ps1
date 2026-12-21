#Requires -Version 5.1
<#
.SYNOPSIS
    停止由 scripts\start.ps1 启动的前后端进程（等价于 start.ps1 -Stop）。
#>
[CmdletBinding()]
param()

& (Join-Path $PSScriptRoot 'start.ps1') -Stop
exit $LASTEXITCODE
