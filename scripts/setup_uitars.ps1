# setup_uitars.ps1
# Run once to pull UI-TARS Q4_K_M and create optimized Bella vision model.
# Usage: .\scripts\setup_uitars.ps1

Write-Host "=== Bella UI-TARS Setup ===" -ForegroundColor Cyan

# Step 1: pull Q4_K_M quantized GGUF from HuggingFace via Ollama
Write-Host "`n[1/2] Pulling UI-TARS-7B Q4_K_M (approx 4.7 GB)..." -ForegroundColor Yellow
ollama pull hf.co/bartowski/UI-TARS-7B-DPO-GGUF:Q4_K_M

if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: ollama pull failed. Is Ollama running? Run: ollama serve" -ForegroundColor Red
    exit 1
}

# Step 2: create optimized local model named bella-vision
Write-Host "`n[2/2] Creating 'bella-vision' model with GPU optimizations..." -ForegroundColor Yellow
$modelfilePath = Join-Path $PSScriptRoot "uitars_modelfile"
ollama create bella-vision -f $modelfilePath

if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: ollama create failed." -ForegroundColor Red
    exit 1
}

Write-Host "`nDone. Model 'bella-vision' is ready." -ForegroundColor Green
Write-Host "Vision inference should now run in 8-15 seconds instead of 30-90 seconds." -ForegroundColor Green
Write-Host "Update OLLAMA_MODEL in core/vision.py if you haven't already." -ForegroundColor Cyan
