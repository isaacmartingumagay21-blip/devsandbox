"""Publication regression with disposable SQLite, no model or live data."""
import json
import uuid

import pytest

from app.database import db_session, init_db, utc_now_iso
from app.data.labs import get_lab_by_id
from app.engine.scoring import required_report_stages
from app.engine.training_workstations import build_workstations
from app.engine.memory_learning import (
    publish_verified_case, preview_publication, invalidate_session_knowledge,
)
from app.engine.memory_engine import detect_deprecated_code_patterns, upsert_norm_with_consolidation
from app.data.knowledge_baselines import GROUPBUY_V1_BASELINE, V1_CODE, V1_CHECKS

STARTER = 'def compute_payable(amount, discount):\n    return amount - discount\n'
FIXED = 'def compute_payable(amount, discount):\n    return max(0, amount - discount)\n'
OTHER = 'def compute_payable(amount, discount):\n    return amount - min(amount, discount)\n'

V2_CODE = '''def build_quote(subtotal_cents: int, coupon_cents: int) -> dict:
    if any(type(x) is not int or x < 0 for x in (subtotal_cents, coupon_cents)):
        raise ValueError("金额必须为非负整数分")
    discount = min(subtotal_cents, coupon_cents)
    net = subtotal_cents - discount
    shipping = 0 if net >= 9900 else 600
    return {"subtotal_cents": subtotal_cents, "discount_cents": discount,
            "merchandise_cents": net, "shipping_cents": shipping,
            "payable_cents": net + shipping}
'''

V2_HARNESS = '''from candidate import build_quote
assert build_quote(10000, 2000) == {"subtotal_cents":10000,"discount_cents":2000,
    "merchandise_cents":8000,"shipping_cents":600,"payable_cents":8600}
assert build_quote(9900, 0)["shipping_cents"] == 0
assert build_quote(9899, 0)["shipping_cents"] == 600
assert build_quote(1000, 5000)["payable_cents"] == 600
'''


@pytest.fixture
def groupbuy_scope(scope):
    with db_session() as conn:
        conn.execute("UPDATE custom_labs SET title=?,brief=?,starter_code=?,test_harness_code=?,contract_notes=? WHERE id=?",
                     ('社区团购V2配送变更', '社区团购客户追加配送要求，沿用两个整数分金额参数。',
                      V1_CODE, V2_HARNESS,
                      'V2按优惠后商品金额满9900分免运，否则另收600分；返回五字段，新增shipping_cents，券不抵配送费。',scope[0]))
        conn.execute("UPDATE tasks SET title='社区团购V2配送变更' WHERE id=?", (scope[1],))
    return scope


@pytest.mark.parametrize('action', ['coexist', 'supersede'])
def test_v2_publishes_an_explicit_scoped_evolution_and_preserves_v1(groupbuy_scope, action):
    sid,_ = session(groupbuy_scope, V2_CODE)
    plan = preview_publication(sid)
    baseline = next(c for c in plan['candidates'] if c['case_id'] == GROUPBUY_V1_BASELINE['id'])
    assert plan['requires_decision'] and not plan['old_failure_observed']
    assert baseline['status'] == 'reference' and baseline['reference_only']
    assert baseline['old_harness_hash'] != baseline['new_harness_hash']
    assert baseline['old_interfaces'][0]['returns'] == ['subtotal_cents','discount_cents','merchandise_cents','payable_cents']
    assert 'shipping_cents' in ''.join(baseline['new_requirements'])
    assert baseline['prior_implementation'] == V1_CODE
    with pytest.raises(PermissionError):
        publish_verified_case(sid)
    invalid = decision(plan, action); invalid['target_case_ids'] = []
    with pytest.raises(PermissionError):
        publish_verified_case(sid, invalid)
    invalid = decision(plan, action); invalid['comparison_fingerprint'] = 'stale'
    with pytest.raises(PermissionError):
        publish_verified_case(sid, invalid)
    invalid = decision(plan, action); invalid['reason'] = '太短'
    with pytest.raises(PermissionError):
        publish_verified_case(sid, invalid)
    published = publish_verified_case(sid, decision(plan, action))
    assert published['validation']['baseline_references'] == [GROUPBUY_V1_BASELINE['id']]
    with db_session() as conn:
        v1 = conn.execute('SELECT * FROM decision_evolutions WHERE id=?',(GROUPBUY_V1_BASELINE['id'],)).fetchone()
        assert v1['replacement_code'] == V1_CODE
        assert conn.execute('SELECT status FROM procedural_sops WHERE id=?',(v1['linked_sop_id'],)).fetchone()[0] == 'active'
        assert not conn.execute('SELECT 1 FROM memory_case_studies WHERE id=?',(v1['id'],)).fetchone()
        edge = conn.execute('SELECT * FROM memory_relations WHERE source_entity=? AND target_entity=?',
                            (published['case_id'],v1['id'])).fetchone()
        assert edge and edge['status'] == 'active'
        assert ('V1历史保留' in edge['relation']) == (action == 'supersede')
    # Later equivalent V2 work merges real evidence, not a reference's fake approval.
    repeat,_ = session(groupbuy_scope,V2_CODE)
    assert preview_publication(repeat)['recommendation'] == 'merge_evidence'
    merged = publish_verified_case(repeat)
    assert merged['case_id'] == published['case_id'] and merged['support_count'] == 2
    from app.engine.memory_engine import get_memory_overview
    overview = get_memory_overview()
    assert any(d['id'] == GROUPBUY_V1_BASELINE['id'] for d in overview['decision_evolutions'])
    learned = next(d for d in overview['decision_evolutions'] if d['id'] == published['case_id'])
    assert learned['baseline_references'][0]['case_id'] == GROUPBUY_V1_BASELINE['id']
    assert learned['baseline_decision']['action'] == action


@pytest.mark.parametrize('variant',['unrelated_business','different_parameters','no_shipping','missing_snapshot'])
def test_v1_comparison_does_not_bind_unrelated_or_underspecified_tasks(groupbuy_scope, variant):
    code = V2_CODE
    if variant == 'different_parameters':
        code = code.replace('subtotal_cents','subtotal').replace('coupon_cents','coupon')
    if variant == 'no_shipping':
        code = V1_CODE
    sid,_ = session(groupbuy_scope, code)
    with db_session() as conn:
        if variant == 'missing_snapshot':
            conn.execute('DELETE FROM training_contracts WHERE session_id=?',(sid,))
        elif variant == 'unrelated_business':
            record = conn.execute('SELECT snapshot_json FROM training_contracts WHERE session_id=?',(sid,)).fetchone()
            snapshot = json.loads(record[0])
            snapshot.update(goal='另一个业务中的报价函数', requirements=['运费另行计算shipping_cents'], interfaces=[])
            conn.execute('UPDATE training_contracts SET snapshot_json=? WHERE session_id=?', (json.dumps(snapshot),sid))
    plan = preview_publication(sid)
    assert not any(c.get('reference_only') for c in plan['candidates'])
    assert not plan['requires_decision']


def test_changed_v1_reference_requires_a_fresh_preview(groupbuy_scope):
    sid,_ = session(groupbuy_scope,V2_CODE)
    plan = preview_publication(sid)
    with db_session() as conn:
        conn.execute("UPDATE decision_evolutions SET title=title || '（补充说明）' WHERE id=?", (GROUPBUY_V1_BASELINE['id'],))
    with pytest.raises(PermissionError):
        publish_verified_case(sid,decision(plan))


def test_v2_multifile_wrapper_still_compares_the_v1_business_baseline(groupbuy_scope):
    workspace = '# --- candidate.py ---\nfrom app.pricing import calculate_amounts\n' \
        + 'def build_quote(subtotal_cents: int, coupon_cents: int) -> dict:\n' \
        + '    return calculate_amounts(subtotal_cents, coupon_cents)\n' \
        + '# --- app/pricing.py ---\n' + V2_CODE.replace('build_quote(', 'calculate_amounts(') \
        + '# --- schema.sql ---\nCREATE TABLE orders(id INTEGER PRIMARY KEY);\n'
    sid,_ = session(groupbuy_scope, workspace)
    plan = preview_publication(sid)
    assert any(c['case_id'] == GROUPBUY_V1_BASELINE['id'] for c in plan['candidates'])
    assert plan['requires_decision']


def test_v1_and_v2_acceptance_are_separate_contracts():
    import sys
    import types
    # Execute the saved V1 harness as a real import, without persistent files.
    module = types.ModuleType('candidate')
    exec(V1_CODE,module.__dict__)
    from unittest.mock import patch
    with patch.dict(sys.modules, candidate=module):
        exec(V1_CHECKS,{})
        with pytest.raises(AssertionError):
            exec(V2_HARNESS,{})
    exec(V2_CODE,module.__dict__)
    with patch.dict(sys.modules, candidate=module):
        exec(V2_HARNESS,{})
        with pytest.raises(AssertionError):
            exec(V1_CHECKS,{})


def test_publication_request_schema_resolves_and_exposes_decision_body():
    from app.main import app
    schema=app.openapi()
    body=schema['paths']['/api/enterprise/reports/{session_id}/consolidate-sop']['post']['requestBody']
    assert 'KnowledgePublishDecision' in json.dumps(body)


def insert(conn, table, **values):
    conn.execute(f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})", tuple(values.values()))


@pytest.fixture
def scope():
    init_db()
    key = uuid.uuid4().hex
    lab_id, task_id = 'lab_'+key, 'task_'+key
    norm = upsert_norm_with_consolidation('PUB-'+key, '金额封底约定', '计价', 'warning', False, '合法输入计算差额并封底为零。')
    with db_session() as conn:
        insert(conn, 'custom_labs', id=lab_id, title='封底对比测试', project_state='unstarted',
               brief='整数分金额，合法输入返回 max(0, amount-discount)。', starter_code=STARTER,
               test_harness_code='from candidate import compute_payable\nassert compute_payable(10,50)==0\n', created_at=utc_now_iso())
        insert(conn, 'tasks', id=task_id, title='封底案例', lab_id=lab_id, project_state='unstarted', mode='training',
               baseline_id='test', weights_json='{}', redlines_json=json.dumps([norm['code']]), budget_cny=1,
               pass_score=75, invite_code=key, created_at=utc_now_iso(), created_by='publication-test')
    return lab_id, task_id, norm


def session(scope, code=FIXED, old_failure=False):
    lab_id, task_id, _ = scope
    sid, subid = 's_'+uuid.uuid4().hex, 'sub_'+uuid.uuid4().hex
    now=utc_now_iso()
    stages=required_report_stages(get_lab_by_id(lab_id)['pipeline_stages'])
    with db_session() as conn:
        insert(conn,'sessions',id=sid,task_id=task_id,intern_name='隔离测试',mode='training',current_code=code,
               created_at=now,updated_at=now,supervisor_decision='approved',supervisor_submission_id=subid,
               stage_deliverables_json=json.dumps({s:{'content':'按本任务约定说明输入、设计和验收。'} for s in stages}),
               qa_answers_json=json.dumps({'understanding_score':90}))
        if old_failure:
            insert(conn,'submissions',id='failed_'+sid,session_id=sid,round_no=1,code=STARTER,diff_text='',
                   gate_passed=1,gate_issues_json='[]',sandbox_passed=0,
                   sandbox_output_json=json.dumps({'passed':False,'stdout':'AssertionError: payable must be nonnegative'}),
                   agent_review_json='{}',weighted_score=0,redline_violations_json='[]',delivery_ready=0,created_at=now)
        insert(conn,'submissions',id=subid,session_id=sid,round_no=2 if old_failure else 1,code=code,diff_text='test diff',
               gate_passed=1,gate_issues_json='[]',sandbox_passed=1,sandbox_output_json='{"passed":true}',
               agent_review_json='{}',weighted_score=95,redline_violations_json='[]',delivery_ready=1,created_at=now)
    build_workstations(sid)
    return sid,subid


def state(case_id):
    with db_session() as conn:
        return conn.execute('SELECT status FROM memory_case_studies WHERE id=?',(case_id,)).fetchone()[0]


def decision(plan, action='coexist'):
    return {'action':action,'comparison_fingerprint':plan['fingerprint'],
            'target_case_ids':[c['case_id'] for c in plan['candidates'] if not c['same_verified_change'] and c['status'] in ('published','needs_review','reference')],
            'reason':'当前已验证输入相同，但实现方式不同，按明确适用条件保留比较依据。'}


def test_cross_session_ast_dedup_and_independent_revocation(scope):
    first,_=session(scope,old_failure=True)
    a=publish_verified_case(first)
    second,_=session(scope,code='# --- candidate.py ---\n# ---- candidate.py ----\n'+FIXED.replace('    return','\n    # only formatting\n    return'))
    preview=preview_publication(second)
    assert preview['recommendation']=='merge_evidence'
    assert not preview['old_failure_observed']
    b=publish_verified_case(second)
    assert a['case_id']==b['case_id'] and b['support_count']==2
    assert publish_verified_case(second)['support_count']==2
    with db_session() as conn:
        assert conn.execute('SELECT COUNT(*) FROM memory_case_studies WHERE session_id IN (?,?)',(first,second)).fetchone()[0]==1
        invalidate_session_knowledge(conn,first)
    assert state(a['case_id'])=='published'
    assert not any(r['id']==a['case_id'] for r in detect_deprecated_code_patterns(STARTER,lab_id=scope[0]))
    with db_session() as conn:invalidate_session_knowledge(conn,second)
    assert state(a['case_id'])=='withdrawn'
    assert publish_verified_case(second)['support_count']==1


def test_different_implementation_requires_specific_current_decision(scope):
    first,_=session(scope)
    a=publish_verified_case(first)
    second,_=session(scope,OTHER)
    plan=preview_publication(second)
    assert plan['requires_decision']
    with pytest.raises(PermissionError):publish_verified_case(second)
    invalid=decision(plan);invalid['target_case_ids']=[]
    with pytest.raises(PermissionError):publish_verified_case(second,invalid)
    invalid=decision(plan);invalid['comparison_fingerprint']='stale'
    with pytest.raises(PermissionError):publish_verified_case(second,invalid)
    b=publish_verified_case(second,decision(plan))
    assert b['case_id']!=a['case_id']
    assert state(a['case_id'])==state(b['case_id'])=='published'
    assert b['comparison']['decision']['action']=='coexist'
    repeat,_=session(scope,OTHER)
    assert publish_verified_case(repeat)['case_id']==b['case_id']
    with db_session() as conn:
        history=[json.loads(r[0])['action'] for r in conn.execute('SELECT decision_json FROM memory_case_publication_log WHERE case_id=?',(b['case_id'],))]
        assert 'coexist' in history and 'merge_evidence' in history
    third,_=session(scope,OTHER.replace('min(amount, discount)','min(discount, amount)'))
    replacement=publish_verified_case(third,decision(preview_publication(third),'supersede'))
    assert state(a['case_id'])==state(b['case_id'])=='superseded'
    assert state(replacement['case_id'])=='published'
    with db_session() as conn:
        assert not conn.execute("SELECT 1 FROM memory_relations WHERE source_ref IN (?,?) AND status='active'",(a['case_id'],b['case_id'])).fetchone()
    # An old review cannot reactivate an explicitly replaced implementation.
    with pytest.raises(PermissionError):publish_verified_case(first)


def test_new_candidate_invalidates_preview(scope):
    first,_=session(scope)
    publish_verified_case(first)
    second,_=session(scope,OTHER)
    old_plan=preview_publication(second)
    third,_=session(scope,OTHER.replace('min(amount, discount)','min(discount, amount)'))
    publish_verified_case(third,decision(preview_publication(third)))
    with pytest.raises(PermissionError):publish_verified_case(second,decision(old_plan))


def test_no_failed_run_is_not_a_proved_defect_and_format_only_is_rejected(scope):
    sid,_=session(scope)
    a=publish_verified_case(sid)
    with db_session() as conn:
        c=conn.execute('SELECT * FROM memory_case_studies WHERE id=?',(a['case_id'],)).fetchone()
        assert '没有旧版失败实测' in c['why_abandoned']
        assert '已验证实现经验' in c['title']
    assert not any(r['id']==a['case_id'] for r in detect_deprecated_code_patterns(STARTER,lab_id=scope[0]))
    empty,_=session(scope,STARTER+'\n# comment only\n')
    with pytest.raises(PermissionError):publish_verified_case(empty)


def test_norm_update_revokes_all_merged_sources_and_cannot_reapprove_old_submission(scope):
    first,_=session(scope)
    a=publish_verified_case(first)
    second,_=session(scope)
    assert publish_verified_case(second)['case_id']==a['case_id']
    norm=scope[2]
    upsert_norm_with_consolidation(norm['code'],'封底约定修订','计价','warning',False,'封底之后还需满足新版本的参数约定。')
    assert state(a['case_id'])=='needs_review'
    with db_session() as conn:
        rows=conn.execute('SELECT supervisor_decision FROM sessions WHERE id IN (?,?)',(first,second)).fetchall()
        assert all(r[0]!='approved' for r in rows)
        assert not conn.execute("SELECT 1 FROM memory_case_evidence WHERE case_id=? AND status='active'",(a['case_id'],)).fetchone()
        conn.execute("UPDATE sessions SET supervisor_decision='approved' WHERE id=?",(second,))
    with pytest.raises(PermissionError):publish_verified_case(second)


def test_legacy_duplicate_cases_merge_without_deleting_history(scope):
    first,sub1=session(scope)
    a=publish_verified_case(first)
    second,sub2=session(scope)
    # Simulate an already persisted duplicate from the previous release.
    with db_session() as conn:
        c=dict(conn.execute('SELECT * FROM memory_case_studies WHERE id=?',(a['case_id'],)).fetchone())
        old_sop=c['sop_id'];c.update(id='case_'+sub2,session_id=second,submission_id=sub2,sop_id='sop_'+sub2)
        insert(conn,'memory_case_studies',**c)
        sop=dict(conn.execute('SELECT * FROM procedural_sops WHERE id=?',(old_sop,)).fetchone());sop['id']=c['sop_id']
        insert(conn,'procedural_sops',**sop)
        insert(conn,'memory_case_evidence',submission_id=sub2,case_id=c['id'],original_case_id=c['id'],session_id=second,
               validation_json='{"passed":true}',status='active',created_at=utc_now_iso())
    b=publish_verified_case(second)
    assert b['case_id']==a['case_id'] and b['support_count']==2
    assert state('case_'+sub2)=='merged'
    with db_session() as conn:
        assert conn.execute('SELECT canonical_id FROM memory_case_aliases WHERE alias_id=?',('case_'+sub2,)).fetchone()[0]==a['case_id']


def test_changed_business_contract_and_missing_snapshot_never_auto_merge(scope):
    first,_=session(scope)
    publish_verified_case(first)
    second,_=session(scope)
    with db_session() as conn:
        spec=json.loads(conn.execute('SELECT snapshot_json FROM training_contracts WHERE session_id=?',(second,)).fetchone()[0])
        spec['goal']+='新增业务条件需要主管判断。'
        conn.execute('UPDATE training_contracts SET snapshot_json=? WHERE session_id=?',(json.dumps(spec),second))
    plan=preview_publication(second)
    assert plan['requires_decision'] and plan['candidates'][0]['old_goal']!=plan['candidates'][0]['new_goal']
    with pytest.raises(PermissionError):publish_verified_case(second)
    third,_=session(scope)
    with db_session() as conn:conn.execute('DELETE FROM training_contracts WHERE session_id=?',(third,))
    # Disposable fixture only: simulate a legacy record without an acceptance snapshot.
    plan=preview_publication(third)
    assert plan['requires_decision'] and plan['recommendation']=='review_required'
    with pytest.raises(PermissionError):publish_verified_case(third)
