"""Immutable body-reference handoff, without SQL network access."""
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.body_reference import load_session_body_reference
from services.db_service import DatabaseService


SESSION, USER, CLIENT, REFERENCE = (str(uuid4()) for _ in range(4))
VERSIONS = {"measurementSchemaVersion": "body-2d-v1"}


def selection(action="create_and_bind"):
    recheck = {"referenceId": REFERENCE, "status": "partial", "versions": VERSIONS,
               "recheckPolicyVersion": "seated-recheck-draft-v3"} if action == "reuse" else None
    return [REFERENCE, action, "body-reference-v1", "continuity-draft-v1",
            json.dumps({"recheck": recheck, "excludedZones": ["torso"], "reason": None}),
            json.dumps({"captureProtocolVersion": "capture-seated-v1", "referencePolicyVersion": "seated-reference-draft-v1",
                        "versions": VERSIONS, "status": "partial", "measures": {"head.offsetX": {"value": 0.2}}}),
            2, str(uuid4())]


def load(row=None, contract="body-reference-v1", column=64):
    cursor = MagicMock()
    cursor.execute.return_value = cursor
    cursor.fetchone.side_effect = [(column,), (contract,), row]
    result = load_session_body_reference(cursor, session_id=SESSION, user_id=USER, client_id=CLIENT)
    return result, cursor


@pytest.mark.parametrize("action", ["create_and_bind", "reuse"])
def test_worker_loads_exact_session_selection_and_only_owner_baseline(action):
    result, cursor = load(selection(action))
    assert result["referenceId"] == REFERENCE and result["referenceRevision"] == 2
    assert result["reference"]["measures"]["head.offsetX"]["value"] == 0.2
    query, *params = cursor.execute.call_args.args
    assert params == [SESSION, USER, CLIENT]
    assert "r.id=b.reference_id" in query and "r.user_id=b.user_id" in query and "r.client_id=b.client_id" in query
    assert "ORDER BY" not in query and "TOP" not in query


def test_worker_preserves_explicit_unavailability_without_a_default_posture():
    row = selection("unavailable"); row[0] = row[5] = row[6] = None
    row[4] = json.dumps({"recheck": None, "excludedZones": [], "reason": "user_skipped"})
    result, _ = load(row)
    assert result["mode"] == "unavailable" and result["reference"] is None


@pytest.mark.parametrize("column,contract", [(None, "body-reference-v1"), (64, None)])
def test_legacy_session_keeps_legacy_analysis(column, contract):
    result, _ = load(column=column, contract=contract)
    assert result is None


def test_missing_required_selection_never_falls_back_to_another_reference():
    with pytest.raises(ValueError, match="selección corporal confirmada"):
        load()


def test_analysis_job_context_contains_its_fixed_reference_for_downstream_pipeline():
    cursor = MagicMock()
    cursor.execute.return_value = cursor
    cursor.fetchone.side_effect = [
        (SESSION, CLIENT, USER, str(uuid4()), str(uuid4()), 'Scenario', 'Context', 'formal',
         'Audience', str(uuid4()), None, 'external', 'basic'),
        (64,), ('body-reference-v1',), selection(),
    ]
    cursor.fetchall.side_effect = [[], [], []]
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value = cursor
    db = DatabaseService(connection_string='offline')
    db._get_connection = lambda: connection
    metadata = db.get_session_context(SESSION, str(uuid4()))
    assert metadata['body_reference']['referenceId'] == REFERENCE
    assert metadata['body_reference']['reference']['measures']['head.offsetX']['value'] == 0.2
    assert metadata['user_id'] == USER and metadata['client_id'] == CLIENT


@pytest.mark.parametrize("mutation", [
    lambda row: row.__setitem__(5, None),
    lambda row: row.__setitem__(4, '{"samples": []}'),
    lambda row: row.__setitem__(5, row[5].replace('0.2', 'NaN')),
    lambda row: row.__setitem__(2, 'future-contract'),
])
def test_corrupt_or_missing_reference_stops_instead_of_using_general_thresholds(mutation):
    row = selection(); mutation(row)
    with pytest.raises(ValueError):
        load(row)
