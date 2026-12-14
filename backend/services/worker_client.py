import os
import logging
from typing import Any
import httpx
try:
    from schemas.session import WorkerTriggerPayload, WorkerBaselinePayload
except (ImportError, ValueError):
    from backend.schemas.session import WorkerTriggerPayload, WorkerBaselinePayload

logger = logging.getLogger(__name__)

WORKER_INTERNAL_URL = os.getenv(
    "WORKER_INTERNAL_URL",
    "https://ca-analysis-worker.wittywater-6601cc91.westus.azurecontainerapps.io/analyze"
)


def resolve_worker_baseline_url() -> str:
    explicit = (os.getenv("WORKER_BASELINE_URL") or "").strip()
    if explicit:
        return explicit
    base = (os.getenv("WORKER_INTERNAL_URL") or WORKER_INTERNAL_URL).strip().rstrip("/")
    if base.endswith("/analyze"):
        return base[: -len("/analyze")] + "/analyze-baseline"
    return f"{base}/analyze-baseline"


async def trigger_worker_analysis(payload: WorkerTriggerPayload) -> bool:
    """
    Envía la señal de inicio de análisis al worker mediante HTTP interno.
    La llamada despertará el contenedor de 0 a 1 réplica.
    """
    try:
        # Timeout de 45s total y 30s de conexión para absorber el arranque en frío (cold-start) de ACA
        timeout = httpx.Timeout(45.0, connect=30.0)
        async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
            response = await client.post(
                WORKER_INTERNAL_URL,
                json=payload.model_dump(),
                headers={"Content-Type": "application/json"}
            )
            if response.status_code == 202:
                logger.info(f"Worker activado exitosamente para la sesión {payload.sessionId} (Job: {payload.jobId})")
                return True
            else:
                logger.error(f"Worker respondió con estado inesperado {response.status_code}: {response.text}")
                return False
    except httpx.RequestError as exc:
        logger.error(f"Error de red contactando al worker interno ({WORKER_INTERNAL_URL}): {str(exc)}")
        return False


async def trigger_worker_baseline_analysis(
    payload: WorkerBaselinePayload,
    *,
    wait_timeout_seconds: float = 18.0,
) -> dict[str, Any]:
    """
    Invoca el pre-análisis de línea base corporal en ca-analysis-worker con espera híbrida acotada.
    - Si el worker responde 200 dentro del timeout: retorna el diagnóstico inmediato para la modal.
    - Si responde 202 o vence el timeout (ej. cold-start): permite continuar en modo asíncrono.
    """
    url = resolve_worker_baseline_url()
    clamped_timeout = max(1.0, min(25.0, float(wait_timeout_seconds)))
    timeout = httpx.Timeout(clamped_timeout, connect=min(10.0, clamped_timeout))
    try:
        async with httpx.AsyncClient(timeout=timeout, verify=False) as client:
            response = await client.post(
                url,
                json=payload.model_dump(),
                headers={"Content-Type": "application/json"},
            )
            if response.status_code == 200:
                return {"outcome": "completed", "data": response.json()}
            if response.status_code == 202:
                try:
                    data = response.json()
                except Exception:
                    data = {}
                return {"outcome": "pending", "data": data}
            logger.warning(
                "Worker baseline respondió HTTP %s para sesión %s: %s",
                response.status_code,
                payload.sessionId,
                response.text[:240],
            )
            return {
                "outcome": "error",
                "statusCode": response.status_code,
                "error": f"Worker respondió HTTP {response.status_code}",
            }
    except httpx.TimeoutException:
        logger.info(
            "Timeout híbrido (%.1fs) esperando pre-análisis basal de sesión %s; continuando en segundo plano.",
            clamped_timeout,
            payload.sessionId,
        )
        return {"outcome": "timeout", "error": "timeout"}
    except httpx.RequestError as exc:
        logger.warning("Error de red contactando worker baseline (%s): %s", url, exc)
        return {"outcome": "error", "error": str(exc)}
