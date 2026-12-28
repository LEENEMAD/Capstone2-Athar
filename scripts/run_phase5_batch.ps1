
# ATHAR Phase 5 — first 5 drugs for each disease
$ErrorActionPreference = "Stop"

Set-Location (Split-Path $PSScriptRoot -Parent)  # run from the repository root

# Read unique disease IDs from Phase 4 results
$diseaseIds = @(
    python -c "import json; p='experiments/explanations/athar_explanations.json'; d=json.load(open(p, encoding='utf-8')); print('\n'.join(sorted({x['disease_id'] for x in d})))"
)

if ($LASTEXITCODE -ne 0 -or $diseaseIds.Count -ne 100) {
    throw "Could not load the expected 100 disease IDs."
}

$failed = @()

for ($i = 0; $i -lt $diseaseIds.Count; $i++) {
    $id = $diseaseIds[$i]

    Write-Host ""
    Write-Host "=================================="
    Write-Host "Disease $($i + 1)/$($diseaseIds.Count): $id"
    Write-Host "=================================="

    python -m src.phase5.run --disease $id --limit 5

    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $id" -ForegroundColor Red
        $failed += $id
        break
    }
}

if ($failed.Count -gt 0) {
    Write-Host "Stopped due to failure: $($failed -join ', ')" -ForegroundColor Red
} else {
    Write-Host "Batch completed successfully!" -ForegroundColor Green
}
