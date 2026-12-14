from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
from typing import List, Dict, Any
from core.analyzer import MultimodalVisionAnalyzer

app = FastAPI(
    title="ca-vision-service",
    description="Microservicio de visión para análisis de contacto visual, postura, línea base y gesticulación con MediaPipe (VISUM)",
    version="2.1.0"
)

analyzer = MultimodalVisionAnalyzer()


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "ca-vision-service",
        "version": "2.1.0",
        "runtime": "solutions" if analyzer.use_solutions else "tasks"
    }


@app.post("/analyze/batch")
async def analyze_batch(frames: List[UploadFile] = File(...)):
    """
    Recibe un lote de fotogramas JPEG/PNG y retorna el agregado multivariable VISUM
    junto con el detalle por fotograma (cabeza/mentón, hombros/apertura, tronco y manos).
    """
    if not frames:
        raise HTTPException(status_code=400, detail="No se recibieron fotogramas para análisis.")

    results = []
    for frame_file in frames:
        content = await frame_file.read()
        frame_metrics = analyzer.process_frame(content)
        results.append(frame_metrics)

    aggregated = analyzer.aggregate_metrics(results)
    return {
        "status": "success",
        "summary": aggregated,
        "frame_details": results
    }


@app.post("/analyze-frame")
async def analyze_frame(file: UploadFile = File(...)):
    """
    Compatibilidad hacia atrás: analiza un frame individual (JPEG/PNG/WebP).
    """
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="El archivo recibido está vacío.")

        res = analyzer.process_frame(content)
        if not res.get("valid"):
            return JSONResponse(
                status_code=400,
                content={"error": "No se pudo decodificar la imagen.", "valid": False}
            )

        posture_stability = max(0.0, 100.0 - (res.get("shoulder_slope", 0.0) * 1500.0))
        return {
            "valid": True,
            "face_detected": res.get("face_detected", False),
            "pose_detected": res.get("pose_detected"),
            "shoulders_visible": res.get("shoulders_visible", False),
            "torso_visible": res.get("torso_visible", False),
            "hips_visible": res.get("hips_visible", False),
            "eye_contact": res.get("eye_contact"),
            "mirada_directa": res.get("eye_contact"),
            "hands_visible": res.get("hands_visible"),
            "hands_active": res.get("hands_active"),
            "shoulder_slope": res.get("shoulder_slope"),
            "shoulder_tilt_deg": res.get("shoulder_tilt_deg"),
            "shoulder_to_face_ratio": res.get("shoulder_to_face_ratio"),
            "head_pitch_deg": res.get("head_pitch_deg"),
            "head_roll_deg": res.get("head_roll_deg"),
            "head_yaw_deg": res.get("head_yaw_deg"),
            "torso_tilt_deg": res.get("torso_tilt_deg"),
            "neck_head_drop_ratio": res.get("neck_head_drop_ratio"),
            "posture_stability_score": round(posture_stability, 2),
            "estabilidad_score": round(posture_stability, 2),
            "torso_center_x": res.get("torso_center_x")
        }
    except HTTPException:
        raise
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"Error procesando frame: {str(e)}", "valid": False}
        )
