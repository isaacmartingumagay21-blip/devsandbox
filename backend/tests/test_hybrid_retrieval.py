import pytest
from app.database import init_db, db_session
from app.engine import hybrid_retrieval as hr
from app.engine.memory_engine import query_layered_memory

def test_rrf_combines_rankings_and_does_not_double_count_duplicates():
    assert hr.rrf([['a','b','a'],['b','c']])[0]=='b'
    assert hr.rrf([['a','a']])==hr.rrf([['a']])

def test_missing_model_is_visible_and_preserves_lexical_search(monkeypatch):
    init_db()
    monkeypatch.delenv('RETRIEVAL_MODEL_DIR',raising=False)
    hr._indexes.clear()
    result=query_layered_memory('CWE-89 SQL 参数化查询')
    assert result['retrieval']['vector_status'].startswith('unavailable')
    assert result['retrieval']['model'] is None
    assert any('CWE-89' in item['code'] for item in result['matched_items'])
    assert result['citation_integrity']

def test_visibility_and_version_filtering_precedes_recall(monkeypatch):
    init_db()
    monkeypatch.setenv('RETRIEVAL_VECTORS','0')
    intern=hr._eligible('intern','active_norms')
    supervisor=hr._eligible('enterprise','active_norms')
    assert not any(d['code']=='INTERNAL-DB-01' for d in intern)
    assert any(d['code']=='INTERNAL-DB-01' for d in supervisor)
    assert all(d['status']!='superseded' for d in intern)
    assert any(d['status']=='superseded' for d in hr._eligible('intern','episodic_history'))

def test_corpus_edit_and_permission_revocation_invalidate_index(monkeypatch):
    init_db();monkeypatch.setenv('RETRIEVAL_VECTORS','0');hr._indexes.clear()
    with db_session() as conn:
        conn.execute("INSERT INTO enterprise_norms (id,title,category,code,severity,content,created_at) VALUES ('hybrid_test','ZX9901 test','test','ZX9901','warning','ZX9901 first','2026-12-06')")
    first=hr.search('ZX9901','intern')['results']
    assert any(c['doc']['body']=='ZX9901 first' for c in first)
    with db_session() as conn:
        conn.execute("UPDATE enterprise_norms SET content='ZX9901 updated' WHERE id='hybrid_test'")
    second=hr.search('ZX9901','intern')['results']
    assert any(c['doc']['body']=='ZX9901 updated' for c in second)
    with db_session() as conn:
        conn.execute("UPDATE enterprise_norms SET access_role='enterprise_only' WHERE id='hybrid_test'")
    assert not any(c['doc']['id']=='hybrid_test' for c in hr.search('ZX9901','intern')['results'])

def test_chunking_covers_tail_and_includes_source_header():
    doc={'title':'title','code':'C-1','kind':'norm','record':{},'body':'甲'*1600+'unique_tail'}
    chunks=hr._chunks(doc)
    assert all(c.startswith('title C-1') for c in chunks)
    assert 'unique_tail' in chunks[-1]

def test_unverifiable_semantic_candidate_is_not_rendered(monkeypatch):
    init_db()
    doc={'source_id':'norm:missing','kind':'norm','id':'missing','title':'fake',
         'body':'not stored evidence','code':'FAKE','version':'v1','status':'active',
         'record':{'code':'FAKE','version':'v1'}}
    monkeypatch.setattr(hr,'search',lambda *a,**k:{'results':[{'doc':doc,'cosine':.99}],
        'vector_status':'ready','method':'test','corpus_size':1,'model':'test'})
    result=query_layered_memory('zxq_unseen')
    assert not result['matched_items']
    assert not result['citations']
    assert not result['citation_integrity']

def test_cold_vector_index_returns_without_waiting(monkeypatch,tmp_path):
    import threading,time
    init_db();hr._indexes.clear()
    monkeypatch.setenv('RETRIEVAL_MODEL_DIR',str(tmp_path))
    monkeypatch.setenv('RETRIEVAL_VECTORS','1')
    release=threading.Event();started=threading.Event()
    def blocked_build(*args):
        started.set()
        release.wait(3)
        return args[1]
    monkeypatch.setattr(hr,'_build_dense',blocked_build)
    t=time.perf_counter()
    try:
        result=hr.search('CWE-89')
        assert result['vector_status']=='warming'
        assert time.perf_counter()-t<1
        assert started.wait(1)
        # Subsequent requests also do not wait behind the inference job.
        t=time.perf_counter();hr.search('CWE-89')
        assert time.perf_counter()-t<1
    finally:
        release.set()
        with hr._lock:
            jobs=list(hr._pending.values())
            hr._pending.clear()
        for job in jobs:job.result(timeout=5)

