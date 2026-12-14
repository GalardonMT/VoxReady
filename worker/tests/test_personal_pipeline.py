"""Execute the production orchestration with isolated providers and real score/report functions."""
import copy
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import body_analysis
from core import pipeline_orchestrator as pipeline
from config.scoring_rules import DynamicRubricConfig


SESSION = '11111111-1111-4111-8111-111111111111'
RUBRIC = '22222222-2222-4222-8222-222222222222'


def judge_result():
    values = dict(
        dimensiones={'alineacion_mensaje_clave': {'score_100': 60}, 'tecnicas_control': {'score_100': 60}},
        infraccion_linea_roja=False, evidencia_linea_roja=None,
        reconocimiento_afectados={'nivel': 5}, puntaje_global_100=60,
        evaluacion_por_turno=[], feedback=SimpleNamespace(fortaleza_principal='Claridad',
            brecha_critica='Orden', recomendacion_accionable='Practicar'),
    )
    result = SimpleNamespace(**values)
    result.model_dump = lambda: {key: value for key, value in values.items() if key != 'feedback'}
    return result


def setup_pipeline(monkeypatch, tmp_path, mode):
    # Route only this module's /tmp directory; do not replace the process-wide os.path.
    original_join = os.path.join
    isolated_path = SimpleNamespace(**vars(os.path))
    isolated_path.join = lambda first, *rest: original_join(str(tmp_path) if first == '/tmp' else first, *rest)
    isolated_os = SimpleNamespace(**vars(os)); isolated_os.path = isolated_path
    monkeypatch.setattr(pipeline, 'os', isolated_os)
    monkeypatch.setattr(pipeline, 'SQL_CONN_STR', 'offline-test')
    monkeypatch.setattr(pipeline, 'NVIDIA_API_KEY', 'offline-test')
    monkeypatch.setattr(pipeline, 'get_secret', lambda *_args: None)
    binding = None if mode == 'legacy' else {
        'mode': 'unavailable' if mode == 'vision_failure' else 'personal',
        'referenceId': 'fixed-reference', 'referenceRevision': 1,
        'scoringVersion': 'continuity-draft-v1', 'contractVersion': 'body-reference-v1',
        'excludedZones': ['torso'], 'reference': {'measures': {'personal': 'reference'}},
    }
    cfg = DynamicRubricConfig(rubric_version_id=RUBRIC,
        area_weights={'expression': .25, 'voice': .25, 'coherence': .25, 'empathy': .25})
    database = MagicMock()
    database.get_session_context.return_value = {'session_id': SESSION, 'rubric_version_id': RUBRIC,
        'body_reference': binding, 'scenario': {'title': 'Scenario', 'context': 'Context', 'key_messages': ['Key']},
        'rubric_areas': {key: {'id': key} for key in cfg.area_weights}}
    database.get_rubric_config.return_value = cfg
    database.get_session_turns.return_value = []
    database.finalize_session_analysis.return_value = 'report-id'
    monkeypatch.setattr(pipeline, 'DatabaseService', lambda: database)
    monkeypatch.setattr(pipeline, 'download_blob', lambda source, target: Path(target).write_bytes(b'video'))
    monkeypatch.setattr(pipeline, 'probe_media_duration', lambda *_args: 10.0)
    monkeypatch.setattr(pipeline, 'seal_recording_evidence', lambda **_kwargs: {'sealedPath': 'sealed', 'sha256': 'a' * 64})
    def split(_video, directory, **kwargs):
        assert kwargs['personal_body'] is (binding is not None)
        path = Path(directory); frame = path / 'frame_00001.jpg'; frame.write_bytes(b'jpeg')
        (path / 'frame_timestamps_ms.json').write_text(json.dumps({frame.name: 0}))
        return str(path / 'audio.wav'), [str(frame)]
    monkeypatch.setattr(pipeline, 'split_media', split)
    monkeypatch.setattr(pipeline, 'segment_audio_by_turns', lambda *_args: [])
    visual = {'summary': {'eye_contact_pct': 100, 'hands_visible_pct': 100, 'hands_active_pct': 100,
                         'shoulder_stability_score': 0, 'body_sway_std': 999},
              'frame_details': [{'frame_name': 'frame_00001.jpg', 'valid': True, 'face_detected': True,
                                 'pose_detected': True, 'eye_contact': True, 'hands_visible': True, 'hands_active': True}]}
    if mode == 'vision_failure':
        monkeypatch.setattr(pipeline, 'analyze_vision', MagicMock(side_effect=RuntimeError('Vision is unavailable')))
    else:
        monkeypatch.setattr(pipeline, 'analyze_vision', lambda *_args: copy.deepcopy(visual))
    body = body_analysis.unavailable_continuity(binding or {}, duration_ms=10000)
    if mode == 'personal':
        body['global'].update(bodyScore=50, status='partial', reason=None, evaluatedZones=['head', 'shoulders'], excludedZones=['torso'], weightCoverage=2 / 3)
        for zone in ('head', 'shoulders'):
            body['global']['zones'][zone].update(score=50, status='valid', reason=None,
                coverage=.9, comparableObservedMs=9000, sustainedOutsideObservedMs=4500)
    body_call = MagicMock(return_value=body)
    monkeypatch.setattr(body_analysis, 'analyze_personal_body', body_call)
    audio = {'acoustic_analysis': {'total_duration_sec': 10, 'speech_time_sec': 8},
             'transcription': 'Tenemos un plan claro para todos.', 'words': [{'word': 'Tenemos', 'start': 0, 'end': 1}],
             'metrics': {'score_wpm': 80, 'score_fluidez': 80, 'score_diccion': 80}}
    analyzer = MagicMock(); analyzer.process_audio.return_value = audio
    monkeypatch.setattr(pipeline, 'AudioAnalyzer', lambda **_kwargs: analyzer)
    judge = MagicMock(); judge.evaluate_response.return_value = judge_result()
    monkeypatch.setattr(pipeline, 'LLMJudgeService', lambda **_kwargs: judge)
    monkeypatch.setattr(pipeline.httpx, 'Client', MagicMock())
    monkeypatch.setattr(pipeline, 'OpenAI', MagicMock())
    narratives = []
    def narrative(**kwargs):
        narratives.append(copy.deepcopy(kwargs['consolidated_json']))
        return {'desempeno_observado': {'fortalezas': [], 'oportunidades_desarrollo': []}}
    monkeypatch.setattr(pipeline, 'generate_visum_report', narrative)
    uploaded = []
    monkeypatch.setattr(pipeline, 'upload_report_to_blob', lambda _session, report: uploaded.append(copy.deepcopy(report)))
    monkeypatch.setattr(pipeline, 'persist_pipeline_results', MagicMock())
    status = MagicMock(); monkeypatch.setattr(pipeline, 'update_analysis_job_status', status)
    return database, uploaded, narratives, body_call, status, binding


@pytest.mark.parametrize('mode', ['vision_failure', 'personal', 'legacy'])
def test_real_pipeline_preserves_personal_absence_and_ignores_absolute_legacy_posture(monkeypatch, tmp_path, mode):
    database, reports, narratives, body_call, status, binding = setup_pipeline(monkeypatch, tmp_path, mode)
    pipeline.process_session_pipeline(SESSION, 'job-id', RUBRIC, f'recordings/{SESSION}.mp4',
        [{'questionId': 'question', 'sequenceNo': 1, 'startMs': 0, 'endMs': 10000}])
    assert len(reports) == len(narratives) == 1
    report = reports[0]
    assert status.call_args.args[2] == 'completed'
    persisted = database.finalize_session_analysis.call_args.kwargs
    assert persisted['area_scores']['voice'] == 80 and persisted['area_scores']['coherence'] == 60
    if mode == 'vision_failure':
        assert report['scoreExpresion'] is None
        assert report['metrics']['vision']['shoulderStabilityScore'] is None
        assert report['metrics']['vision']['bodySwayStd'] is None
        assert persisted['area_scores']['expression'] is None
        assert persisted['overall_score'] == 80
        assert report['scoringAvailability']['areaWeights'] == pytest.approx({'voice': 1/3, 'coherence': 1/3, 'empathy': 1/3})
        assert narratives[0]['evaluacion_areas']['expresion']['postura_score'] is None
    elif mode == 'personal':
        assert report['scoreExpresion'] == 85
        assert report['metrics']['vision']['shoulderStabilityScore'] == 50
        assert report['metrics']['vision']['bodySwayStd'] is None
        assert narratives[0]['evaluacion_areas']['expresion']['postura_score'] == 50
    else:
        assert report['scoreExpresion'] == 70
        body_call.assert_not_called()
    if binding is not None:
        assert body_call.call_args.args[2] is binding
        assert report['bodyContinuity']['global']['zones']['torso']['score'] is None
        assert 'vision.posture' not in narratives[0]['bandas_rubrica']
        assert 'vision.sway_tolerance' not in narratives[0]['bandas_rubrica']
    assert not (tmp_path / f'session_{SESSION}').exists()
