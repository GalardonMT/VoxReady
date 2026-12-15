<#
.SYNOPSIS
    Empaqueta una copia limpia de VoxReady lista para entregar a Alloxentric vía Google Drive.
.DESCRIPTION
    Genera la estructura:
      <OutputDir>/
        codigo/          (código fuente sin .git, .env, node_modules, .next, caches ni borradores)
        sql/             (scripts SQL autocontenidos 01..04 + README)
        documentacion/   (Guía de Despliegue y Transición a Producción + Manual opcional)
    Ejecuta una verificación automática anti-fuga de credenciales al finalizar.
.EXAMPLE
    .\scripts\package-delivery.ps1
    .\scripts\package-delivery.ps1 -OutputDir "C:\temp\VoxReady-Entrega-Alloxentric" -ManualPath "C:\ruta\Manual_VoxReady.pdf"
#>
[CmdletBinding()]
param(
    [string]$OutputDir = "",
    [string]$ManualPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

if (-not $OutputDir) {
    $OutputDir = Join-Path (Split-Path $RepoRoot -Parent) "VoxReady-Entrega-Alloxentric"
}

Write-Host "Preparando paquete de entrega en: $OutputDir" -ForegroundColor Cyan

if (Test-Path $OutputDir) {
    Remove-Item -Path $OutputDir -Recurse -Force
}

$CodeDir = Join-Path $OutputDir "codigo"
$SqlDir  = Join-Path $OutputDir "sql"
$DocDir  = Join-Path $OutputDir "documentacion"

New-Item -ItemType Directory -Path $CodeDir, $SqlDir, $DocDir -Force | Out-Null

# Directorios y archivos excluidos del paquete de codigo
$ExcludedDirs = @(
    ".git", ".next", "out", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "venv", ".venv", "dist", "build",
    "coverage", "playwright-report", "test-results", "storage"
)
$ExcludedFiles = @(
    ".env", ".env.local", ".env.development", ".env.production", ".env.test",
    "AGENTS.md", "CLAUDE.md",
    "*.pyc", "*.pyo", "*.log", "*.pem", "*.key", "*.pfx", "*.p12",
    "*.sqlite", "*.db", "*.task", ".DS_Store", "Thumbs.db"
)

function Copy-CleanTree {
    param([string]$Source, [string]$Destination)
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    $args = @(
        $Source, $Destination, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NS",
        "/XD"
    ) + $ExcludedDirs + @("/XF") + $ExcludedFiles
    & robocopy @args | Out-Null
    # Robocopy retorna 0..7 en exito; >= 8 indica error real.
    if ($LASTEXITCODE -ge 8) {
        throw "Error copiando $Source hacia $Destination (robocopy exit=$LASTEXITCODE)"
    }
}

# 1. Copiar servicios y archivos raiz limpios
foreach ($folder in @("frontend", "backend", "worker", "voxready-vision", "infra\azure", ".github")) {
    $src = Join-Path $RepoRoot $folder
    if (Test-Path $src) {
        Copy-CleanTree -Source $src -Destination (Join-Path $CodeDir $folder)
    }
}

foreach ($rootFile in @("README.md", ".env.example", ".gitignore", "docker-compose.yml", "docker-compose.azure.yml", "LICENSE")) {
    $srcFile = Join-Path $RepoRoot $rootFile
    if (Test-Path $srcFile) {
        Copy-Item -Path $srcFile -Destination (Join-Path $CodeDir $rootFile) -Force
    }
}

# 2. Copiar scripts SQL autocontenidos
Copy-CleanTree -Source (Join-Path $RepoRoot "infra\sql") -Destination $SqlDir

# 3. Copiar documentacion oficial de entrega e indice raiz
$IndexSrc = Join-Path $RepoRoot "docs\entrega-alloxentric\LEEME_ENTREGA.md"
if (Test-Path $IndexSrc) {
    Copy-Item -Path $IndexSrc -Destination (Join-Path $OutputDir "LEEME_ENTREGA.md") -Force
}

$GuideSrc = Join-Path $RepoRoot "docs\entrega-alloxentric\GUIA_DESPLIEGUE_Y_TRANSICION_PRODUCCION.md"
if (-not (Test-Path $GuideSrc)) {
    throw "No se encontro la guia principal en $GuideSrc"
}
Copy-Item -Path $GuideSrc -Destination (Join-Path $DocDir "01_Guia_Despliegue_y_Transicion_Produccion.md") -Force

if ($ManualPath) {
    if (-not (Test-Path $ManualPath)) {
        throw "No se encontro el manual indicado en: $ManualPath"
    }
    $manualExt = [System.IO.Path]::GetExtension($ManualPath)
    Copy-Item -Path $ManualPath -Destination (Join-Path $DocDir "02_Manual_de_Usuario_VoxReady$manualExt") -Force
}

# 4. Auditoria automatica anti-fuga de secretos y archivos prohibidos
Write-Host "Ejecutando verificacion de seguridad sobre el paquete..." -ForegroundColor Yellow

$forbiddenEnv = Get-ChildItem -Path $OutputDir -Recurse -Force -File | Where-Object {
    $_.Name -match '^\.env(\.(local|development|production|test))?$'
}
if ($forbiddenEnv) {
    throw "BLOQUEADO: se detectaron archivos .env sensibles en el paquete: $($forbiddenEnv.FullName -join ', ')"
}

$secretPatterns = @(
    @{ Name = "Google Gemini API Key";   Regex = 'AIzaSy[0-9A-Za-z_-]{20,}' },
    @{ Name = "NVIDIA API Key";          Regex = 'nvapi-[0-9A-Za-z_-]{20,}' },
    @{ Name = "Azure Storage Key real";  Regex = 'AccountKey=[A-Za-z0-9+/]{40,}={0,2}' },
    @{ Name = "Service Bus Key real";    Regex = 'SharedAccessKey=[A-Za-z0-9+/]{30,}={0,2}' }
)

$textExtensions = @(".py", ".ts", ".tsx", ".js", ".mjs", ".json", ".md", ".yml", ".yaml", ".sql", ".bicep", ".bicepparam", ".example", ".ps1", ".sh", ".env")
$hits = @()
Get-ChildItem -Path $OutputDir -Recurse -File | Where-Object {
    $textExtensions -contains $_.Extension.ToLower() -or $_.Name -eq ".env.example"
} | ForEach-Object {
    $file = $_
    $content = Get-Content -Path $file.FullName -Raw -ErrorAction SilentlyContinue
    if (-not $content) { return }
    foreach ($pat in $secretPatterns) {
        if ($content -match $pat.Regex) {
            $hits += "$($pat.Name) en $($file.FullName)"
        }
    }
}

if ($hits.Count -gt 0) {
    throw "BLOQUEADO: posibles credenciales reales detectadas:`n - $($hits -join "`n - ")"
}

$totalFiles = (Get-ChildItem -Path $OutputDir -Recurse -File).Count
$sizeMb = [Math]::Round(((Get-ChildItem -Path $OutputDir -Recurse -File | Measure-Object -Property Length -Sum).Sum / 1MB), 2)

Write-Host ""
Write-Host "Paquete generado y verificado correctamente (0 secretos filtrados)." -ForegroundColor Green
Write-Host "  Ubicacion : $OutputDir"
Write-Host "  Archivos  : $totalFiles ($sizeMb MB)"
Write-Host "  Carpetas  : codigo/, sql/, documentacion/"
if (-not $ManualPath) {
    Write-Host "  Nota      : Recuerda copiar el Manual de Usuario dentro de '$DocDir' antes de subir a Drive." -ForegroundColor Yellow
}
