"""Auditable domain aliases; expands queries, never invents facts or source IDs.

This is a bounded lexical recall layer, not an embedding model. Keep the original
query for audit. New domains require vocabulary review and separate evaluation.
"""
import re

GROUPS = (
    (("领券", "抢券", "抢购", "最后一张券", "营销券", "促销券", "优惠券", "coupon", "竞态", "先读余量", "先读剩余数"),
     "并发 超卖 库存 先查后扣"),
    (("字符串插值", "字符串连接", "绑定变量", "占位符", "查询字符串", "查单服务", "查单语句", "数据库语句", "string interpolation", "bound parameters", "order queries"),
     "SQL 注入 参数化 f-string"),
    (("联系号码", "十一位电话", "移动电话", "客户电话", "电话泄露", "mobile numbers", "phone numbers"),
     "手机号 日志 脱敏 掩码"),
    (("频控", "防刷", "固定时间窗", "每秒清零", "请求计数", "相邻两秒", "时间桶", "请求配额", "fixed-window", "sliding window"),
     "限流 滑动窗口 整秒计数器"),
)

def expand_query(query):
    low=query.lower()
    additions=[]
    for aliases, canonical in GROUPS:
        # Do not broaden an already explicit technical query with extra topics.
        # Preserve precise identifiers/keywords and expand vocabulary gaps only.
        anchors=canonical.lower().split()
        if any(anchor in low for anchor in anchors):
            continue
        if any((re.search(r'(?<![a-z0-9_])'+re.escape(a)+r'(?![a-z0-9_])',low) if a.isascii() else a in low) for a in aliases):
            additions.append(canonical)
    return query + (' ' + ' '.join(additions) if additions else '')

def infer_intent(original, expanded):
    low=original.lower()
    if any(x in low for x in ('废止', '旧版')) and not any(x in low for x in ('改用', '替代', '新代码', '新写法')):
        return None
    # Preserve explicit historical dates/version questions and graph questions.
    if any(x in low for x in ('2024','2025','去年','何时','什么时候','关联','依赖','影响','属于什么域')):
        return None
    topical = any(x in expanded.lower() for x in ('库存','超卖','sql','手机号','限流','滑动窗口'))
    if not topical:
        return None
    if any(x in low for x in ('sop','步骤','流程','先后','次序','从哪','逐步','接着做','step by step','how do i')):
        return 'procedural_sop'
    if any(x in low for x in ('为什么','为何','为啥','原因','教训','修复','解决','改','不妥','不靠谱','漏洞','怎么处理','出了什么问题','why ','有什么坑','踩过什么坑')):
        return 'decision_evolution'
    return None

def unsupported_subject(query, items, paths):
    """Avoid substituting generic SQL/credential guidance for failover settings.

    This is an answer relevance guard, not an authorization decision. Empty
    evidence means unavailable under current scope, not proof that a secret exists.
    """
    low=query.lower()
    primary=('主库','数据库主节点','db-prod-master','primary database')
    failover=('切换','failover')
    if not (any(x in low for x in primary) and any(x in low for x in failover)):
        return False
    blobs=[(str(it.get('title',''))+' '+str(it.get('content',''))).lower() for it in items]+[p.lower() for p in paths]
    return not any(any(x in b for x in primary) and any(x in b for x in failover) for b in blobs)

