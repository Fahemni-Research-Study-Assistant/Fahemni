$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
$env:OLLAMA_URL = 'http://127.0.0.1:11434'
$env:OLLAMA_MODEL = 'qwen2.5:3b'
$env:OLLAMA_NUM_CTX = '4096'
$env:OLLAMA_TEMPERATURE = '0'
$env:OLLAMA_TIMEOUT = '600'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
function Check-Native { if ($LASTEXITCODE -ne 0) { throw "Command failed: $LASTEXITCODE" } }
python -m pip check
Check-Native
python -m ruff check ai-models/inference/evaluate_week5.py services/api/app/rag/week5_metrics.py tests/unit/test_week5_rag_metrics.py
Check-Native
python -m pytest tests/unit -q
Check-Native
Invoke-RestMethod -Uri "$env:OLLAMA_URL/api/tags" | Out-Null
python ai-models/inference/evaluate_week5.py --backends bm25 bge --repeats 20 --answers --mlflow --output evaluation/week5-rag/final-results.json
Check-Native
python -c "import mlflow; from mlflow.tracking import MlflowClient; mlflow.set_tracking_uri('sqlite:///mlflow-week5.db'); c=MlflowClient(); e=c.get_experiment_by_name('fahemni-week5-rag'); runs=c.search_runs([e.experiment_id]); print([(r.info.run_id,r.info.status,r.data.params.get('backend'),r.data.metrics.get('answer_completed')) for r in runs[:2]]); assert len(runs)>=2; assert all(r.info.status=='FINISHED' and r.data.metrics.get('answer_completed')==1 and c.list_artifacts(r.info.run_id,'evaluation') for r in runs[:2])"
Check-Native
git diff --check
Check-Native
