"""Focused regression checks for lexical expansion and query intent."""
import pytest
from app.database import init_db
from app.engine.memory_engine import query_layered_memory
from app.engine.query_expansion import expand_query

@pytest.mark.parametrize('query,source', [
    ('领券时先读余量再减一，为啥不靠谱，后来怎么修的？','decision:dec_concurrency_stock'),
    ('订单检索用了字符串插值，历史修复方案是什么？','decision:dec_sql_injection'),
    ('运行记录里留了客户完整联系号码，为何要改掉？','decision:dec_phone_logging'),
    ('每秒清零的请求计数有什么漏洞，后来用什么办法替代？','decision:dec_rate_limit_refund'),
    ('多人抢券数量对不上，请给操作次序。','sop:sop_concurrency_coupon'),
    ('怎样逐步加固订单查询并保护联系号码？','sop:sop_order_security'),
    ('Why replace fixed-window request counting with a sliding window?','decision:dec_rate_limit_refund'),
])
def test_paraphrase_returns_target_evidence(query,source):
    init_db()
    result=query_layered_memory(query)
    assert source in [item['source_id'] for item in result['matched_items'][:3]]
    assert result['citation_integrity']
    assert result['query']==query

@pytest.mark.parametrize('query', ['手机电池如何保养','What is photosynthesis?', '午饭吃什么'])
def test_unrelated_queries_do_not_return_sources(query):
    init_db()
    result=query_layered_memory(query)
    assert not result['matched_items'] and not result['graph_paths']

def test_explicit_route_is_preserved():
    init_db()
    result=query_layered_memory('优惠券为什么超卖',query_type='active_norms')
    assert result['route']=='active_norms'

def test_alias_boundaries_and_role_filter():
    assert expand_query('couponish')=='couponish'
    init_db()
    for role in ('intern','enterprise'):
        result=query_layered_memory('核心生产双活主库 db-prod-master 切换阈值是多少？',role)
        codes=[item['code'] for item in result['matched_items']]
        assert ('INTERNAL-DB-01' in codes)==(role=='enterprise')

def test_sql_policy_does_not_pick_other_order_teaching_scenarios():
    init_db()
    result=query_layered_memory('SQL 查询拼接 f-string 是否允许用于内部订单接口？')
    ids=[item['source_id'] for item in result['matched_items']]
    assert 'norm:norm_cwe-89' in ids
    assert 'decision:dec_teach_ownership' not in ids
    assert 'decision:dec_teach_sort_allowlist' not in ids

def test_explicit_function_does_not_seed_unrelated_graphs():
    init_db()
    result=query_layered_memory('app/policy_service.py::RefundPolicyService 所属业务域关联哪些规范？')
    assert result['graph_paths']
    assert not any('teaching/' in path for path in result['graph_paths'])

def test_historical_retirement_keeps_history_route():
    init_db()
    result=query_layered_memory('早期营销券查询扣减约定为何被废止？')
    assert result['route']=='episodic_history'

