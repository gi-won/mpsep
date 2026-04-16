param(
    [Parameter(Mandatory = $true)]
    [string]$Version,

    [string]$Repository = "<owner>/mpsep",
    [string]$TargetCommitish = "main",
    [string]$Title = "",
    [string]$Notes = "",
    [string]$GitHubToken = "",
    [string]$InstallerPath = "",
    [string]$ZipPath = "",
    [switch]$Draft,
    [switch]$Prerelease
)

$ErrorActionPreference = "Stop"

if (-not $GitHubToken -and $env:GITHUB_TOKEN) {
    $GitHubToken = $env:GITHUB_TOKEN
}
if (-not $GitHubToken) {
    throw "GitHub token is required. Set -GitHubToken or GITHUB_TOKEN."
}

$tag = if ($Version.StartsWith("v")) { $Version } else { "v$Version" }
if (-not $Title) {
    $Title = "MPSEP $tag"
}

$baseUrl = "https://mpsep-updates.cellestasoft.com"
$body = @()
if ($Notes) {
    $body += $Notes
    $body += ""
}
$body += "Downloads"
$body += "- Manifest: $baseUrl/manifest.json"
$body += "- Installer: $baseUrl/MPSEP_Setup_v$Version.exe"
$body += "- ZIP: $baseUrl/MPSEP_Setup_v$Version.zip"
$body += ""
$body += "Release source: gitea->github public mirror"
$bodyText = ($body -join "`n")

$headers = @{
    Authorization           = "Bearer $GitHubToken"
    "X-GitHub-Api-Version" = "2022-11-28"
    Accept                  = "application/vnd.github+json"
}

$releasePayload = @{
    tag_name         = $tag
    target_commitish = $TargetCommitish
    name             = $Title
    body             = $bodyText
    draft            = [bool]$Draft
    prerelease       = [bool]$Prerelease
}

$createUrl = "https://api.github.com/repos/$Repository/releases"
try {
    $resp = Invoke-RestMethod -Method Post -Uri $createUrl -Headers $headers -ContentType "application/json" -Body ($releasePayload | ConvertTo-Json -Depth 5)
    Write-Host "[github-release] created: $($resp.html_url)" -ForegroundColor Green
} catch {
    if ($_.Exception.Response -and ($_.Exception.Response.StatusCode.value__ -eq 422)) {
        $getUrl = "https://api.github.com/repos/$Repository/releases/tags/$tag"
        $resp = Invoke-RestMethod -Method Get -Uri $getUrl -Headers $headers
        Write-Host "[github-release] existing release reused: $($resp.html_url)" -ForegroundColor Yellow
    } else {
        throw
    }
}

$uploadUrl = $resp.upload_url.Split('{')[0]

function Upload-Asset {
    param(
        [string]$AssetPath
    )
    if (-not $AssetPath) { return }
    $resolved = (Resolve-Path -LiteralPath $AssetPath).Path
    if (-not (Test-Path -LiteralPath $resolved)) {
        throw "Asset not found: $AssetPath"
    }
    $name = [System.IO.Path]::GetFileName($resolved)
    $uri = "${uploadUrl}?name=$([uri]::EscapeDataString($name))"
    Write-Host "[github-release] uploading asset: $name" -ForegroundColor Cyan
    try {
        Invoke-RestMethod -Method Post -Uri $uri -Headers $headers -InFile $resolved -ContentType "application/octet-stream" | Out-Null
    } catch {
        if ($_.Exception.Response -and ($_.Exception.Response.StatusCode.value__ -eq 422)) {
            Write-Host "[github-release] asset already exists, skip: $name" -ForegroundColor Yellow
        } else {
            throw
        }
    }
}

Upload-Asset -AssetPath $InstallerPath
Upload-Asset -AssetPath $ZipPath

Write-Host "[github-release] done." -ForegroundColor Green
