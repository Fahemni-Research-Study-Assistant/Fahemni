from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.monitoring import (
    MonitoringMiddleware,
    configure_request_logging,
    metrics_response,
)
from app.readiness import readiness_status
from app.routers.audio_jobs import router as audio_jobs_router
from app.routers.audio_records import router as audio_records_router
from app.routers.concepts import router as concepts_router
from app.routers.extraction_runs import router as extraction_runs_router
from app.routers.general_study import router as general_study_router
from app.routers.imports import router as imports_router
from app.routers.jargon import router as jargon_router
from app.routers.paper_chat import router as paper_chat_router
from app.routers.paper_lookup import router as lookup_router
from app.routers.papers import router as papers_router
from app.routers.podcast import questions_router as podcast_questions_router
from app.routers.podcast import router as podcast_router
from app.routers.rag import router as rag_router
from app.routers.study import router as study_router
from app.routers.workflows import router as workflows_router

app = FastAPI(
    title="Fahemni API",
    version="0.1.0",
    description="Research and study assistant backend",
)
configure_request_logging()

app.add_middleware(MonitoringMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

app.include_router(imports_router)
app.include_router(lookup_router)
app.include_router(papers_router)
app.include_router(concepts_router)
app.include_router(rag_router)
app.include_router(study_router)
app.include_router(paper_chat_router)
app.include_router(jargon_router)
app.include_router(general_study_router)
app.include_router(workflows_router)
app.include_router(extraction_runs_router)
app.include_router(audio_records_router)
app.include_router(podcast_router)
app.include_router(podcast_questions_router)
app.include_router(audio_jobs_router)


@app.get("/health", tags=["Health"])
def health():
    return {
        "status": "ok",
        "service": "fahemni-api",
    }
@app.get("/metrics", include_in_schema=False)
def metrics():
    return metrics_response()
@app.get("/ready", tags=["Health"])
def ready():
    payload, status_code = readiness_status()

    return JSONResponse(
        content=payload,
        status_code=status_code,
    )