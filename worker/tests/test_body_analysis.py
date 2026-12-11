"""Internal transport preserves real frame times and cannot revive unavailable body scores."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import body_analysis as body


VERSIONS = {"measurementSchemaVersion": "body-2d-v1", "extractorVersion": "same-extractor",
            "modelFingerprint": "same-model", "qualityPolicyVersion": "quality-draft-v1"}
BINDING = {"contractVersion": "body-reference-v1", "scoringVersion": "continuity-draft-v1",
           "referenceId": "fixed-reference", "referenceRevision": 2, "mode": "personal",
           "reference": {"versions": VERSIONS}, "excludedZones": ["torso"]}


@pytest.fixture(autouse=True)
def explicit_test_policy(monkeypatch):
    monkeypatch.setenv("BODY_CONTINUITY_NOISE_FLOORS", json.dumps({key: .01 for key in body.MEASURES}))


class Client:
    def __init__(self):
        self.batches = []
        self.comparison = None

    def measurements(self, samples):
        self.batches.append(deepcopy(samples))
        return {"versions": VERSIONS, "frames": [{key: value for key, value in sample.items() if key != 'jpegBase64'}
                                                 for sample in samples]}

    def compare(self, **kwargs):
        self.comparison = deepcopy(kwargs)
        unavailable = body.unavailable_continuity(BINDING, duration_ms=kwargs['videoWindow'][1])['global']
        available = dict(unavailable, bodyScore=75, status='partial', evaluatedZones=['head'], excludedZones=['shoulders', 'torso'], weightCoverage=1/3)
        available['zones']['head'].update(score=75, status='valid', reason=None)
        return {'scoringVersion': BINDING['scoringVersion'], 'global': available,
                'turns': {key: deepcopy(available) for key in kwargs['turns']}}


def frames(tmp_path, times):
    paths, mapping = [], {}
    for i, timestamp in enumerate(times):
        path = tmp_path / f'frame_{i * 19:05d}.jpg'
        path.write_bytes(b'jpeg-in-memory-transport')
        paths.append(str(path)); mapping[path.name] = timestamp
    return paths, mapping


def test_real_timestamps_survive_subsampling_and_cross_batch_boundaries(tmp_path):
    times = [250 + i * 2000 for i in range(65)]
    paths, mapping = frames(tmp_path, times)
    client = Client()
    result = body.analyze_personal_body(paths, mapping, BINDING, 150000,
        [{'turn_index': 7, 'start_offset_ms': 500, 'end_offset_ms': 90000}], client=client)
    assert [len(batch) for batch in client.batches] == [60, 5]
    assert [sample['timestampMs'] for batch in client.batches for sample in batch] == times
    assert client.batches[1][0]['sequenceNo'] == 60
    assert client.comparison['turns'] == {'7': [500, 90000]}
    assert client.comparison['reference'] == BINDING['reference']
    assert client.comparison['excludedZones'] == ['torso']
    assert result['referenceId'] == 'fixed-reference' and result['referenceRevision'] == 2
    assert result['global']['bodyScore'] == 75 and result['global']['zones']['torso']['score'] is None
    assert result['policy']['maxGapMs'] == 1500
    assert all('jpegBase64' not in frame for frame in client.comparison['frames'])


def test_policy_fingerprint_is_stable_for_key_order_and_changes_with_tolerances(tmp_path, monkeypatch):
    paths, mapping = frames(tmp_path, [0])
    first = body.analyze_personal_body(paths, mapping, BINDING, 10000, client=Client())
    floors = {key: .01 for key in reversed(body.MEASURES)}
    monkeypatch.setenv('BODY_CONTINUITY_NOISE_FLOORS', json.dumps(floors))
    reordered = body.analyze_personal_body(paths, mapping, BINDING, 10000, client=Client())
    assert first['policyFingerprint'] == reordered['policyFingerprint']
    assert first['policyFingerprint'].startswith('sha256:') and len(first['policyFingerprint']) == 71
    floors['head.offsetX'] = .02
    monkeypatch.setenv('BODY_CONTINUITY_NOISE_FLOORS', json.dumps(floors))
    changed = body.analyze_personal_body(paths, mapping, BINDING, 10000, client=Client())
    assert changed['policyFingerprint'] != first['policyFingerprint']
    assert changed['policy']['noiseFloors']['head.offsetX'] == .02


def test_legacy_and_explicit_optout_do_not_call_any_service():
    client = MagicMock()
    assert body.analyze_personal_body([], {}, None, 10000, client=client) is None
    result = body.analyze_personal_body([], {}, dict(BINDING, mode='unavailable', reason='user_skipped'), 10000, client=client)
    assert result['global']['bodyScore'] is None and result['global']['reason'] == 'user_skipped'
    client.measurements.assert_not_called(); client.compare.assert_not_called()


@pytest.mark.parametrize('mode', ['personal', 'unavailable'])
@pytest.mark.parametrize('duration', [None, 0])
def test_unknown_duration_with_turns_is_unavailable_and_never_blocks_verbal(mode, duration):
    client = MagicMock()
    result = body.analyze_personal_body([], {}, dict(BINDING, mode=mode), duration,
        [{'turn_index': 1, 'start_offset_ms': 0, 'end_offset_ms': 10000}], client=client)
    assert result['global']['bodyScore'] is None and result['turns'] == {}
    client.measurements.assert_not_called(); client.compare.assert_not_called()


@pytest.mark.parametrize('turn', [
    {'turn_index': 7, 'start_offset_ms': 0, 'end_offset_ms': 6000},
    {'turnIndex': 7, 'startOffsetMs': 0, 'endOffsetMs': 6000},
    {'sequenceNo': 7, 'startMs': 0, 'endMs': 6000},
    {'sequence_no': 7, 'startMs': 0, 'endMs': 6000},
    {'turn_index': None, 'turnIndex': 7, 'start_offset_ms': None, 'startMs': 0, 'endMs': 6000},
])
def test_turn_aliases_preserve_recorded_offsets_and_identity(turn):
    assert body._turn_windows([turn], 10000) == {'7': [0, 6000]}


@pytest.mark.parametrize('turn', [
    {'sequenceNo': 7, 'endMs': 6000},
    {'sequenceNo': 7, 'startMs': 0},
    {'sequenceNo': 7, 'startMs': 0, 'endMs': 10001},
])
def test_missing_or_out_of_range_offsets_never_get_estimated(turn):
    assert body._turn_windows([turn], 10000) == {}


@pytest.mark.parametrize('mutation', [
    lambda window: window.update(bodyScore=100),
    lambda window: window.update(evaluatedZones=[]),
    lambda window: window.update(evaluatedZones=['head', 'head']),
    lambda window: window.update(excludedZones=['torso']),
    lambda window: window.update(weightCoverage=1),
    lambda window: window.update(status='valid'),
    lambda window: window['zones']['head'].update(status='unavailable'),
    lambda window: window['zones']['head'].update(score=float('nan')),
])
def test_inconsistent_comparison_cannot_create_a_fabricated_personal_grade(tmp_path, mutation):
    paths, mapping = frames(tmp_path, [0])
    client = Client(); original = client.compare
    def compare(**kwargs):
        result = original(**kwargs); mutation(result['global']); return result
    client.compare = compare
    result = body.analyze_personal_body(paths, mapping, BINDING, 10000, client=client)
    assert result['global']['bodyScore'] is None
    assert result['global']['reason'] == 'body_analysis_unavailable'


def test_score_without_any_observed_zone_is_rejected(tmp_path):
    paths, mapping = frames(tmp_path, [0])
    client = Client()
    unavailable = body.unavailable_continuity(BINDING, duration_ms=10000)
    unavailable['global'].update(status='valid', bodyScore=100)
    client.compare = lambda **kwargs: unavailable
    result = body.analyze_personal_body(paths, mapping, BINDING, 10000, client=client)
    assert result['global']['bodyScore'] is None


def test_baseline_exclusion_cannot_be_revived_even_if_binding_omits_it(tmp_path):
    paths, mapping = frames(tmp_path, [0])
    binding = deepcopy(BINDING)
    binding['reference']['excludedZones'] = ['head']
    result = body.analyze_personal_body(paths, mapping, binding, 10000, client=Client())
    assert result['global']['bodyScore'] is None


@pytest.mark.parametrize('floor', ['', '{}', '{"head.offsetX": 0}', '{"x": NaN}'])
def test_missing_policy_never_uses_artificial_test_thresholds(monkeypatch, floor):
    monkeypatch.setenv('BODY_CONTINUITY_NOISE_FLOORS', floor)
    result = body.analyze_personal_body([], {}, BINDING, 10000, client=MagicMock())
    assert result['global']['bodyScore'] is None
    assert result['global']['reason'] == 'continuity_policy_unconfigured'


def test_missing_timestamps_cannot_be_inferred_from_names_or_frame_indexes(tmp_path):
    paths, _ = frames(tmp_path, [200])
    client = Client()
    result = body.analyze_personal_body(paths, {}, BINDING, 10000, client=client)
    assert result['global']['bodyScore'] is None
    assert not client.batches


@pytest.mark.parametrize('failure', ['network', 'timestamp', 'model', 'excluded_score'])
def test_transport_or_contract_failures_produce_null_body_without_legacy_fallback(tmp_path, failure):
    paths, mapping = frames(tmp_path, [100 + 500 * i for i in range(65)])
    client = Client()
    original = client.measurements
    def measured(samples):
        if failure == 'network':
            raise RuntimeError('internal unavailable')
        result = original(samples)
        if failure == 'timestamp':
            result['frames'][0]['timestampMs'] += 10
        if failure == 'model' and len(client.batches) == 2:
            result['versions'] = dict(VERSIONS, extractorVersion='changed')
        return result
    client.measurements = measured
    original_compare = client.compare
    def compare(**kwargs):
        result = original_compare(**kwargs)
        if failure == 'excluded_score':
            result['global']['zones']['torso']['score'] = 100
        return result
    client.compare = compare
    result = body.analyze_personal_body(paths, mapping, BINDING, 40000, client=client)
    assert result['global']['bodyScore'] is None and result['global']['status'] == 'unavailable'


def test_internal_http_uses_only_service_token_verified_tls_and_bounded_response(monkeypatch):
    session = MagicMock()
    response = session.post.return_value
    response.status_code = 200
    response.iter_content.return_value = [b'{"ok":true}']
    monkeypatch.setattr(body.requests, 'Session', lambda: session)
    client = body.BodyAnalysisClient('https://internal.example.invalid', token='t' * 32)
    assert client.measurements([]) == {'ok': True}
    kwargs = session.post.call_args.kwargs
    assert kwargs['verify'] is True and kwargs['allow_redirects'] is False and kwargs['stream'] is True
    assert kwargs['headers'] == {'X-VoxReady-Body-Token': 't' * 32}
    assert session.trust_env is False
    response.close.assert_called_once()
    monkeypatch.setattr(body, 'MAX_RESPONSE_BYTES', 3)
    with pytest.raises(ValueError, match='limit'):
        client.measurements([])


@pytest.mark.parametrize('url', ['http://remote.example.invalid', 'https://user:pass@internal.invalid', 'https://internal.invalid/path'])
def test_service_credentials_cannot_follow_untrusted_endpoint_shapes(url):
    with pytest.raises(ValueError):
        body.BodyAnalysisClient(url, 't' * 32)
