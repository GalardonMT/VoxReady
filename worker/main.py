import os
import sys
import logging

_worker_dir = os.path.dirname(os.path.abspath(__file__))
if _worker_dir not in sys.path:
    sys.path.insert(0, _worker_dir)

import uuid
from typing import List, Optional
from fastapi import FastAPI, BackgroundTasks, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, AliasChoices, field_validator

try:
    from core.pipeline_orchestrator import process_session_pipeline, process_baseline_clip
except (ImportError, ValueError):
    from worker.core.pipeline_orchestrator import process_session_pipeline, process_baseline_clip

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s"
)
logger = logging.getLogger("ca-analysis-worker")

app = FastAPI(
    title="ca-analysis-worker",
    version="3.2.0",
    description="Servicio interno de inferencia multimodal, calibración corporal y evaluación VISUM para VoxReady"
)


class BaselineRequest(BaseModel):
    sessionId: str
    clientId: str = ""
    blobPath: str
    staticPhaseSeconds: float = Field(default=6.0, ge=0.0, le=30.0)
    speakingPhaseSeconds: float = Field(default=20.0, ge=0.0, le=60.0)
    excludedZones: List[str] = Field(default_factory=list)


class TurnInterval(BaseModel):
    questionId: str = Field(default="", validation_alias=AliasChoices('questionId', 'question_id'))
    sequenceNo: int = Field(default=1, validation_alias=AliasChoices('sequenceNo', 'sequence_no'))
    startMs: int = Field(default=0, validation_alias=AliasChoices('startMs', 'startOffsetMs', 'start_ms', 'start_offset_ms'))
    endMs: int = Field(default=0, validation_alias=AliasChoices('endMs', 'endOffsetMs', 'end_ms', 'end_offset_ms'))
    questionText: Optional[str] = Field(default=None, validation_alias=AliasChoices('questionText', 'question_text', 'text'))

    @field_validator("startMs", mode="before")
    @classmethod
    def parse_start_ms(cls, v):
        if v is None:
            return 0
        try:
            return int(round(float(v)))
        except (ValueError, TypeError):
            return 0

    @field_validator("endMs", mode="before")
    @classmethod
    def parse_end_ms(cls, v):
        if v is None:
            return 0
        try:
            return int(round(float(v)))
        except (ValueError, TypeError):
            return 0


class JobRequest(BaseModel):
    sessionId: str
    jobId: Optional[str] = None
    rubricVersionId: Optional[str] = None
    blobPath: str
    turns: Optional[List[TurnInterval]] = []


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "ca-analysis-worker",
        "version": "3.2.0"
    }


@app.post("/analyze-baseline", status_code=status.HTTP_200_OK)
async def analyze_baseline(req: BaselineRequest):
    """
    Pre-analiza un clip efímero (~20-28 s) de calibración corporal, calcula la línea base
    robusta VISUM, la persiste en dbo.session_body_baseline y elimina de inmediato el video
    temporal de Blob Storage (minimización UK GDPR).
    """
    logger.info(f"Pre-análisis de línea base corporal recibido para sesión: {req.sessionId} ({req.blobPath})")
    result = await run_in_threadpool(
        process_baseline_clip,
        session_id=req.sessionId,
        client_id=req.clientId,
        blob_path=req.blobPath,
        static_phase_sec=req.staticPhaseSeconds,
        speaking_phase_sec=req.speakingPhaseSeconds,
        user_excluded_zones=req.excludedZones,
    )
    return result


@app.post("/analyze", status_code=status.HTTP_202_ACCEPTED)
async def trigger_analysis(job: JobRequest, background_tasks: BackgroundTasks):
    """
    Recibe la orden de trabajo, responde 202 de inmediato para liberar al backend
    y procesa la inferencia multimodal en segundo plano (BackgroundTasks).
    Permite el autoescalado de 0 a 1 réplica en Azure Container Apps Express.
    """
    resolved_job_id = job.jobId or str(uuid.uuid4())
    logger.info(f"Trabajo de análisis recibido para sesión: {job.sessionId} (Job ID: {resolved_job_id})")
    
    # Delegar la ejecución pesada en segundo plano
    background_tasks.add_task(
        process_session_pipeline,
        session_id=job.sessionId,
        job_id=resolved_job_id,
        rubric_version_id=job.rubricVersionId,
        blob_path=job.blobPath,
        turns=[t.model_dump() for t in (job.turns or [])]
    )
    
    return {
        "status": "accepted",
        "sessionId": job.sessionId,
        "jobId": resolved_job_id
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=False)
