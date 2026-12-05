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

STARTER = 'def compute_payable(amount, discount):\n    return amount - discount\n'
FIXED = 'def compute_payable(amount, discount):\n    return max(0, amount - discount)\n'
OTHER = 'def compute_payable(amount, discount):\n    return amount - min(amount, discount)\n'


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
            'target_case_ids':[c['case_id'] for c in plan['candidates'] if not c['same_verified_change'] and c['status'] in ('published','needs_review')],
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
