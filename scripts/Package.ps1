param (
    [Parameter(Mandatory=$true)][string]$AppName,
    [Parameter(Mandatory=$true)][string]$AppVersion,
    [Parameter(Mandatory=$true)][string]$Publisher,
    [Parameter(Mandatory=$true)][string]$InstallCmd,
    [Parameter(Mandatory=$true)][string]$InstallerType,
    [Parameter(Mandatory=$true)][string]$InstallerName,
    [string]$DetectionMethod = "file",
    [string]$DetectionPath = "",
    [string]$DetectionValue = "",
    [string]$CustomizationsJson = "[]"
)

$ErrorActionPreference = "Stop"
$customizations = $CustomizationsJson | ConvertFrom-Json

Write-Host "=== Packaging $AppName v$AppVersion by $Publisher ==="
Write-Host "InstallerType: $InstallerType | Detection: $DetectionMethod"

$customBlocks = @()
foreach ($c in $customizations) {
    switch ($c) {
        "copy_user_profile" { $customBlocks += 'Copy-Item "$PSScriptRoot\*" "$env:PUBLIC\Desktop" -Force -Recurse' }
        "unzip"             { $customBlocks += 'Expand-Archive -Path "$PSScriptRoot\payload.zip" -DestinationPath "$env:ProgramFiles\$AppName" -Force' }
        "remove_shortcuts"  { $customBlocks += 'Remove-Item "$env:Public\Desktop\*.lnk" -Force -ErrorAction SilentlyContinue' }
        "disable_arp"       { $customBlocks += 'Remove-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" -Name DisplayName -ErrorAction SilentlyContinue' }
        "set_env"           { $customBlocks += '[Environment]::SetEnvironmentVariable("APP_HOME", "$env:ProgramFiles\$AppName", "Machine")' }
        "apply_permissions" { $customBlocks += 'icacls "$env:ProgramFiles\$AppName" /grant "Users:(OI)(CI)RX" /T /Q' }
        "loop_install"      { $customBlocks += 'Get-ChildItem "$PSScriptRoot\*.exe" | ForEach-Object { Start-Process $_.FullName -ArgumentList "' + $InstallCmd + '" -Wait }' }
        "cleanup_temp"      { $customBlocks += 'Remove-Item "$env:TEMP\$AppName*" -Recurse -Force -ErrorAction SilentlyContinue' }
    }
}
$customBody = ($customBlocks -join "`n")

$psadtScript = @"
<#
.SYNOPSIS
    PSADT wrapper for $AppName v$AppVersion
    Publisher: $Publisher
#>
[CmdletBinding()]
Param (
    [ValidateSet('Install','Uninstall','Repair')]
    [string]`$DeploymentType = 'Install'
)

switch (`$DeploymentType) {
    'Install' {
        $customBody
        if ("$InstallerType" -eq "msi") {
            Start-Process msiexec.exe -ArgumentList "/i `"`$PSScriptRoot\$InstallerName`" $InstallCmd" -Wait
        } elseif ("$InstallerType" -eq "msix") {
            Add-AppxPackage -Path "`$PSScriptRoot\$InstallerName"
        } else {
            Start-Process -FilePath "`$PSScriptRoot\$InstallerName" -ArgumentList "$InstallCmd" -Wait
        }
    }
    'Uninstall' {
        Write-Host "Uninstall placeholder for $AppName"
    }
}
Write-Host "$AppName installation finished."
"@

New-Item -ItemType Directory -Path "build\source" -Force | Out-Null
Set-Content -Path "build\source\Deploy-Application.ps1" -Value $psadtScript
Write-Host "PSADT generated."

New-Item -ItemType Directory -Path "build\output" -Force | Out-Null
$setupFile = "build\source\$InstallerName"

& ".\build\IntuneWinAppUtil.exe" -c "build\source" -s $setupFile -o "build\output" -q
if (Test-Path "build\output\*.intunewin") {
    Write-Host "SUCCESS: .intunewin package created."
} else {
    throw "Failed to create .intunewin"
}