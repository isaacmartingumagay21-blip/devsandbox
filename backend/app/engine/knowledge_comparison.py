"""Conservative publication decisions: syntax identity is not semantic proof."""
import ast
import hashlib
import json
import re
from app.data.knowledge_cases import KNOWLEDGE_CASES

REVIEWABLE_STATUSES = ('published', 'needs_review', 'reference')

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def normalized_code(code):
    blocks=re.split(r'^#\s*-+\s*([^\n]+?)\s*-+\s*$',code or '',flags=re.M)
    def tree(text):
        try:return ast.dump(ast.parse(text),include_attributes=False)
        except SyntaxError:return 'unparsed:'+text.strip()
    if len(blocks)>1:
        # The workspace serializer may wrap a submission which already contains
        # the same file banner. Join repeated sections rather than treating an
        # empty outer wrapper as another implementation. Preserve executable
        # prefix code, so an embedded comment cannot hide an earlier statement.
        grouped={}
        if tree(blocks[0])!=tree(''):
            grouped['candidate.py']=[blocks[0]]
        for i in range(1,len(blocks),2):
            grouped.setdefault(blocks[i].strip(),[]).append(blocks[i+1])
        return [(path,tree('\n'.join(parts))) for path,parts in grouped.items()]
    return [('candidate.py',tree(code or ''))]

def contract_for(conn,session_id,lab_id,refs):
    row=conn.execute('SELECT snapshot_json FROM training_contracts WHERE session_id=?',(session_id,)).fetchone()
    spec=json.loads(row[0]) if row else {}
    return {'goal':spec.get('goal',''),'requirements':spec.get('requirements',[]),
            'interfaces':spec.get('interfaces',[]),'harness_hash':spec.get('test_harness_hash',''),
            'norm_refs':sorted(refs),'lab_id':lab_id}

def fingerprint(before,after,contract):
    return digest([normalized_code(before),normalized_code(after),contract])

def python_trees(code):
    """Inspect Python modules separately; workspace exports also contain SQL/text."""
    blocks=re.split(r'^#\s*-+\s*([^\n]+?)\s*-+\s*$',code or '',flags=re.M)
    sections=[('candidate.py',blocks[0])]
    sections.extend((blocks[i].strip(),blocks[i+1]) for i in range(1,len(blocks),2))
    for path,source in sections:
        if not path.endswith('.py'):
            continue
        try:
            tree=ast.parse(source)
        except SyntaxError:
            continue
        yield tree


def code_symbols(code):
    return {n.name for tree in python_trees(code) for n in ast.walk(tree)
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))}


def baseline_candidates(conn, current, after):
    """Match an explicit scenario family and interface, never a generic symbol alone.

    Reference seeds have no fabricated session/approval. They can prompt a scoped
    human decision but cannot supply equivalent independently verified evidence.
    """
    context=json.dumps({k:current[k] for k in ('goal','requirements','interfaces')},ensure_ascii=False).lower()
    trees=list(python_trees(after))
    for case in KNOWLEDGE_CASES:
        profile=case.get('comparison_profile')
        if not profile or not any(term in context for term in profile['context_terms']):
            continue
        if not ('配送' in context or 'shipping_cents' in context):
            continue
        functions=[n for tree in trees for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)
                   and n.name==profile['function']
                   and [arg.arg for arg in n.args.posonlyargs+n.args.args+n.args.kwonlyargs]==profile['parameters']
                   and n.args.vararg is None and n.args.kwarg is None]
        # A public wrapper may delegate the V2 result to another Python module.
        # Require the contract field in the submitted workspace, not necessarily
        # in the wrapper's own body. Acceptance still verifies actual behaviour.
        if not functions or not any(isinstance(n,ast.Constant) and n.value=='shipping_cents'
                                    for tree in trees for n in ast.walk(tree)):
            continue
        stored=conn.execute("SELECT d.* FROM decision_evolutions d JOIN procedural_sops p ON p.id=d.linked_sop_id "
                            "WHERE d.id=? AND p.status='active' AND d.access_role='all'",(case['id'],)).fetchone()
        if not stored:
            continue
        yield {'case_id':stored['id'],'title':stored['title'],'status':'reference',
               'origin':'scenario_baseline','reference_only':True,'baseline_version':case['baseline_version'],
               'same_verified_change':False,
               'differences':['V1只结算商品和优惠，不收配送费；V2新增配送规则及shipping_cents字段',
                              'V1在原需求下适用，不能将本次需求变更解释为V1原本错误',
                              'V1是预置教学基线，不是一次已签批的实习生交付；验收范围与本次任务分别记录'],
               'old_norm_refs':profile['norm_refs'],'new_norm_refs':current['norm_refs'],
               'old_requirements':profile['requirements'],'new_requirements':current['requirements'],
               'old_goal':profile['goal'],'new_goal':current['goal'],
               'old_interfaces':profile['interfaces'],'new_interfaces':current['interfaces'],
               'old_harness_hash':profile['harness_hash'],'new_harness_hash':current['harness_hash'],
               'prior_implementation':stored['replacement_code'][:6000],
               'scope_note':'仅在本次V2任务范围内记录并存或替代关系；预置V1及其原需求适用范围始终保留。'}

def comparison(conn,row,latest,before,after,refs):
    current=contract_for(conn,row['id'],row['lab_id'],refs)
    # An absent acceptance snapshot is not sufficient evidence for cross-session
    # equivalence. Same-submission retries remain idempotent independently.
    identity=fingerprint(before,after,current)
    symbols=code_symbols(after)
    candidates=[]
    for raw in conn.execute("SELECT c.*,t.lab_id,t.created_by FROM memory_case_studies c "
                            "JOIN sessions s ON s.id=c.session_id JOIN tasks t ON t.id=s.task_id "
                            "WHERE t.lab_id=? AND t.created_by=? AND c.status!='merged' ORDER BY c.created_at,c.rowid",
                            (row['lab_id'],row['created_by'])):
        c=dict(raw)
        if not symbols.intersection({s.strip() for s in c['code_symbol'].split(',')}):continue
        old=contract_for(conn,c['session_id'],c['lab_id'],json.loads(c['norm_refs_json']))
        same=fingerprint(c['deprecated_code'],c['replacement_code'],old)==identity and bool(current['harness_hash'])
        differences=[]
        if normalized_code(c['replacement_code'])!=normalized_code(after):differences.append('实现不同，不能仅凭相同用例通过认定等价')
        if normalized_code(c['deprecated_code'])!=normalized_code(before):differences.append('旧实现或修复起点不同')
        if old['norm_refs']!=current['norm_refs']:differences.append('引用规范或规范版本不同')
        if old['harness_hash']!=current['harness_hash']:differences.append('验收脚本不同')
        if not old['harness_hash'] or not current['harness_hash']:differences.append('缺少已保存的验收快照，不能自动认定等价')
        if any(old[k]!=current[k] for k in ('goal','requirements','interfaces')):differences.append('业务前提或接口约定不同')
        candidates.append({'case_id':c['id'],'title':c['title'],'status':c['status'],
                           'same_verified_change':same,'differences':differences,
                           'old_norm_refs':old['norm_refs'],'new_norm_refs':current['norm_refs'],
                           'old_requirements':old['requirements'],'new_requirements':current['requirements'],
                           'old_goal':old['goal'],'new_goal':current['goal'],
                           'old_interfaces':old['interfaces'],'new_interfaces':current['interfaces'],
                           'old_harness_hash':old['harness_hash'],'new_harness_hash':current['harness_hash'],
                           'prior_implementation':c['replacement_code'][:6000]})
    candidates.extend(baseline_candidates(conn,current,after))
    exact=[c for c in candidates if c['same_verified_change'] and c['status']=='published']
    conflicting=[c for c in candidates if not c['same_verified_change'] and c['status'] in REVIEWABLE_STATUSES]
    linked=conn.execute('SELECT case_id FROM memory_case_evidence WHERE submission_id=?',(latest['id'],)).fetchone()
    own=conn.execute('SELECT id,status FROM memory_case_studies WHERE id=?',(f"case_{latest['id']}",)).fetchone()
    duplicate=exact[0]['case_id'] if exact else linked['case_id'] if linked else own['id'] if own else None
    return {'recommendation':'merge_evidence' if exact else 'review_required' if conflicting and not duplicate else 'reactivate' if duplicate else 'new_case',
            'canonical_case_id':duplicate,'equivalent_case_ids':[c['case_id'] for c in exact],
            'requires_decision':bool(conflicting and not duplicate), 'candidates':candidates[:12],
            'fingerprint':digest([identity,candidates]),'contract':current,'proposed_implementation':after[:6000],
            'scope_note':'会话成果限同一企业、同一项目接口及已保存验收约定；预置V1只按明确业务情景与接口匹配，历史基线保留。AST相同仅用于保守去重，不证明任意程序语义等价。'}

def validate_decision(proposal,decision):
    choice=(decision or {}).get('action','auto')
    targets=list(dict.fromkeys((decision or {}).get('target_case_ids',[])))
    reason=(decision or {}).get('reason','').strip()
    if proposal['recommendation']=='merge_evidence':
        if choice!='auto':raise PermissionError('相同已验证变更应合并证据，不建立替代版本。')
        return {'action':'merge_evidence','target_case_ids':proposal['equivalent_case_ids'],'reason':'相同业务约定、规范版本、验收脚本与代码AST，合并验证来源。'}
    if proposal['requires_decision']:
        if len(proposal['candidates'])>=12:
            raise PermissionError('相关经验过多，请先整理候选范围后再进行取舍。')
        required={c['case_id'] for c in proposal['candidates'] if not c['same_verified_change'] and c['status'] in REVIEWABLE_STATUSES}
        if (decision or {}).get('comparison_fingerprint')!=proposal['fingerprint']:
            raise PermissionError('比较依据已变化或缺少预检指纹，请重新比较后再发布。')
        if choice not in ('coexist','supersede') or set(targets)!=required or len(reason)<10:
            raise PermissionError('发现相关但不同的已有经验。请先对比全部候选，明确选择保留并存或替代旧经验，并填写至少10字的取舍理由。')
    elif choice!='auto':
        raise PermissionError('比较结果已经变化，请重新预检；不可替代未列入本次比较的经验。')
    return {'action':choice if choice!='auto' else proposal['recommendation'],'target_case_ids':targets,'reason':reason or '当前范围未发现需要取舍的不同经验；仅发布本任务验证范围内的案例。'}
