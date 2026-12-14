"""Unavailable scores remain absent through SQL parameters and narrative fallback."""
from pathlib import Path
import sys
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.db_service import DatabaseService
from core.narrative_generator import _build_emergency_visum_fallback, compute_performance_tier
from test_db_service_progress import Connection


def test_sql_does_not_insert_zero_for_unavailable_expression_or_global():
    cursor = MagicMock()
    cursor.fetchone.return_value = ('00112233-4455-6677-8899-aabbccddeeff',)
    connection = Connection(cursor)
    service = DatabaseService(connection_string='offline')
    service._get_connection = lambda: connection
    service.finalize_session_analysis(session_id='public', overall_score=None, visum_report={},
        area_scores={'expression': None, 'voice': 80}, rubric_version_id='rubric',
        rubric_areas={'expression': {'id': 'expression-id'}, 'voice': {'id': 'voice-id'}})
    report = next(call for call in cursor.execute.call_args_list if 'INSERT INTO report (' in call.args[0])
    assert report.args[1][4] is None
    areas = [call for call in cursor.execute.call_args_list if 'INSERT INTO area_score' in call.args[0]]
    assert len(areas) == 1 and areas[0].args[1][-2:] == ('voice-id', 80)
    connection.commit.assert_called_once()


def test_narrative_fallback_does_not_invent_a_global_score():
    assert compute_performance_tier(None, False) == 'no_evaluable'
    fallback = _build_emergency_visum_fallback(None, False, None, {})
    assert 'No hay información suficiente' in fallback['sintesis_ejecutiva']['diagnostico_general']
    assert fallback['desempeno_observado']['fortalezas'] == []
    assert '/100' not in str(fallback)
