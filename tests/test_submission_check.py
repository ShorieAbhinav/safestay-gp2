"""The checker reports missing evidence and never treats test chats as real runs."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import config
from submission_check import check_submission


def by_name(result, name):
    return next(check for check in result['checks'] if check['check'] == name)


def test_empty_project_reports_missing_outputs_without_crashing(tmp_path):
    result = check_submission(tmp_path)
    assert not result['automated_checks_passed']
    assert result['blocking_checks'] > 0
    assert by_name(result, 'Report PDF')['status'] == 'missing'
    assert by_name(result, 'Live demo')['status'] == 'review'


def test_mocked_chat_logs_do_not_satisfy_live_evidence(tmp_path):
    outputs = tmp_path / 'outputs'
    outputs.mkdir()
    (outputs / 't5_transcripts.md').write_text('\n'.join(f'## Conversation {n}: test-{n}' for n in range(5)))
    logs = tmp_path / 'cache' / 'conversations'
    logs.mkdir(parents=True)
    for n in range(5):
        (logs / f'{n}.json').write_text(json.dumps({'id':str(n),'scope':'automated_integration_test','messages':[{'role':'assistant','status':'answered','llm_metadata':{'provider':'groq'}}]}))
    result = check_submission(tmp_path)
    assert by_name(result, 'Task 5 conversation count')['status'] == 'pass'
    assert by_name(result, 'Task 5 live execution evidence')['status'] == 'review'


def test_response_timestamps_required_for_api_cache_evidence(tmp_path):
    logs = tmp_path / 'cache' / 'conversations'
    logs.mkdir(parents=True)
    (logs / 'one.json').write_text('{}')
    assert by_name(check_submission(tmp_path), 'API response cache')['status'] == 'missing'
    api_cache = tmp_path / config.CACHE_DIR.relative_to(config.ROOT)
    api_cache.mkdir(parents=True)
    (api_cache / 'response.json').write_text(json.dumps({'retrieved_at':'2026-12-02T12:00:00+00:00','data':{'example':True}}))
    assert by_name(check_submission(tmp_path), 'API response cache')['status'] == 'pass'


def test_nonempty_example_values_are_flagged_without_printing_secrets(tmp_path):
    (tmp_path / '.env.example').write_text('GROQ_API_KEY=not-a-real-key\n')
    check = by_name(check_submission(tmp_path), 'Empty example credentials')
    assert check['status'] == 'failed'
    assert 'GROQ_API_KEY' in check['detail']
    assert 'not-a-real-key' not in json.dumps(check)


def test_task8_fallback_markdown_does_not_pass_full_group_model_gate(tmp_path):
    outputs = tmp_path / 'outputs'
    outputs.mkdir()
    for month in ('march', 'july'):
        (outputs / f't8_attractions_{month}.csv').write_text('attraction,lat,lon\nFixture,41.8,-87.6\n')
        (outputs / f't8_neighbourhoods_{month}.csv').write_text('neighbourhood\nFIXTURE\n')
        (outputs / f't8_summary_{month}.md').write_text('No LLM summary was generated; data fallback.\n')
        (outputs / f't8_provenance_{month}.json').write_text(json.dumps({'grounding': {'status': 'fallback'}}))
    result = check_submission(tmp_path)
    assert by_name(result, 'Task 8 matching month outputs')['status'] == 'pass'
    assert by_name(result, 'Task 8 March grounding evidence')['status'] == 'failed'
    assert by_name(result, 'Task 8 checked model summaries')['status'] == 'missing'
