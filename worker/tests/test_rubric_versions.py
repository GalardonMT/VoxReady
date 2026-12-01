"""Exact-version rubric reads and qualitative context, with no SQL/LLM network calls."""
from contextlib import nullcontext
from pathlib import Path
import json
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.scoring_rules import DEFAULT_METRIC_THRESHOLDS
from services.db_service import DatabaseService
from core.llm_judge import LLMJudgeService, SYSTEM_PROMPT

VERSION = '11111111-1111-4111-8111-111111111111'


def service(cursor):
    db = DatabaseService(connection_string='unused')
    connection = MagicMock()
    connection.cursor.return_value = cursor
    db.get_connection = lambda: nullcontext(connection)
    return db


def configured_cursor(metrics=None):
    cursor = MagicMock()
    cursor.fetchone.return_value = (VERSION, 'v-historical')
    cursor.fetchall.side_effect = [
        [('expression', 20), ('voice', 30), ('coherence', 25), ('empathy', 25)],
        [(key, json.dumps(value)) for key, value in (metrics or DEFAULT_METRIC_THRESHOLDS).items()],
        [('empathy', 'high', 'Reconoce el impacto humano')],
    ]
    return cursor


def test_exact_session_version_is_used_even_when_newer_versions_exist():
    cursor = configured_cursor()
    cfg = service(cursor).get_rubric_config(VERSION)
    assert cfg.rubric_version_id == VERSION and cfg.version_code == 'v-historical'
    assert cfg.area_weights == dict(expression=.2, voice=.3, coherence=.25, empathy=.25)
    assert cfg.descriptors['empathy']['high'] == 'Reconoce el impacto humano'
    for call in cursor.execute.call_args_list:
        assert call.args[1] == VERSION
        assert 'TOP 1' not in call.args[0]


def test_missing_session_version_never_falls_back_to_active_or_defaults():
    cursor = configured_cursor()
    cursor.fetchone.return_value = None
    with pytest.raises(ValueError, match='no está publicada'):
        service(cursor).get_rubric_config(VERSION)
    assert cursor.execute.call_count == 1


def test_database_error_fails_instead_of_changing_the_rubric_identity():
    cursor = configured_cursor()
    cursor.execute.side_effect = RuntimeError('SQL unavailable')
    with pytest.raises(RuntimeError, match='SQL unavailable'):
        service(cursor).get_rubric_config(VERSION)


def test_partial_metric_snapshot_is_not_silently_completed_with_defaults():
    cursor = configured_cursor({'voice.wpm': {'optimalLow': 110}})
    with pytest.raises(ValueError, match='incompletas'):
        service(cursor).get_rubric_config(VERSION)


def test_historical_version_without_metric_rows_keeps_its_identity():
    cursor = configured_cursor()
    cursor.fetchall.side_effect = [
        [('expression', 25), ('voice', 25), ('coherence', 35), ('empathy', 15)], [], [],
    ]
    cfg = service(cursor).get_rubric_config(VERSION)
    assert cfg.rubric_version_id == VERSION
    assert cfg.thresholds == DEFAULT_METRIC_THRESHOLDS and cfg.descriptors == {}


def test_invalid_weights_are_rejected_before_analysis():
    cursor = configured_cursor()
    cursor.fetchall.side_effect = [[('expression', 25), ('voice', 25), ('coherence', 25)]]
    with pytest.raises(ValueError, match='pesos'):
        service(cursor).get_rubric_config(VERSION)


def test_descriptors_are_passed_as_reference_data_without_overriding_system_rules():
    judge = LLMJudgeService(api_key='offline-test', base_url='https://example.invalid/v1', model='test')
    judge._client = MagicMock()
    captured = []

    class CapturedPrompt(Exception):
        pass

    def stop(**kwargs):
        captured.append(kwargs['messages'])
        raise CapturedPrompt()

    # Stop before parsing/network; capture the exact messages sent to the model.
    judge._client.beta.chat.completions.parse.side_effect = stop
    # The judge catches provider errors; its retry path must not sleep in this test.
    from unittest.mock import patch
    with patch('core.llm_judge.time.sleep'):
        try:
            judge.evaluate_response('Pregunta', ['Mensaje'], 'Contexto', 'Respuesta',
                                    rubric_descriptors={'empathy': {'high': 'Reconoce a los afectados'}})
        except Exception:
            pass
    assert captured
    assert captured[0][0] == {'role': 'system', 'content': SYSTEM_PROMPT}
    assert 'Reconoce a los afectados' in captured[0][1]['content']
    assert 'no las infieras' in captured[0][1]['content']
