param([Parameter(Mandatory=$true)][string]$Dataset, [Parameter(Mandatory=$true)][string]$Output, [switch]$ValidateOnly)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
function Check-Native { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:OLLAMA_MODEL = 'qwen2.5:3b'
$env:OLLAMA_NUM_CTX = '16384'
$env:OLLAMA_TEMPERATURE = '0'
$env:OLLAMA_TIMEOUT = '600'
$env:PODCAST_TEMPERATURE = '0.2'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
# The evaluator checks the pinned normalized manifest fingerprint before PDF/model work.
python ai-models/inference/evaluate_week7.py --dataset $Dataset --output $Output --validate-only
Check-Native
python -m pip check
Check-Native
python -m ruff check ai-models/inference/evaluate_week7.py services/api/app/rag/week7_metrics.py tests/unit/test_week7_metrics.py
Check-Native
python -m pytest tests/unit -q
Check-Native
if (-not $ValidateOnly) {
    python ai-models/inference/evaluate_week7.py --dataset $Dataset --output $Output
    Check-Native
}
git diff --check
Check-Native
