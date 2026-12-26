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
python -m pip check
Check-Native
python -m ruff check ai-models/inference/evaluate_week6.py services/api/app/rag/week6_review.py tests/unit/test_week6_review.py
Check-Native
python ai-models/inference/evaluate_week6.py --freeze-only
Check-Native
python -m pytest tests/unit -q
Check-Native
Invoke-RestMethod -Uri "$env:OLLAMA_URL/api/tags" | Out-Null
python ai-models/inference/evaluate_week6.py
$evaluationExit = $LASTEXITCODE
if (Test-Path evaluation/week6-rag/results.json) {
    Copy-Item evaluation/week6-rag/results.json "$env:USERPROFILE\Downloads\Week6_Final_Results.json" -Force
}
if ($evaluationExit -ne 0) { throw "Live evaluation failed ($evaluationExit); inspect results before committing." }
python -c "from mlflow.tracking import MlflowClient; c=MlflowClient('sqlite:///mlflow-week6.db'); e=c.get_experiment_by_name('fahemni-week6-release-review'); r=c.search_runs([e.experiment_id],max_results=1)[0]; print(r.info.run_id,r.info.status,r.data.metrics); assert r.info.status=='FINISHED' and c.list_artifacts(r.info.run_id,'evaluation')"
Check-Native
git diff --check
Check-Native
