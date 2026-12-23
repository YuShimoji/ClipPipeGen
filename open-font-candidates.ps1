param()

Set-StrictMode -Version Latest
if ($env:RECORDINATOR_WORKER_EXPECT) { Write-Host "Skipped: workers must not open windows or play media (AGENTS.md)."; exit 0 }
$ErrorActionPreference = "Stop"

$repoRoot = $PSScriptRoot
$relativeDoc = "docs\SUBTITLE_FONT_CANDIDATE_SWEEP.md"
$relativeJson = "docs\font_candidates\subtitle-font-candidates.json"
$docPath = Join-Path $repoRoot $relativeDoc
$jsonPath = Join-Path $repoRoot $relativeJson

if (Test-Path -LiteralPath $jsonPath -PathType Leaf) {
    $registry = Get-Content -Raw -Encoding UTF8 -LiteralPath $jsonPath | ConvertFrom-Json
    $candidateCount = @($registry.candidates).Count
    Write-Host "Font candidate registry: $relativeJson"
    Write-Host "Candidate count: $candidateCount"
    Write-Host "Current selected diagnostic base: $($registry.current_selected_diagnostic_overlay_proof_base)"
}

if (Test-Path -LiteralPath $docPath -PathType Leaf) {
    Write-Host "Opening font candidate sweep doc: $relativeDoc"
    Invoke-Item -LiteralPath $docPath
    exit 0
}

Write-Host "Font candidate sweep doc is missing: $relativeDoc"
exit 1
