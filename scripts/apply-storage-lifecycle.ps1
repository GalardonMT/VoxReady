<#
.SYNOPSIS
    Aplica de forma segura e idempotente la política de Azure Blob Lifecycle Management (GDPR-10).

.DESCRIPTION
    Valida que la política JSON apunte exclusivamente a 'recordings/recordings/' (protegiendo
    'recordings/microlessons/' y 'recordings/labeling-evidence/') antes de enviarla a Azure Storage.

.EXAMPLE
    .\scripts\apply-storage-lifecycle.ps1 -StorageAccountName stavoxreadydev -ResourceGroupName rg-voxready-dev -WhatIf
    .\scripts\apply-storage-lifecycle.ps1 -StorageAccountName stavoxreadydev -ResourceGroupName rg-voxready-dev
#>

[CmdletBinding(SupportsShouldProcess = $true)]
param (
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$StorageAccountName,

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$ResourceGroupName,

    [string]$PolicyPath = (Join-Path $PSScriptRoot "..\infra\azure\storage-lifecycle-policy.json")
)

$ErrorActionPreference = "Stop"

$resolvedPolicy = (Resolve-Path $PolicyPath).Path
Write-Host "Validando política local: $resolvedPolicy" -ForegroundColor Cyan

$policyObj = Get-Content -Path $resolvedPolicy -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $policyObj.rules -or $policyObj.rules.Count -lt 1) {
    throw "La política no contiene reglas válidas."
}

foreach ($rule in $policyObj.rules) {
    $prefixes = @($rule.definition.filters.prefixMatch)
    if ($prefixes.Count -eq 0) {
        throw "La regla '$($rule.name)' no define prefixMatch. Abortado por seguridad."
    }
    foreach ($prefix in $prefixes) {
        if ($prefix -ne "recordings/recordings/") {
            throw "Prefijo no permitido '$prefix' en regla '$($rule.name)'. Solo se permite 'recordings/recordings/' para proteger microlessons/ y labeling-evidence/."
        }
    }
}
Write-Host "Validación de prefijos exitosa: solo 'recordings/recordings/' está incluido." -ForegroundColor Green

Write-Host "`nPolítica actual en Azure Storage ($StorageAccountName):" -ForegroundColor Cyan
az storage account management-policy show `
    --account-name $StorageAccountName `
    --resource-group $ResourceGroupName `
    -o json 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  (Sin política de Lifecycle configurada actualmente)" -ForegroundColor Yellow
}

if ($PSCmdlet.ShouldProcess("$ResourceGroupName/$StorageAccountName", "Aplicar política Azure Blob Lifecycle Management")) {
    Write-Host "`nAplicando política de Lifecycle Management..." -ForegroundColor Cyan
    az storage account management-policy create `
        --account-name $StorageAccountName `
        --resource-group $ResourceGroupName `
        --policy "@$resolvedPolicy" `
        -o json
    if ($LASTEXITCODE -ne 0) {
        throw "Error aplicando la política de Lifecycle Management en Azure Storage."
    }
    Write-Host "Política aplicada correctamente." -ForegroundColor Green
} else {
    Write-Host "`n[WhatIf] Política que se aplicaría:" -ForegroundColor Yellow
    Get-Content -Path $resolvedPolicy -Raw -Encoding UTF8
}
