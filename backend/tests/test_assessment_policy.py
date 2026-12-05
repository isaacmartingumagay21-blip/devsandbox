"""Regression for premature scores, out-of-scope model criticism and repeat grading."""
from test_quality_workflow import roles
from conftest import complete_materials
from app.engine import agents
from app.database import db_session


CODE = 'def calc(value):\n    if type(value) is not int or value < 0:\n        raise ValueError("invalid")\n    return value\n'


def setup_custom(roles):
    client, student, _, teacher, _ = roles
    lab = client.post('/api/enterprise/labs', headers=teacher, json={
        'title': '结算范围与评分核验', 'project_state': 'unstarted',
        'brief': '仅计算非负整数金额，不收配送费，不需要限流或HTTP错误码。',
        'contract_notes': 'calc只接受非负整数，返回原整数；其他输入抛ValueError。',
        'starter_code': 'def calc(value):\n    raise NotImplementedError()\n',
        'test_harness_code': 'from candidate import calc\nassert calc(100)==100\nassert calc(0)==0\ntry:\n calc(None)\nexcept ValueError:\n pass\nelse:\n raise AssertionError("must reject None")\n',
    }).json()['lab']
    task = client.post('/api/enterprise/tasks', headers=teacher, json={'lab_id': lab['id'], 'pass_score': 75}).json()
    client.post('/api/intern/tasks/join', headers=student, json={'invite_code': task['invite_code']})
    session = client.post('/api/intern/sessions', headers=student, json={'task_id': task['id']}).json()
    return client, student, teacher, lab, session, '/api/intern/sessions/' + session['session_id']


def fake_model(monkeypatch):
    calls = []
    def review(**kwargs):
        calls.append(kwargs)
        return {'stage_scores': {s: 35 if '压测' in s else 55 for s in kwargs['lab']['pipeline_stages']},
                'project_defects': [{'line': 1, 'severity': 'redline', 'rule_code': 'CWE-362', 'title': '缺少限流和配送费', 'plain_explanation': '超出工单的模型判断'}],
                'personal_gaps': ['未实现配送'], 'architect_summary': '伪造扣分建议', 'offline_fallback': False}
    monkeypatch.setattr(agents, 'run_multi_agent_review', review)
    return calls


def test_out_of_scope_model_never_grades_missing_stages_or_overrides_tests(roles, monkeypatch):
    calls = fake_model(monkeypatch)
    c, student, teacher, lab, session, url = setup_custom(roles)
    state = c.post(url + '/submit', headers=student, json={'code': CODE}).json()
    review = state['latest_submission']['agent_review']
    assert state['latest_submission']['sandbox_passed']
    assert review['stage_scores'] == {'核心编码实现': 100.0, '限流与边界压测': 100.0}
    assert review['raw_model_stage_scores']['靶向追问与规范交付'] == 55
    assert review['review_suggestions'] and not review['project_defects']
    assert not state['latest_submission']['redline_violations']
    assert state['latest_score'] is None
    assert not state['latest_report']['scoring_complete']
    assert 'certificate' not in state['latest_report']
    assert state['assessment']['stage_states']['靶向追问与规范交付']['status'] == 'pending'
    assert c.post('/api/enterprise/reports/' + session['session_id'] + '/decision', headers=teacher, json={'decision': 'approved'}).status_code == 409
    detail = c.get('/api/enterprise/reports/' + session['session_id'], headers=teacher).json()
    assert detail['latest_score'] is None and detail['certificate'] is None
    assert '靶向追问与规范交付' not in detail['stage_scores']
    assert '唯一业务验收范围' in calls[0]['static_prefix']
    assert '不收配送费' in calls[0]['static_prefix']
    assert state['workstations']['contract']['scoring_policy']['version'] == 'evidence-grading-v1'


def test_identical_code_reuses_evaluation_but_still_runs_tests_and_version_changes_invalidate(roles, monkeypatch):
    calls = fake_model(monkeypatch)
    c, student, _, _, _, url = setup_custom(roles)
    first = c.post(url + '/submit', headers=student, json={'code': CODE}).json()
    second = c.post(url + '/submit', headers=student, json={'code': CODE}).json()
    assert len(calls) == 1
    assert second['latest_submission']['round_no'] == 2
    assert second['latest_submission']['agent_review']['evaluation_reused']
    assert first['latest_submission']['agent_review']['evaluation_evidence_hash'] == second['latest_submission']['agent_review']['evaluation_evidence_hash']
    with db_session() as conn:
        conn.execute("UPDATE enterprise_norms SET content=content || ' revision' WHERE code='ENG-01'")
    third = c.post(url + '/submit', headers=student, json={'code': CODE}).json()
    assert len(calls) == 2
    assert third['latest_submission']['agent_review']['evaluation_evidence_hash'] != second['latest_submission']['agent_review']['evaluation_evidence_hash']


def test_complete_flow_final_score_then_edit_invalidates_qa_and_approval(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, teacher, _, session, url = setup_custom(roles)
    c.post(url + '/submit', headers=student, json={'code': CODE})
    done = complete_materials(c, session['session_id'], student)
    assert done['latest_report']['scoring_complete']
    assert done['latest_score'] is not None and done['latest_report']['certificate']
    assert done['latest_report']['stage_scores']['靶向追问与规范交付'] == done['qa_evaluation']['understanding_score']
    decision = '/api/enterprise/reports/' + session['session_id'] + '/decision'
    assert c.post(decision, headers=teacher, json={'decision': 'approved'}).status_code == 200
    edited = c.post(url + '/submit', headers=student, json={'code': CODE + '\n# implementation revision\n'}).json()
    assert edited['qa_evaluation'] == {} and edited['latest_score'] is None
    assert edited['supervisor_decision'] == 'pending'
    assert not edited['latest_report']['delivery_ready']
    assert c.post(decision, headers=teacher, json={'decision': 'approved'}).status_code == 409


def test_failed_tests_and_unrun_tests_have_distinct_evidence(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, _, _, _, url = setup_custom(roles)
    failed = c.post(url + '/submit', headers=student, json={'code': 'def calc(value):\n    return -1\n'}).json()
    assert failed['assessment']['stage_scores']['核心编码实现'] == 40
    assert failed['assessment']['stage_scores']['限流与边界压测'] == 0
    assert failed['latest_score'] is None
    blocked = c.post(url + '/submit', headers=student, json={'code': 'def broken(:\n pass'}).json()
    assert '限流与边界压测' not in blocked['assessment']['stage_scores']
    assert c.post(url + '/targeted-qa/generate', headers=student).status_code == 409


def test_report_reuse_is_content_based_and_pm_is_deterministic(roles, monkeypatch):
    c, student, _, _, _, url = setup_custom(roles)
    model_calls = []
    def evaluate(*args, **kwargs):
        model_calls.append(kwargs)
        return {'ok': True, 'data': {'score': 88, 'summary': '契约覆盖', 'strengths': [], 'improvements': []}}
    monkeypatch.setattr(agents, 'call_chat_json', evaluate)
    q = {'message': '请解释这个项目的业务目标'}
    assert c.post(url + '/chat', headers=student, json=q).json()['pm_reply']['reply'] == c.post(url + '/chat', headers=student, json=q).json()['pm_reply']['reply']
    assert not model_calls
    report = {'stage_name': '模糊需求澄清', 'content': '一、目标：只计算整数金额。\n二、边界：非法输入抛ValueError，不收配送费。'}
    a = c.post(url + '/stage-deliverable', headers=student, json=report).json()
    b = c.post(url + '/stage-deliverable', headers=student, json=report).json()
    assert len(model_calls) == 1
    assert a['stage_deliverables'][report['stage_name']]['score'] == b['stage_deliverables'][report['stage_name']]['score']


def test_custom_fallback_questions_never_import_coupon_inventory_scenario(roles):
    c, student, _, _, _, url = setup_custom(roles)
    c.post(url + '/submit', headers=student, json={'code': CODE})
    questions = c.post(url + '/targeted-qa/generate', headers=student).json()['questions']
    assert len(questions) == 2
    assert all('SQLite' not in q['question'] and '库存' not in q['question'] and 'BEGIN' not in q['question'] for q in questions)


def test_full_project_helper_validation_and_editing_non_entry_file(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, teacher, _, _, _ = setup_custom(roles)
    files = [{'path': 'candidate.py', 'editable': True, 'content': 'from app.pricing import calc\n'},
             {'path': 'app/__init__.py', 'editable': False, 'content': ''},
             {'path': 'app/pricing.py', 'editable': False, 'content': CODE}]
    lab = c.post('/api/enterprise/labs', headers=teacher, json={
        'title': '多文件金额校验回归', 'project_state': 'unstarted', 'brief': '按当前接口约定校验非负整数金额，不需要限流。',
        'starter_code': files[0]['content'], 'project_files': files,
        'contract_notes': 'calc接受非负整数；None、布尔值、负数抛ValueError。',
        'test_harness_code': 'from candidate import calc\nassert calc(1)==1\nfor bad in [None,True,-1]:\n try:\n  calc(bad)\n except ValueError:\n  pass\n else:\n  raise AssertionError("invalid accepted")\n',
    }).json()['lab']
    task = c.post('/api/enterprise/tasks', headers=teacher, json={'lab_id': lab['id']}).json()
    c.post('/api/intern/tasks/join', headers=student, json={'invite_code': task['invite_code']})
    session = c.post('/api/intern/sessions', headers=student, json={'task_id': task['id']}).json()
    url = '/api/intern/sessions/' + session['session_id']
    passed = c.post(url + '/submit', headers=student, json={'code': files[0]['content'], 'project_files': files}).json()
    assert passed['latest_submission']['sandbox_passed']
    assert passed['assessment']['stage_scores']['限流与边界压测'] == 100
    first_hash = passed['latest_submission']['agent_review']['evaluation_evidence_hash']
    files[2]['content'] = 'def calc(value):\n    return value\n'
    failed = c.post(url + '/submit', headers=student, json={'code': files[0]['content'], 'project_files': files}).json()
    assert not failed['latest_submission']['sandbox_passed']
    assert failed['assessment']['stage_scores']['限流与边界压测'] == 0
    assert failed['latest_submission']['agent_review']['evaluation_evidence_hash'] != first_hash


def test_customer_change_uses_new_test_contract_without_rewriting_original(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, teacher, _, _, old_url = setup_custom(roles)
    c.post(old_url + '/submit', headers=student, json={'code': CODE})
    original = c.get(old_url, headers=student).json()['workstations']['contract_hash']
    lab = c.post('/api/enterprise/labs', headers=teacher, json={
        'title': '客户追加配送费的变更工单', 'brief': '客户变更：不足9900分增加600分配送费，其他条件沿用原版。',
        'contract_notes': 'calc输入非负整数商品金额，低于9900时返回金额加600，否则返回原金额。',
        'starter_code': CODE, 'test_harness_code': 'from candidate import calc\nassert calc(9800)==10400\nassert calc(9900)==9900\n',
    }).json()['lab']
    task = c.post('/api/enterprise/tasks', headers=teacher, json={'lab_id': lab['id']}).json()
    c.post('/api/intern/tasks/join', headers=student, json={'invite_code': task['invite_code']})
    sid = c.post('/api/intern/sessions', headers=student, json={'task_id': task['id']}).json()['session_id']
    changed = c.post('/api/intern/sessions/' + sid + '/submit', headers=student, json={'code': CODE}).json()
    assert not changed['latest_submission']['sandbox_passed']
    assert c.get(old_url, headers=student).json()['workstations']['contract_hash'] == original
    assert c.get(old_url, headers=student).json()['latest_submission']['sandbox_passed']
