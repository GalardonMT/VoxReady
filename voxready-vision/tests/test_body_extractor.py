import os
from hashlib import sha256
from pathlib import Path

import pytest


def test_real_model_distinguishes_empty_scene_from_decode_failure():
    configured_model = os.getenv("VOXREADY_TEST_POSE_MODEL")
    if not configured_model:
        pytest.skip("Set VOXREADY_TEST_POSE_MODEL to run the local MediaPipe integration test")

    import cv2
    import numpy as np

    from core.body_extractor import BodyMeasurementExtractor

    model = Path(configured_model)
    extractor = BodyMeasurementExtractor(model)
    try:
        assert extractor.versions["modelFingerprint"] == f"sha256:{sha256(model.read_bytes()).hexdigest()}"
        pixels = np.zeros((360, 640, 3), dtype=np.uint8)
        encoded, jpeg = cv2.imencode(".jpg", pixels)
        assert encoded

        blank = extractor.process_frame(jpeg.tobytes(), 500)
        assert blank == extractor.process_frame(pixels, 500)
        assert blank["decoded"] and not blank["poseDetected"]
        assert {p["reason"] for p in blank["measures"].values()} == {"not_detected"}

        invalid = extractor.process_frame(b"invalid JPEG", 1000)
        assert not invalid["decoded"] and not invalid["poseDetected"]
        assert {p["reason"] for p in invalid["measures"].values()} == {"invalid_image"}
    finally:
        extractor.close()
