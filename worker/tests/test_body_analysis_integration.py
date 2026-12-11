"""Worker -> bounded vision transport -> real comparator -> nullable scoring, all offline."""

from copy import deepcopy
import importlib
import io
import json
from pathlib import Path
import sys
import types

import pytest
Image = pytest.importorskip('PIL.Image', reason='Offline vision integration requires Pillow in the test environment')

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'worker'))
from core.body_analysis import analyze_personal_body, MEASURES
from core.body_scoring import calculate_personal_scores

# Vision and worker both use a package named core in their separate Docker images.
# A private test package exercises the actual vision code without changing runtime imports.
package = types.ModuleType('_body_vision_integration')
package.__path__ = [str(ROOT / 'voxready-vision' / 'core')]
sys.modules[package.__name__] = package
api = importlib.import_module(package.__name__ + '.body_calibration_api')
reference_core = importlib.import_module(package.__name__ + '.body_reference')

VERSIONS = {'measurementSchemaVersion': 'body-2d-v1', 'extractorVersion': 'offline-extractor',
            'modelFingerprint': 'offline-model', 'qualityPolicyVersion': 'quality-draft-v1'}
FRAMING = {'aspectRatio': 16 / 9, 'shoulderScale': .4, 'shoulderCenter': {'x': .5, 'y': .5},
           'nose': {'x': .5, 'y': .2}}


def measurement(time, shoulder=20):
    return {'timestampMs': time, 'decoded': True, 'poseDetected': True, 'detectedPoseCount': 1,
            'framing': deepcopy(FRAMING), 'measures': {
                name: {'status': 'observed', 'value': shoulder if name == 'shoulders.rollDeg' else 0}
                for name in MEASURES}}


class Extractor:
    versions = VERSIONS
    def process_frame(self, jpeg, time):
        assert jpeg.startswith(b'\xff\xd8')
        result = measurement(time, 30 if 4000 <= time < 8000 else 20)
        with Image.open(io.BytesIO(jpeg)) as image:
            result['framing']['aspectRatio'] = image.width / image.height
        return result


class VisionClient:
    def measurements(self, samples):
        return api.measure_interview(json.dumps({'measurementProtocolVersion': 'interview-body-v1',
                                                 'samples': samples}).encode(), Extractor())
    def compare(self, **payload):
        return api.evaluate_comparison(json.dumps(payload).encode())


def run(tmp_path, monkeypatch, *, times=None, size=(320, 180), mismatch=False):
    monkeypatch.setenv('BODY_CONTINUITY_NOISE_FLOORS', json.dumps({name: .01 for name in MEASURES}))
    reference = reference_core.build_reference(
        [dict(measurement(i * 500), phase='comfortable' if i < 20 else 'speaking', sequenceNo=i)
         for i in range(70)], versions=VERSIONS, excluded_zones=['torso'])
    if mismatch:
        reference['versions'] = dict(VERSIONS, modelFingerprint='different-historical-model')
    binding = {'mode': 'personal', 'contractVersion': 'body-reference-v1', 'scoringVersion': 'continuity-draft-v1',
               'referenceId': 'immutable', 'referenceRevision': 1, 'reference': reference,
               'excludedZones': ['head', 'torso']}
    jpeg = io.BytesIO(); Image.new('RGB', size).save(jpeg, format='JPEG')
    times = times if times is not None else list(range(0, 12000, 500))
    paths, mapping = [], {}
    for i, time in enumerate(times):
        path = tmp_path / f'frame_{100 + i * 3:05d}.jpg'; path.write_bytes(jpeg.getvalue())
        paths.append(str(path)); mapping[path.name] = time
    result = analyze_personal_body(paths, mapping, binding, 12000,
        [{'turn_index': 1, 'start_offset_ms': 0, 'end_offset_ms': 6000},
         {'turn_index': 2, 'start_offset_ms': 6000, 'end_offset_ms': 12000}], client=VisionClient())
    return result


def test_personal_reference_uses_sustained_events_and_keeps_excluded_zones_null_across_turns(tmp_path, monkeypatch):
    result = run(tmp_path, monkeypatch)
    assert result['global']['evaluatedZones'] == ['shoulders']
    assert result['global']['zones']['head']['score'] is None
    assert result['global']['zones']['torso']['score'] is None
    assert result['global']['zones']['shoulders']['events'] == [[4000, 7500]]
    assert result['turns']['1']['zones']['shoulders']['events'] == [[4000, 6000]]
    assert result['turns']['2']['zones']['shoulders']['events'] == [[6000, 7500]]
    summary = {'body_continuity': result, 'eye_contact_pct': 80, 'hands_visible_pct': 60, 'hands_active_pct': 40,
               'shoulder_stability_score': 0, 'body_sway_std': 10}
    scores = calculate_personal_scores(summary, 80, 80, 3, {'expression': .25, 'voice': .25, 'coherence': .35, 'empathy': .15})
    assert scores['expression'] == pytest.approx(67.87, abs=.01)
    assert scores['expressionEvaluation']['metrics']['balanceo_torso_std'] is None


@pytest.mark.parametrize('failure', ['gaps', 'model', 'aspect'])
def test_missing_comparability_never_becomes_a_zero_or_perfect_posture_score(tmp_path, monkeypatch, failure):
    result = run(tmp_path, monkeypatch,
                 times=list(range(0, 12000, 2000)) if failure == 'gaps' else None,
                 mismatch=failure == 'model', size=(180, 320) if failure == 'aspect' else (320, 180))
    assert result['global']['bodyScore'] is None
    summary = {'body_continuity': result, 'eye_contact_pct': 80, 'hands_visible_pct': 60, 'hands_active_pct': 40}
    scores = calculate_personal_scores(summary, 80, 80, 3, {'expression': .25, 'voice': .25, 'coherence': .35, 'empathy': .15})
    assert scores['expression'] == pytest.approx(67.14, abs=.01)
    assert scores['expressionEvaluation']['weights'] == pytest.approx({'eye_contact': 4 / 7, 'gesticulation': 3 / 7})
