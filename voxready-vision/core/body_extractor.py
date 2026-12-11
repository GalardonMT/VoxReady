"""Shared in-memory extractor for calibration and interview frames."""

from hashlib import sha256
from math import sqrt
from pathlib import Path
from threading import Lock

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

from .body_measurements import (
    MEASUREMENT_SCHEMA_VERSION,
    QUALITY_POLICY_VERSION,
    measure_body_frame,
)


MAX_IMAGE_SIDE = 640
MAX_IMAGE_PIXELS = 307_200


class BodyMeasurementExtractor:
    """One explicit Tasks model and configuration, shared by both capture paths."""

    def __init__(self, model_path: str | Path):
        model_bytes = Path(model_path).read_bytes()
        self._versions = {
            "measurementSchemaVersion": MEASUREMENT_SCHEMA_VERSION,
            "extractorVersion": f"body-tasks-image-cpu-v1+mediapipe.{mp.__version__}",
            "modelFingerprint": f"sha256:{sha256(model_bytes).hexdigest()}",
            "qualityPolicyVersion": QUALITY_POLICY_VERSION,
        }
        self._detector = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=python.BaseOptions(
                    model_asset_buffer=model_bytes,
                    delegate=python.BaseOptions.Delegate.CPU,
                ),
                running_mode=vision.RunningMode.IMAGE,
                num_poses=2,
                min_pose_detection_confidence=0.5,
                min_pose_presence_confidence=0.5,
                output_segmentation_masks=False,
            )
        )
        self._lock = Lock()

    @property
    def versions(self) -> dict[str, str]:
        return self._versions.copy()

    def close(self) -> None:
        with self._lock:
            self._detector.close()

    def process_frame(self, image_input: bytes | np.ndarray, timestamp_ms: int) -> dict:
        """Read bytes or BGR pixels and return only derived measurements and quality."""
        if type(timestamp_ms) is not int or timestamp_ms < 0:
            raise ValueError("timestamp_ms must be a nonnegative integer")

        frame = image_input
        if isinstance(frame, bytes):
            encoded = np.frombuffer(frame, np.uint8)
            frame = None
            if encoded.size:
                frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)

        if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8
                or frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0):
            return measure_body_frame([], 0, 0, timestamp_ms)

        height, width = frame.shape[:2]
        scale = min(MAX_IMAGE_SIDE / max(width, height), sqrt(MAX_IMAGE_PIXELS / (width * height)))
        if scale < 1:
            size = (max(1, int(width * scale)), max(1, int(height * scale)))
            frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        with self._lock:
            poses = self._detector.detect(image).pose_landmarks
        return measure_body_frame(poses, width, height, timestamp_ms)
