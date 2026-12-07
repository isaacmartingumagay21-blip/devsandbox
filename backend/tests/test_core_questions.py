"""Core-topic selection, evidence adaptation and question-set version binding."""
import json
import pytest
from copy import deepcopy
from app.data.labs import GOLDEN_LABS
from app.engine import agents
from app.engine.question_planner import build_question_plan, fallback_questions, normalize_core_questions
from app.engine.question_context import question_context
from test_quality_workflow import roles
from test_assessment_policy import setup_custom, CODE, fake_model
from app.database import db_session


@pytest.mark.parametrize('historical_value', [[], None, {'qa_pairs': None, 'item_scores': None}])
def test_generate_questions_with_unanswered_or_legacy_sibling_sessions(roles, historical_value):
    c, student, _, _, current, url = setup_custom(roles)
    for _ in range(2):
        sibling = c.post('/api/intern/sessions', headers=student, json={'task_id': current['task_id']})
        assert sibling.status_code == 200
        sid = sibling.json()['session_id']
        with db_session() as conn:
            conn.execute('UPDATE sessions SET qa_answers_json=? WHERE id=?', (json.dumps(historical_value), sid))
        if not isinstance(historical_value, dict):
            assert c.get('/api/intern/sessions/'+sid, headers=student).json()['qa_evaluation'] == {}
    submitted = c.post(url+'/submit', headers=student, json={'code': CODE})
    assert submitted.status_code == 200 and submitted.json()['latest_submission']['sandbox_passed']
    generated = c.post(url+'/targeted-qa/generate', headers=student)
    assert generated.status_code == 200, generated.text
    assert len(generated.json()['questions']) == 2
    assert c.post(url+'/targeted-qa/generate', headers=student).json()['questions'] == generated.json()['questions']


MONEY = {
    'id': 'lab_custom_money', 'brief': '只实现订单优惠结算，不收配送费，不需要限流。', 'is_custom': True,
    'contract_notes': '实际优惠discount_cents=min(subtotal_cents,coupon_cents)，优惠不能超过商品金额。\n应付payable_cents=subtotal_cents-discount_cents，实付最低0。\n两个参数必须是非负整数，非法输入和布尔值抛ValueError。',
    'project_files': [],
}
MONEY_CODE = '# --- app/pricing.py ---\ndef quote(subtotal_cents, coupon_cents):\n    if type(subtotal_cents) is not int or subtotal_cents < 0:\n        raise ValueError("invalid")\n    discount_cents = min(subtotal_cents, coupon_cents)\n    payable_cents = subtotal_cents - discount_cents\n    return payable_cents\n'


def test_money_topics_are_business_results_not_module_layering():
    plan = build_question_plan(MONEY, MONEY_CODE, '')
    topics = {f['focus_id'] for f in plan['focuses']}
    assert topics == {'discount', 'settlement'}
    questions = fallback_questions(plan)
    assert all(q['file_path'] == 'app/pricing.py' for q in questions)
    assert all(q['file_line'] == int(q['line_ref'][1:])-1 for q in questions)
    assert all('分层' not in q['question'] and '限流' not in q['question'] for q in questions)


def test_thin_api_forwarder_cannot_displace_actual_business_calculation():
    code = '# --- candidate.py ---\nfrom app.pricing import quote\ndef build_quote(subtotal_cents, coupon_cents):\n    """入口只转发。"""\n    return quote(subtotal_cents, coupon_cents)\n\n' + MONEY_CODE
    plan = build_question_plan(MONEY, code, '')
    assert all(item['code']['path']=='app/pricing.py' for item in plan['focuses'])
    assert all(item['code']['symbol']=='quote' for item in plan['focuses'])
    assert all('return quote(' not in item['code']['excerpt'] for item in plan['focuses'])


def test_different_projects_select_different_core_rules():
    selected = {}
    for key in ('lab_concurrency_hotfix', 'lab_sqli_redaction', 'lab_ratelimit_api'):
        lab = GOLDEN_LABS[key]
        plan = build_question_plan(lab, lab['reference_code'], '')
        selected[key] = {f['focus_id'] for f in plan['focuses']}
    assert selected['lab_concurrency_hotfix'] == {'inventory', 'atomicity'}
    assert selected['lab_sqli_redaction'] == {'isolation', 'privacy'}
    assert selected['lab_ratelimit_api'] == {'rate', 'refund'}


def test_model_cannot_confuse_aggregate_line_numbers_with_file_local_lines():
    plan = build_question_plan(MONEY, MONEY_CODE, '')
    raw = [{'focus_id': f['focus_id'], 'line_ref': f"L{f['code']['line']:03d}",
            'question': f"请解释{f['focus']}如何用当前代码保证订单金额正确，并给出对应业务输入与输出。"} for f in plan['focuses']]
    assert normalize_core_questions(raw, plan, MONEY_CODE)
    raw[0]['question'] += ' 请结合第5行解释。'
    assert normalize_core_questions(raw, plan, MONEY_CODE) is None
    raw[0]['question'] = raw[0]['question'].replace('第5行', 'L005')
    assert normalize_core_questions(raw, plan, MONEY_CODE) is None


def test_actual_prior_validation_failure_changes_second_focus_and_reason():
    base = build_question_plan(MONEY, MONEY_CODE, '')
    adapted = build_question_plan(MONEY, MONEY_CODE, '', {'previous_failures': [{'stdout': 'invalid None input was accepted'}], 'hint_level': 2})
    assert base['focuses'][0]['focus_id'] == adapted['focuses'][0]['focus_id'] == 'discount'
    assert adapted['focuses'][1]['focus_id'] == 'input'
    assert '薄弱点' in adapted['focuses'][1]['selection_reason']
    assert '提示' in adapted['focuses'][1]['selection_reason']


def test_customer_shipping_change_only_enters_plan_when_published():
    changed = deepcopy(MONEY)
    changed['contract_notes'] += '\n客户变更：优惠后商品金额满9900分包邮，不足9900分收配送费600分；配送费不能用优惠券抵扣。'
    plan = build_question_plan(changed, MONEY_CODE + '\nshipping_cents = 600\n', '')
    assert 'shipping' in {f['focus_id'] for f in plan['focuses']}
    assert 'shipping' not in {f['focus_id'] for f in build_question_plan(MONEY, MONEY_CODE, '')['focuses']}


def test_changed_code_rebinds_question_ids_and_model_must_follow_plan():
    plan = build_question_plan(MONEY, MONEY_CODE, '')
    before = fallback_questions(plan)
    after = fallback_questions(build_question_plan(MONEY, MONEY_CODE.replace('min(', 'max('), ''))
    assert {q['id'] for q in before}.isdisjoint(q['id'] for q in after)
    raw = [{'focus_id':f['focus_id'], 'line_ref':f"L{f['code']['line']:03d}", 'question':f"本题关注{f['focus']}：请解释当前业务输入如何经过这段代码得到最终金额，并说明相应的业务规则。"} for f in plan['focuses']]
    raw[1]['question'] += ' 请再举一个不同边界并给出预期结果。'
    assert normalize_core_questions(raw, plan, MONEY_CODE)
    raw[0]['question'] = '如果未来增加另一入口和装饰器，你将怎样设计模块分层？'
    assert normalize_core_questions(raw, plan, MONEY_CODE) is None
    raw[0]['question'] = '请解释该业务规则如何保证订单金额正确，并给出业务输入与输出。'
    raw[0]['line_ref'] = 'L9999'
    assert normalize_core_questions(raw, plan, MONEY_CODE) is None


def test_generated_question_set_is_idempotent_and_new_code_rejects_old_answers(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, _, _, session, url = setup_custom(roles)
    c.post(url+'/submit', headers=student, json={'code':CODE})
    first = c.post(url+'/targeted-qa/generate', headers=student).json()
    assert all(q.get('focus') and q.get('question_policy') for q in first['questions'])
    second = c.post(url+'/targeted-qa/generate', headers=student).json()
    assert second['questions'] == first['questions'] and second['reused_current_set']
    c.post(url+'/submit', headers=student, json={'code':CODE+'\n# another version\n'})
    newer = c.post(url+'/targeted-qa/generate', headers=student).json()['questions']
    assert {q['id'] for q in newer}.isdisjoint(q['id'] for q in first['questions'])
    old_answers = [{'id':q['id'],'answer':'旧版本回答内容足够长，但不属于当前轮次。'} for q in first['questions']]
    assert c.post(url+'/targeted-qa/submit', headers=student, json={'answers':old_answers}).status_code == 400


def test_low_answer_feedback_is_retained_for_next_submission_context(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, _, _, session, url = setup_custom(roles)
    c.post(url+'/submit', headers=student, json={'code':CODE})
    questions = c.post(url+'/targeted-qa/generate', headers=student).json()['questions']
    c.post(url+'/targeted-qa/submit', headers=student, json={'answers':[{'id':q['id'],'answer':'不会'} for q in questions]})
    c.post(url+'/submit', headers=student, json={'code':CODE+'\n# revised\n'})
    from app.routers.intern import _load_session_and_task
    context = question_context(_load_session_and_task(session['session_id']))
    assert context['previous_questions'] and context['weak_topics']


def test_model_questions_are_accepted_when_grounded_and_grader_sees_actual_code(roles, monkeypatch):
    fake_model(monkeypatch)
    c, student, _, lab, session, url = setup_custom(roles)
    c.post(url+'/submit', headers=student, json={'code':CODE})
    from app.routers.intern import _load_session_and_task
    bundle = _load_session_and_task(session['session_id'])
    plan = build_question_plan(lab, bundle['row']['current_code'], bundle['subs'][0]['diff_text'], question_context(bundle))
    raw = [{'focus_id':f['focus_id'], 'line_ref':f"L{f['code']['line']:03d}",
            'question':f"本题关注{f['focus']}，依据{f['source_rule']}。请解释第{i+1}个核心业务情景中的输入、计算与输出如何对应当前实现。"} for i,f in enumerate(plan['focuses'])]
    monkeypatch.setattr(agents, 'call_reasoner', lambda *a, **k: {'ok':True,'content':json.dumps({'questions':raw},ensure_ascii=False)})
    generated = c.post(url+'/targeted-qa/generate', headers=student).json()
    assert not generated['offline_fallback']
    assert all(q['generation_source']=='model_with_evidence_plan' for q in generated['questions'])
    prompts = []
    def judge(*args, **kwargs):
        prompts.append(args[1])
        return {'ok':True,'data':{'understanding_score':88,'verdict':'基本掌握','feedback':'按实际代码核验'}}
    monkeypatch.setattr(agents, 'call_chat_json', judge)
    result = c.post(url+'/targeted-qa/submit', headers=student, json={'answers':[{'id':q['id'],'answer':'结合当前输入与业务规则逐步解释计算及异常边界。'} for q in generated['questions']]})
    assert result.status_code==200
    assert prompts and 'def calc(value)' in prompts[0] and 'raise ValueError' in prompts[0]
