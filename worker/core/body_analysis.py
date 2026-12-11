"""Personal body analysis over real video timestamps, with no legacy score fallback."""

import base64
import json
from hashlib import sha256
from math import isclose, isfinite
import os
from pathlib import Path
from urllib.parse import urlsplit

import requests


ZONES = ("head", "shoulders", "torso")
MEASURES = ("head.rollRelativeDeg", "head.offsetX", "head.offsetY", "shoulders.rollDeg", "torso.rollDeg")
MAX_JPEG_BYTES = 65536
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def _finite(value):
    return type(value) in (int, float) and isfinite(value)


def continuity_policy(binding):
    """Noise floors are an explicit deployment choice, never copied from test fixtures."""
    floors = json.loads(os.getenv("BODY_CONTINUITY_NOISE_FLOORS", "{}"))
    if (binding.get("scoringVersion") != "continuity-draft-v1" or type(floors) is not dict
            or set(floors) != set(MEASURES) or any(not _finite(v) or v <= 0 for v in floors.values())):
        raise ValueError("Personal body policy is not configured")
    return {"version": binding["scoringVersion"], "noiseFloors": floors, "maxGapMs": 1500,
            "minEventMs": 3000, "minCoverage": 0.7, "minObservedMs": 5000}


class BodyAnalysisClient:
    """Internal authenticated JSON transport, separate from legacy vision endpoints."""

    def __init__(self, base_url=None, token=None, timeout=60):
        self.base_url = (base_url or os.getenv("BODY_CALIBRATION_VISION_URL") or os.getenv("VISION_SERVICE_URL") or "").rstrip("/")
        self.token = token or os.getenv("BODY_CALIBRATION_VISION_TOKEN", "")
        parsed = urlsplit(self.base_url)
        local = parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")
        if (not (local or parsed.scheme == "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.path or parsed.query or parsed.fragment or len(self.token) < 32
                or not self.token.isascii() or any(not 33 <= ord(c) <= 126 for c in self.token)):
            raise ValueError("Internal body service is not configured")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.trust_env = False

    def close(self):
        self.session.close()

    def _post(self, path, payload):
        response = self.session.post(self.base_url + path, json=payload,
                                 headers={"X-VoxReady-Body-Token": self.token},
                                 timeout=self.timeout, verify=True, allow_redirects=False, stream=True)
        try:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Invalid body service response")
            payload = bytearray()
            for chunk in response.iter_content(8192):
                if len(payload) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise ValueError("Body service response exceeds the limit")
                payload.extend(chunk)
            return json.loads(payload)
        finally:
            response.close()

    def measurements(self, samples):
        return self._post("/internal/body-interview/measurements", {
            "measurementProtocolVersion": "interview-body-v1", "samples": samples,
        })

    def compare(self, **payload):
        return self._post("/internal/body-analysis/comparisons", payload)


def _turn_windows(turns, duration_ms):
    windows = {}
    if type(duration_ms) is not int or duration_ms <= 0:
        return windows
    def first_value(turn, keys):
        return next((turn[key] for key in keys if turn.get(key) is not None), None)
    for index, turn in enumerate(turns or (), 1):
        identity = first_value(turn, ('turn_index', 'turnIndex', 'sequence_no', 'sequenceNo'))
        key = str(identity if identity is not None else index)
        start = first_value(turn, ('start_offset_ms', 'startOffsetMs', 'startMs'))
        end = first_value(turn, ('end_offset_ms', 'endOffsetMs', 'endMs'))
        if type(start) is int and type(end) is int and 0 <= start < end <= duration_ms:
            windows[key] = [start, end]
    return windows


def unavailable_continuity(binding, turns=(), duration_ms=0, reason="vision_unavailable"):
    excluded = binding.get("excludedZones", [])
    def window():
        return {"bodyScore": None, "status": "unavailable", "reason": reason,
                "evaluatedZones": [], "excludedZones": list(ZONES), "weightCoverage": 0,
                "zones": {zone: {"score": None, "status": "unavailable",
                                 "reason": "user_excluded" if zone in excluded else reason,
                                 "coverage": 0, "comparableObservedMs": 0, "sustainedOutsideObservedMs": 0,
                                 "events": [], "evaluatedMeasures": [], "measureQuality": {}}
                          for zone in ZONES}}
    return {"scoringVersion": binding.get("scoringVersion"), "referenceId": binding.get("referenceId"),
            "referenceRevision": binding.get("referenceRevision"), "contractVersion": binding.get("contractVersion"),
            "userExcludedZones": excluded, "global": window(),
            "turns": {key: window() for key in _turn_windows(turns, duration_ms)}}


def _validate_result(result, binding, windows):
    if (type(result) is not dict or result.get("scoringVersion") != binding["scoringVersion"]
            or type(result.get("turns")) is not dict or set(result["turns"]) != set(windows)):
        raise ValueError("Body comparison identity is invalid")
    user_excluded = set(binding.get('excludedZones', [])) | set((binding.get('reference') or {}).get('excludedZones', []))
    for window in [result.get("global"), *result["turns"].values()]:
        if (type(window) is not dict or window.get("status") not in ("valid", "partial", "unavailable")
                or type(window.get("zones")) is not dict or set(window["zones"]) != set(ZONES)):
            raise ValueError("Body comparison shape is invalid")
        score = window.get("bodyScore")
        if score is not None and (not _finite(score) or not 0 <= score <= 100):
            raise ValueError("Body comparison score is invalid")
        available = []
        for zone, data in window["zones"].items():
            if type(data) is not dict or data.get('status') not in ('valid', 'partial', 'unavailable'):
                raise ValueError('Body zone availability is invalid')
            value = data.get("score")
            if value is not None and (not _finite(value) or not 0 <= value <= 100):
                raise ValueError("Body zone score is invalid")
            if (data['status'] == 'unavailable') != (value is None):
                raise ValueError('Body zone availability is invalid')
            if zone in user_excluded and value is not None:
                raise ValueError("Body comparison resurrected an excluded zone")
            if value is not None:
                available.append(zone)
        excluded = [zone for zone in ZONES if zone not in available]
        evaluated_zones, excluded_zones = window.get('evaluatedZones'), window.get('excludedZones')
        if (type(evaluated_zones) is not list or type(excluded_zones) is not list
                or len(evaluated_zones) != len(available) or set(evaluated_zones) != set(available)
                or len(excluded_zones) != len(excluded) or set(excluded_zones) != set(excluded)):
            raise ValueError('Body comparison zone lists are inconsistent')
        coverage = window.get('weightCoverage')
        if not _finite(coverage) or not isclose(coverage, len(available) / len(ZONES), abs_tol=1e-8):
            raise ValueError('Body comparison weight coverage is inconsistent')
        expected_status = 'unavailable' if not available else 'valid' if all(data['status'] == 'valid' for data in window['zones'].values()) else 'partial'
        if window['status'] != expected_status or (score is None) != (not available):
            raise ValueError('Body comparison availability is invalid')
        if available and not isclose(score, sum(window['zones'][zone]['score'] for zone in available) / len(available), abs_tol=1e-6):
            raise ValueError('Body comparison score is inconsistent with its zones')
    return result


def analyze_personal_body(frame_files, frame_timestamps_ms, binding, duration_ms, turns=(), *, client=None):
    """Return None only for legacy sessions; marked sessions always carry explicit continuity."""
    if binding is None:
        return None
    if binding.get("mode") == "unavailable":
        return unavailable_continuity(binding, turns, duration_ms, binding.get("reason") or "reference_unavailable")
    if type(duration_ms) is not int or duration_ms <= 0:
        return unavailable_continuity(binding, turns, duration_ms, "invalid_media_timeline")
    try:
        policy = continuity_policy(binding)
    except (TypeError, ValueError):
        return unavailable_continuity(binding, turns, duration_ms, "continuity_policy_unconfigured")
    frames = []
    owned_client = client is None
    try:
        client = client or BodyAnalysisClient()
        previous = -1
        versions = None
        for offset in range(0, len(frame_files), 60):
            samples = []
            for sequence, file in enumerate(frame_files[offset:offset + 60], offset):
                path = Path(file)
                timestamp = frame_timestamps_ms.get(str(file), frame_timestamps_ms.get(path.name))
                if type(timestamp) is not int or not previous < timestamp < duration_ms:
                    raise ValueError("Video timestamps must be real, ordered and within the recording")
                previous = timestamp
                size = path.stat().st_size
                if not 0 < size <= MAX_JPEG_BYTES:
                    raise ValueError("Body frame is outside transport limits")
                encoded = base64.b64encode(path.read_bytes()).decode("ascii")
                samples.append({"sequenceNo": sequence, "timestampMs": timestamp, "jpegBase64": encoded})
            measured = client.measurements(samples)
            if (type(measured) is not dict or type(measured.get("frames")) is not list
                    or len(measured["frames"]) != len(samples) or type(measured.get("versions")) is not dict):
                raise ValueError("Body measurement response is incomplete")
            if versions is not None and versions != measured["versions"]:
                raise ValueError("Body extractor changed across batches")
            versions = measured["versions"]
            for sample, frame in zip(samples, measured["frames"]):
                if (type(frame) is not dict or frame.get("timestampMs") != sample["timestampMs"]
                        or frame.get("sequenceNo") != sample["sequenceNo"] or "jpegBase64" in frame):
                    raise ValueError("Body measurement timestamps are not preserved")
            frames.extend(measured["frames"])
            samples.clear()
        if not versions:
            return unavailable_continuity(binding, turns, duration_ms, "insufficient_coverage")
        windows = _turn_windows(turns, duration_ms)
        result = client.compare(reference=binding["reference"], versions=versions, policy=policy,
                                videoWindow=[0, duration_ms], turns=windows,
                                excludedZones=binding.get("excludedZones", []), frames=frames)
        result = _validate_result(result, binding, windows)
        return {**result, "referenceId": binding.get("referenceId"), "referenceRevision": binding.get("referenceRevision"),
                "contractVersion": binding.get("contractVersion"), "userExcludedZones": binding.get("excludedZones", []),
                "policy": policy,
                "policyFingerprint": 'sha256:' + sha256(json.dumps(policy, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()}
    except Exception:
        # Technical failure affects body observability, never a synthetic score or verbal analysis.
        return unavailable_continuity(binding, turns, duration_ms, "body_analysis_unavailable")
    finally:
        frames.clear()
        if owned_client and client is not None:
            client.close()
