"""Three-Layer Engineering Memory Engine:
1. Episodic Memory: Timeline-aware norms with write-time conflict detection & versioned superseding.
2. Semantic Memory: Cross-modal relation graph (Code Symbol <-> Domain <-> Incident <-> Norm) with multi-hop BFS.
3. Procedural Memory: Complete, ordered troubleshooting/engineering SOPs consolidated from verified episodes.
"""

import ast
from collections import deque
import difflib
import json
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from app.database import db_session, new_id, utc_now_iso
from app.engine.sanitizer import sanitize_text
from app.engine.memory_evidence import attach_source_evidence
from app.engine.query_expansion import expand_query, infer_intent, unsupported_subject
from app.data.knowledge_cases import CASE_BY_ID, teaching_metadata, decision_content

TOPIC_LABELS: Dict[str, str] = {
    "concurrency_stock": "高并发原子事务与锁控制",
    "sql_injection": "SQL 参数化防注入",
    "phone_logging": "日志个人敏感信息脱敏",
    "rate_limit_refund": "滑动窗口限流与契约边界",
}

LAB_DEFAULT_TOPICS: Dict[str, List[str]] = {
    "lab_concurrency_hotfix": ["concurrency_stock"],
    "lab_sqli_redaction": ["sql_injection", "phone_logging"],
    "lab_ratelimit_api": ["rate_limit_refund"],
}

RULE_TO_TOPIC: Dict[str, str] = {
    "CWE-362": "concurrency_stock",
    "ENG-01": "concurrency_stock",
    "CWE-89": "sql_injection",
    "CWE-532": "phone_logging",
    "ENG-02": "rate_limit_refund",
    "ENG-03": "rate_limit_refund",
    "SLA-2026-01": "rate_limit_refund",
}


TOPIC_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "phone_logging": ("手机号", "phone", "脱敏", "明文", "日志", "cwe-532", "掩码"),
    "concurrency_stock": ("超卖", "并发", "库存", "先查后扣", "原子更新", "事务锁", "begin immediate", "cwe-362"),
    "sql_injection": ("sql", "注入", "拼接", "f-string", "参数化", "cwe-89"),
    "hardcoded_secret": ("硬编码", "密钥", "密码", "api key", "sk-", "cwe-798"),
    "rate_limit_refund": ("限流", "滑动窗口", "429", "退款", "拆封", "eng-02", "eng-03"),
}

STOP_WORDS = {"允许", "必须", "当前", "是否", "能不能", "到底", "有关", "对应", "哪次", "相关", "处理", "用于", "怎么", "如何", "什么", "哪些", "为什么", "按照", "以及", "现在", "旧版", "新版", "要求", "规范", "标准", "手机", "the", "is", "was", "what", "why", "how", "do", "i", "in", "with", "and", "of", "to", "a", "an", "it", "for"}


def _bump_version(version_str: str) -> str:
    m = re.search(r"v?(\d+)(?:\.(\d+))?", str(version_str or "v1.0"))
    if not m:
        return "v2.0"
    major = int(m.group(1))
    return f"v{major + 1}.0"


def _detect_topics(text: str) -> Set[str]:
    low = (text or "").lower()
    matched: Set[str] = set()
    for topic, kws in TOPIC_PATTERNS.items():
        if any(kw in low for kw in kws):
            matched.add(topic)
    return matched


def _extract_terms(text: str) -> List[str]:
    raw_tokens = re.findall(r"[A-Za-z0-9_.\-/]+|[\u4e00-\u9fff]{2,6}", (text or ""))
    terms: List[str] = []
    for tok in raw_tokens:
        tok = tok.lower()
        if len(tok) < 2 or tok in STOP_WORDS:
            continue
        terms.append(tok.lower())
        if re.fullmatch(r"[\u4e00-\u9fff]{4,6}", tok):
            # Add overlapping 2-char Chinese bigrams for Chinese phrases without whitespace
            for i in range(0, len(tok) - 1):
                bg = tok[i : i + 2]
                if bg not in STOP_WORDS:
                    terms.append(bg)
    # Deduplicate preserving order
    seen: Set[str] = set()
    out: List[str] = []
    for t in terms:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def analyze_norm_conflict(
    code: str,
    title: str,
    content: str,
    existing_norms: List[Dict[str, Any]],
    supersedes_codes: Optional[List[str]] = None,
    access_role: str = "all",
) -> Dict[str, Any]:
    """Topic similarity suggests related knowledge; only explicit replacements retire it."""
    clean_code = code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,79}", clean_code):
        raise ValueError("规范编号仅支持字母、数字、下划线、点和短横线，不能包含版本后缀。")
    active = [n for n in existing_norms if n.get("status", "active") == "active"]
    by_code = {n["code"].upper(): n for n in active}
    explicit = list(dict.fromkeys(c.strip().upper() for c in (supersedes_codes or []) if c.strip()))
    unknown = [c for c in explicit if c not in by_code]
    if unknown:
        raise ValueError("待替代规范不存在或已失效，请重新预检：" + ", ".join(unknown))
    targets = [by_code[c] for c in explicit]
    if clean_code in by_code and clean_code not in explicit:
        targets.insert(0, by_code[clean_code])
    if any(t.get("access_role", "all") != access_role for t in targets):
        raise ValueError("不能跨阅读范围替代知识；请保持原范围或另建条目。")
    topics = _detect_topics(f"{title} {content}")
    related = [
        {"code": n["code"], "title": n["title"], "version": n.get("version", "v1.0")}
        for n in active
        if n not in targets and n.get("access_role", "all") == access_role
        and topics & _detect_topics(f"{n['title']} {n['content']}")
    ]
    same = by_code.get(clean_code)
    action = "revise" if same else "supersede_explicit" if targets else "add"
    reason = (
        "同编号修订，归档旧版并保留版本来源。" if same else
        "按主管明确指定的替代关系归档：" + ", ".join(explicit) if targets else
        "作为新知识写入；主题相近不代表冲突，相关条目继续有效。"
    )
    return {
        "action": action, "target_norm": targets[0] if targets else None,
        "target_norms": targets, "related_norms": related,
        "next_version": _bump_version(same.get("version", "v1.0")) if same else "v1.0",
        "reason": reason,
    }


def upsert_norm_with_consolidation(
    code: str,
    title: str,
    category: str,
    severity: str,
    is_redline: bool,
    content: str,
    access_role: str = "all",
    effective_date: Optional[str] = None,
    supersedes_codes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Write incoming norm through desensitization + write-time conflict consolidation (never blind overwrite)."""
    sanitized = sanitize_text(content)
    clean_code = code.strip().upper()
    eff_date = effective_date or utc_now_iso()[:10]
    role = access_role if access_role in ("all", "enterprise_only") else "all"

    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing_rows = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms").fetchall()]
        conflict = analyze_norm_conflict(clean_code, title, sanitized["sanitized_text"], existing_rows, supersedes_codes, role)

        archived_refs: List[str] = []
        targets = conflict.get("target_norms") or ([conflict["target_norm"]] if conflict["target_norm"] else [])
        for target in targets:
            old_ver = target.get("version", "v1.0")
            archived_code = f"{target['code']}@{old_ver}"
            suffix_idx = 2
            while conn.execute("SELECT 1 FROM enterprise_norms WHERE code = ?", (archived_code,)).fetchone():
                archived_code = f"{target['code']}@{old_ver}-{suffix_idx}"
                suffix_idx += 1
            conn.execute(
                "UPDATE enterprise_norms SET code = ?, status = 'superseded' WHERE id = ?",
                (archived_code, target["id"]),
            )
            archived_refs.append(archived_code)
        superseded_ref = ", ".join(archived_refs)

        norm_id = new_id("norm")
        now = utc_now_iso()
        conn.execute(
            """
            INSERT INTO enterprise_norms
            (id, title, category, code, severity, content, is_redline, is_custom,
             version, status, effective_date, supersedes_code, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, 'active', ?, ?, ?, ?)
            """,
            (
                norm_id,
                title.strip(),
                category.strip() or "企业自定义规范",
                clean_code,
                "redline" if is_redline else severity,
                sanitized["sanitized_text"],
                1 if is_redline else 0,
                conflict["next_version"],
                eff_date,
                superseded_ref,
                role,
                now,
            ),
        )
        # Explicit replacement updates current graph links while retaining the historical edges.
        for target in targets:
            old_ref = f"{target['code']}@{target.get('version', 'v1.0')}"
            # Knowledge validated against a retired rule requires another review, not silent reuse.
            from app.engine.memory_learning import invalidate_case_knowledge
            for case in conn.execute("SELECT id,session_id,norm_refs_json FROM memory_case_studies WHERE status='published'").fetchall():
                if old_ref in json.loads(case['norm_refs_json']):
                    invalidate_case_knowledge(conn,case['id'],'needs_review')
                    conn.execute("UPDATE sessions SET supervisor_decision='pending', supervisor_submission_id='' WHERE id IN "
                                 "(SELECT session_id FROM memory_case_evidence WHERE case_id=?)",(case['id'],))
            edges = conn.execute("SELECT * FROM memory_relations WHERE target_type='norm' AND status='active' AND target_entity IN (?, ?)",
                                 (target['code'], old_ref)).fetchall()
            for edge in edges:
                conn.execute("UPDATE memory_relations SET status='superseded' WHERE id=?", (edge['id'],))
                conn.execute("INSERT INTO memory_relations (id,source_entity,source_type,relation,target_entity,target_type,source_ref,access_role,created_at) VALUES (?,?,?,?,?,'norm',?,?,?)",
                             (new_id('rel'), edge['source_entity'], edge['source_type'], '更新后参考规范',
                              f"{clean_code}@{conflict['next_version']}", f"{clean_code}@{conflict['next_version']}", role, now))
        conn.execute("INSERT INTO memory_relations (id,source_entity,source_type,relation,target_entity,target_type,source_ref,access_role,created_at) VALUES (?,?, 'category','包含规范',?,'norm',?,?,?)",
                     (new_id('rel'), category.strip() or '企业自定义规范', f"{clean_code}@{conflict['next_version']}",
                      f"{clean_code}@{conflict['next_version']}", role, now))
        matched_topics = list(_detect_topics(f"{clean_code} {title} {sanitized['sanitized_text']}"))
        ep_topic = matched_topics[0] if matched_topics else "custom_norm"
        conn.execute(
            """
            INSERT INTO memory_episodes
            (id, event_type, topic, actor, session_id, lab_id, rule_code, incident_ref,
             why_abandoned, bad_code_snippet, good_code_snippet, consolidated_to, access_role, created_at)
            VALUES (?, 'norm_evolution', ?, '企业研发主管', '', '', ?, ?, ?, '', ?, ?, ?, ?)
            """,
            (
                new_id("ep"),
                ep_topic,
                f"{clean_code}@{conflict['next_version']}",
                superseded_ref or clean_code,
                conflict["reason"],
                sanitized["sanitized_text"][:240],
                superseded_ref or f"{clean_code}@{conflict['next_version']}",
                role,
                now,
            ),
        )

    return {
        "id": norm_id,
        "code": clean_code,
        "version": conflict["next_version"],
        "status": "active",
        "effective_date": eff_date,
        "supersedes_code": superseded_ref,
        "access_role": role,
        "consolidation_action": conflict["action"],
        "consolidation_reason": conflict["reason"],
        "related_norms": conflict["related_norms"],
        "sanitized_content": sanitized["sanitized_text"],
        "replacements_count": sanitized["replacements_count"],
        "detections": sanitized["detections"],
    }


def _route_query(query: str, requested_type: str) -> str:
    if requested_type in (
        "episodic_history",
        "semantic_graph",
        "procedural_sop",
        "active_norms",
        "decision_evolution",
    ):
        return requested_type
    low = (query or "").lower()
    if any(k in low for k in ("舍弃", "弃用", "换成了什么", "改用了什么", "改用什么", "新代码", "新写法")):
        return "decision_evolution"
    if any(k in low for k in (".py", "::", "影响", "关联", "依赖", "属于什么域", "claim_coupon", "query_user_orders", "refundpolicy", "强制执行")):
        return "semantic_graph"
    if any(k in low for k in ("怎么做", "步骤", "sop", "流程", "排查流程", "加固步骤", "如何排查")):
        return "procedural_sop"
    if any(k in low for k in ("去年", "2024", "2025", "之前", "曾经", "废止", "历史", "为什么", "旧版", "演进", "取代", "为何被")):
        return "episodic_history"
    return "active_norms"


def query_layered_memory(
    query: str,
    role: str = "intern",
    query_type: str = "auto",
) -> Dict[str, Any]:
    """Routed three-layer memory query with RBAC role filtering & mandatory [CODE@version] citations."""
    t0 = time.perf_counter()
    original_query = query
    query = expand_query(query)
    inferred = infer_intent(original_query, query)
    route = (inferred or _route_query(original_query, query_type)) if query_type == 'auto' else _route_query(original_query, query_type)
    terms = _extract_terms(query)
    is_enterprise = role == "enterprise"

    with db_session() as conn:
        all_norms = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms").fetchall()]
        all_relations = [dict(r) for r in conn.execute("SELECT * FROM memory_relations WHERE status = 'active'").fetchall()]
        all_sops = [dict(r) for r in conn.execute("SELECT * FROM procedural_sops WHERE status = 'active'").fetchall()]
        all_decisions = [dict(r) for r in conn.execute("SELECT * FROM decision_evolutions").fetchall()]
        cases = [dict(r) for r in conn.execute("SELECT * FROM memory_case_studies WHERE status='published' AND (?='enterprise' OR access_role='all')", (role,))]
        episodes = [dict(r) for r in conn.execute("SELECT * FROM memory_episodes WHERE (?='enterprise' OR access_role='all')", (role,))]


    # RBAC filter: strictly exclude enterprise_only entries when caller is intern
    blocked_restricted_count = 0
    if not is_enterprise:
        for n in all_norms:
            if n.get("access_role") == "enterprise_only":
                blob = f"{n['code']} {n['title']} {n['content']}".lower()
                if any(t in blob for t in terms) or any(k in query.lower() for k in ("主库", "双活", "高密", "生产库", "阈值", "internal")):
                    blocked_restricted_count += 1
        visible_norms = [n for n in all_norms if n.get("access_role", "all") == "all"]
        visible_relations = [r for r in all_relations if r.get("access_role", "all") == "all"]
        visible_sops = [s for s in all_sops if s.get("access_role", "all") == "all"]
        visible_decisions = [d for d in all_decisions if d.get("access_role", "all") == "all"]
    else:
        visible_norms = all_norms
        visible_relations = all_relations
        visible_sops = all_sops
        visible_decisions = all_decisions

    matched_items: List[Dict[str, Any]] = []
    citations: List[str] = []
    graph_paths: List[str] = []
    graph_ids: List[str] = []

    if route in ("decision_evolution", "episodic_history"):
        scored_dec: List[Tuple[int, Dict[str, Any]]] = []
        q_topics = _detect_topics(query)
        for d in visible_decisions:
            teaching = CASE_BY_ID.get(d["id"])
            if teaching and not _matches_teaching(teaching, query):
                continue
            blob = (
                f"{d['topic']} {d['title']} {d['code_symbol']} {d['deprecated_pattern_desc']} "
                f"{d['why_abandoned']} {d['incident_ref']} {d['norm_citation']} {d['deprecated_code']} {d['replacement_code']}"
            ).lower()
            sc = sum(2 if t in d["code_symbol"].lower() or t in d["title"].lower() else 1 for t in terms if t in blob)
            if d["topic"] in q_topics:
                sc += 3
            if sc > 0:
                scored_dec.append((sc, d))
        scored_dec.sort(key=lambda x: x[0], reverse=True)
        dec_limit = 2 if any(k in query for k in ("比较", "分别", "对比")) else 1
        if route == "decision_evolution":
            for _sc, d in scored_dec[:dec_limit]:
                cite = f"[{d['norm_citation']} · 依据 {d['incident_ref']}]"
                citations.append(cite)
                matched_items.append(
                    {
                        "source_id": f"decision:{d['id']}",
                        "layer": "决策演进 (Decision Evolution)",
                        "topic": d["topic"],
                        "code": d["norm_citation"],
                        "version": d["norm_citation"].split("@")[-1] if "@" in d["norm_citation"] else "v1.0",
                        "status": "active",
                        "effective_date": d["updated_at"][:10],
                        "supersedes_code": d.get("superseded_norm", ""),
                        "incident_ref": d["incident_ref"],
                        "why_abandoned": d["why_abandoned"],
                        "deprecated_code": d["deprecated_code"],
                        "replacement_code": d["replacement_code"],
                        "title": d["title"],
                        "content": decision_content(d),
                        "citation": cite,
                    }
                )

    if route in ("episodic_history", "active_norms"):
        pool = visible_norms if route == "episodic_history" else [n for n in visible_norms if n.get("status", "active") == "active"]
        scored: List[Tuple[int, Dict[str, Any]]] = []
        for n in pool:
            blob = f"{n['code']} {n['title']} {n['category']} {n['content']} {n.get('supersedes_code', '')}".lower()
            score = sum(2 if t in n["code"].lower() or t in n["title"].lower() else 1 for t in terms if t in blob)
            if score > 0 and route == "episodic_history" and n.get("status") == "superseded":
                score += 1
            if score > 0 and route == "active_norms" and n.get("status") == "active":
                score += 1
            if score > 0:
                scored.append((score, n))
        scored.sort(key=lambda x: (x[0], 1 if x[1].get("status") == "active" else 0, x[1].get("effective_date", "")), reverse=True)
        if scored:
            scored = [pair for pair in scored if pair[0] >= scored[0][0] * 0.7]
        for _sc, n in scored[:3]:
            base_code = n["code"].split("@")[0]
            cite = f"[{base_code}@{n.get('version', 'v1.0')} · {n.get('status', 'active')} · {n.get('effective_date', '')}]"
            citations.append(cite)
            matched_items.append(
                {
                    "source_id": f"norm:{n['id']}",
                    "layer": "情景记忆 (Episodic)" if n.get("status") == "superseded" or n.get("supersedes_code") else "现行生效规范",
                    "code": n["code"],
                    "version": n.get("version", "v1.0"),
                    "status": n.get("status", "active"),
                    "effective_date": n.get("effective_date", ""),
                    "supersedes_code": n.get("supersedes_code", ""),
                    "title": n["title"],
                    "content": n["content"],
                    "citation": cite,
                }
            )

    if route == "semantic_graph" or (route in ("active_norms", "decision_evolution") and not matched_items and visible_relations):
        # Multi-hop BFS up to 3 hops across cross-modal edges
        adj: Dict[str, List[Dict[str, Any]]] = {}
        for r in visible_relations:
            adj.setdefault(r["source_entity"], []).append(r)

        seeds: List[str] = []
        # An explicit entity (file/function/incident) is stronger than incidental
        # words such as 'order', 'rule' or 'restore'. Traverse outward from it.
        exact_entities = {r['source_entity'] for r in visible_relations
                          if len(r['source_entity']) >= 4 and r['source_entity'].lower() in original_query.lower()}
        for r in visible_relations:
            ent = r["source_entity"]
            if ent in exact_entities or (not exact_entities and any(t in ent.lower() or t in r["target_entity"].lower() or t in r["source_ref"].lower() for t in terms)):
                if ent not in seeds:
                    seeds.append(ent)

        visited_edges: Set[str] = set()
        queue = deque([(s, 0) for s in seeds])
        linked_norm_codes: Set[str] = set()
        while queue:
            cur_ent, depth = queue.popleft()
            if depth >= 3:
                continue
            for edge in adj.get(cur_ent, []):
                if edge["id"] in visited_edges:
                    continue
                visited_edges.add(edge["id"])
                path_str = f"{edge['source_entity']} --[{edge['relation']}]--> {edge['target_entity']} (依据 {edge['source_ref']})"
                graph_paths.append(path_str)
                graph_ids.append(f"relation:{edge['id']}")
                citations.append(f"[{edge['source_ref']}]")
                if edge["target_type"] == "norm":
                    linked_norm_codes.add(edge["target_entity"].split("@")[0].upper())
                queue.append((edge["target_entity"], depth + 1))

        # Attach linked visible norms
        for n in visible_norms:
            if n.get("status") == "active" and n["code"].upper() in linked_norm_codes:
                cite = f"[{n['code']}@{n.get('version', 'v1.0')} · {n.get('status')} · {n.get('effective_date', '')}]"
                if cite not in citations:
                    citations.append(cite)
                matched_items.append(
                    {
                        "source_id": f"norm:{n['id']}",
                        "layer": "语义记忆图谱 (Semantic)",
                        "code": n["code"],
                        "version": n.get("version", "v1.0"),
                        "status": n.get("status", "active"),
                        "effective_date": n.get("effective_date", ""),
                        "supersedes_code": n.get("supersedes_code", ""),
                        "title": n["title"],
                        "content": n["content"],
                        "citation": cite,
                    }
                )

    if route == "procedural_sop" or (not matched_items and not graph_paths and visible_sops):
        scored_sops: List[Tuple[int, Dict[str, Any]]] = []
        for s in visible_sops:
            teaching = CASE_BY_ID.get(s["id"].replace("sop_", "dec_", 1))
            if teaching and not _matches_teaching(teaching, query):
                continue
            steps = json.loads(s["steps_json"] or "[]")
            blob = f"{s['title']} {s['domain']} {' '.join(steps)}".lower()
            sc = sum(1 for t in terms if t in blob)
            if sc > 0:
                scored_sops.append((sc, s))
        scored_sops.sort(key=lambda x: x[0], reverse=True)
        sop_limit = 2 if any(k in query for k in ("比较", "分别", "对比")) else 1
        for _sc, s in scored_sops[:sop_limit]:
            steps = json.loads(s["steps_json"] or "[]")
            refs = json.loads(s["source_refs_json"] or "[]")
            cite = f"[SOP:{s['id']} · 依据 {', '.join(refs)}]"
            citations.append(cite)
            matched_items.append(
                {
                    "source_id": f"sop:{s['id']}",
                    "layer": "程序记忆 SOP (Procedural)",
                    "code": s["id"],
                    "version": "SOP",
                    "status": "active",
                    "effective_date": s["created_at"][:10],
                    "supersedes_code": "",
                    "title": s["title"],
                    "content": "\n".join(steps),
                    "steps": steps,
                    "citation": cite,
                }
            )

    # Newly approved cases participate immediately, including custom projects outside preset topics.
    ranked_cases = []
    for c in cases:
        blob = f"{c['title']} {c['code_symbol']} {c['why_abandoned']} {c['replacement_code']}".lower()
        score = sum(3 if t in c['code_symbol'].lower() or t in c['title'].lower() else 1 for t in terms if t in blob)
        linked = any(c['id'] in path for path in graph_paths)
        if score > 0 or linked:
            ranked_cases.append((score + 10 * linked, c))
    ranked_cases.sort(key=lambda pair: (pair[0], pair[1]['updated_at']), reverse=True)
    if route != "procedural_sop":
        for _score, c in ranked_cases[:2]:
            cite = f"[CASE:{c['id']}@v{c['version']}]"
            citations.append(cite)
            matched_items.insert(0, {
                "source_id": f"case:{c['id']}", "layer": "已审核工程经验", "code": c['id'],
                "version": f"v{c['version']}", "status": c['status'], "title": c['title'],
                "code_symbol": c['code_symbol'], "why_abandoned": c['why_abandoned'],
                "deprecated_code": c['deprecated_code'], "replacement_code": c['replacement_code'],
                "preconditions": json.loads(c['preconditions_json']),
                "validation": json.loads(c['validation_json']), "exceptions": json.loads(c['exceptions_json']),
                "content": f"修复依据：{c['why_abandoned']}\n已验证实现：\n{c['replacement_code']}", "citation": cite,
            })
    if route == "episodic_history":
        relevant_eps = []
        episode_topics = _detect_topics(query)
        for ep in episodes:
            teaching = CASE_BY_ID.get("dec_" + ep["topic"])
            if teaching and not _matches_teaching(teaching, query):
                continue
            if episode_topics and ep['topic'] not in episode_topics:
                continue
            blob = f"{ep['why_abandoned']} {ep['rule_code']} {ep['session_id']} {ep['actor']}".lower()
            score = sum(1 for t in terms if t in blob)
            if score:
                relevant_eps.append((score, ep))
        relevant_eps.sort(key=lambda pair: (pair[0], pair[1]['created_at']), reverse=True)
        for _score, ep in relevant_eps[:1]:
            cite = f"[EVENT:{ep['id']} · {ep['created_at']}]"
            citations.append(cite)
            matched_items.append({"source_id": f"episode:{ep['id']}", "layer": "情景事件",
                                  "code": ep['id'], "title": ep['event_type'], "content": ep['why_abandoned'], "citation": cite})

    # Answer the requested source type first. A current company norm or an
    # incident chain must not be prefixed with optional generic teaching cases.
    # Directly named teaching functions remain available, as do teaching-only
    # questions when no authoritative result was found.
    if route not in ('decision_evolution', 'procedural_sop'):
        teaching_hits = []
        for d in visible_decisions:
            case = CASE_BY_ID.get(d['id'])
            if not case:
                continue
            symbol = case['code_symbol'].split('::')[-1].lower()
            explicit = case['code_symbol'].lower() in original_query.lower() or bool(
                re.search(r'(?<![a-z0-9_])' + re.escape(symbol) + r'(?![a-z0-9_])', original_query.lower()))
            # Broad words shared with company policies are not evidence that a
            # different teaching scenario answers this question.
            generic = {'订单', '优惠', 'SQL', 'sql', '日志', '手机号', '脱敏', '变更', '更新', '版本', '规范', '规则'}
            distinctive = any(keyword not in generic and keyword.lower() in original_query.lower()
                              for keyword in case['keywords'])
            if (matched_items or graph_paths) and not (explicit or distinctive):
                continue
            score = sum(3 for keyword in case['keywords'] + [symbol] if keyword.lower() in query.lower())
            if score:
                teaching_hits.append((score, d, case))
        teaching_hits.sort(key=lambda item: item[0], reverse=True)
        for _, d, case in reversed(teaching_hits[:2]):
            cite = f"[{d['norm_citation']} · 依据 {d['incident_ref']}]"
            citations.append(cite)
            matched_items.insert(0, {
                'source_id': f"decision:{d['id']}", 'layer': 'V1原始需求基线（非V2考核规范）' if case['origin']=='scenario_baseline' else '公开资料教学案例（非考核规范）',
                'code': d['norm_citation'], 'version': 'v1.0', 'status': 'teaching',
                'title': d['title'], 'content': decision_content(d),
                'citation': cite, **teaching_metadata(case),
            })

    # Deduplicate citations
    from app.engine.hybrid_retrieval import search as hybrid_search, render_item
    hybrid = hybrid_search(original_query, role, route, lexical_query=query)
    candidates = hybrid['results']
    candidate_order = {c['doc']['source_id']: index for index, c in enumerate(candidates)}
    # The established route remains the precision anchor. Hybrid ranking changes
    # ordering inside its selected evidence set; it never floods a good answer
    # with every semantic neighbour.
    matched_items.sort(key=lambda item: candidate_order.get(item['source_id'], len(candidates)))
    if not matched_items and not graph_paths and hybrid['vector_status'] == 'ready' and candidates:
        best = candidates[0]
        runner_up = max((c['cosine'] for c in candidates[1:]), default=0.)
        if best['cosine'] >= .65 and best['cosine']-runner_up >= .05:
            item = render_item(best['doc'])
            matched_items = [item]
            citations.append(item['citation'])
    # Open-ended questions without a recognized topic/source need semantic
    # support; do not substitute a generic 'interface'/'database' policy.
    generic_terms = {'订单','优惠','SQL','sql','日志','手机号','脱敏','变更','更新','版本','规范','规则'}
    specific = bool(_detect_topics(query)) or any(
        keyword not in generic_terms and keyword.lower() in original_query.lower()
        for case in CASE_BY_ID.values() for keyword in case['keywords'])
    named_source = any(len(str(item.get('code','')))>3 and str(item['code']).lower() in original_query.lower()
                       for item in matched_items)
    named_source = named_source or any(len(r['source_entity'])>=4 and r['source_entity'].lower() in original_query.lower()
                                       for r in visible_relations)
    low_confidence = hybrid['vector_status']=='ready' and not (specific or named_source) and (
        not candidates or max(c['cosine'] for c in candidates)<.58)
    if low_confidence:
        matched_items, graph_paths, graph_ids, citations = [], [], [], []
    if unsupported_subject(original_query, matched_items, graph_paths):
        matched_items, graph_paths, graph_ids, citations = [], [], [], []
    unique_citations = list(dict.fromkeys(citations))
    if blocked_restricted_count > 0 and not matched_items:
        answer_summary = (
            f"权限拦截：当前身份（{role}）无权检索命中 {blocked_restricted_count} 条企业高密记忆（`enterprise_only`），"
            "请向授权企业研发主管核实权限或仅参考脱敏规范。"
        )
    elif matched_items or graph_paths:
        parts = []
        if graph_paths:
            parts.append("多跳影响链路：" + "；".join(graph_paths[:3]))
        for it in matched_items[:3]:
            parts.append(f"{it['citation']} 《{it['title']}》：{it['content']}")
        answer_summary = "\n".join(parts)
    else:
        answer_summary = "未在当前权限可见记忆库中匹配到相关条目。"

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    result = {
        "query": original_query,
        "expanded_query": query,
        "role": role,
        "route": route,
        "blocked_restricted_count": blocked_restricted_count,
        "matched_items": matched_items,
        "graph_paths": graph_paths,
        "citations": unique_citations,
        "answer_summary": answer_summary,
        "retrieval": {key: hybrid[key] for key in ('method','vector_status','corpus_size','model')},
        "latency_ms": latency_ms,
    }
    result = attach_source_evidence(result, role, graph_ids)
    verified_relations = {e['source_id'] for e in result['evidence'] if e['kind']=='relation' and e['verbatim_support']}
    invalid_graph = any(source_id not in verified_relations for source_id in graph_ids)
    if invalid_graph:
        graph_paths = [path for path, source_id in zip(graph_paths, graph_ids) if source_id in verified_relations]
        result['graph_paths'] = graph_paths
    if invalid_graph or any(not item.get('evidence_verified') for item in result['matched_items']):
        # A source ID alone is insufficient: do not render failed citations.
        result['matched_items'] = [item for item in result['matched_items'] if item.get('evidence_verified')]
        result['evidence'] = [e for e in result['evidence'] if e['verbatim_support']]
        result['citations'] = list(dict.fromkeys(e['citation'] for e in result['evidence']))
        parts = ['多跳影响链路：'+'；'.join(graph_paths[:3])] if graph_paths else []
        parts.extend(f"{item['citation']} 《{item['title']}》：{item['content']}" for item in result['matched_items'][:3])
        result['answer_summary'] = '\n'.join(parts) or '未找到通过引用校验的可见证据，请补充问题或资料。'
        result['citation_integrity'] = bool(result['evidence'])
    for item in result["matched_items"]:
        source_id = item.get("source_id", "").split(":", 1)[-1]
        if source_id in CASE_BY_ID:
            item.update(teaching_metadata(CASE_BY_ID[source_id]))
    result["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return result


def _matches_teaching(case, query):
    # Avoid matching unrelated questions through generic bigrams in long SOPs,
    # e.g. 光合作用 versus 有副作用的写操作.
    terms = case["keywords"] + [case["code_symbol"].split("::")[-1]]
    return any(term.lower() in query.lower() for term in terms)


def _check_ast_sql_injection(code: str) -> bool:
    """Detect dynamic SQL string formatting passed into execute() or assigned to SQL variables via Python AST."""
    has_dynamic_sql_expr = False
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return bool(re.search(r"execute\(\s*f[\"']|\bSELECT\b[^\n]*\{[A-Za-z_]", code, re.IGNORECASE))

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            joined_txt = "".join(
                v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
            ).upper()
            if any(kw in joined_txt for kw in ("SELECT ", "UPDATE ", "DELETE ", "WHERE ")):
                has_dynamic_sql_expr = True
                break
        if isinstance(node, ast.Call):
            func = node.func
            func_name = func.attr if isinstance(func, ast.Attribute) else (func.id if isinstance(func, ast.Name) else "")
            if func_name == "execute" and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, (ast.JoinedStr, ast.BinOp)):
                    has_dynamic_sql_expr = True
                    break
                if isinstance(arg0, ast.Call) and isinstance(arg0.func, ast.Attribute) and arg0.func.attr == "format":
                    has_dynamic_sql_expr = True
                    break
    return has_dynamic_sql_expr


def detect_deprecated_code_patterns(
    code: str,
    lab_id: str = "",
    record_hit: bool = False,
) -> List[Dict[str, Any]]:
    """Zero-API local AST + structural detector matching submitted code against abandoned patterns."""
    if not code or not code.strip():
        return []

    upper = code.upper()
    low = code.lower()
    matched_topics: List[str] = []

    # 1. Concurrency: check-then-act (SELECT coupons + UPDATE coupons without BEGIN IMMEDIATE or atomic stock > 0)
    if (
        "SELECT" in upper
        and "COUPONS" in upper
        and "UPDATE COUPONS" in upper
        and ("BEGIN IMMEDIATE" not in upper or "STOCK > 0" not in upper)
    ):
        matched_topics.append("concurrency_stock")

    # 2. SQL Injection via AST / f-string / formatting
    if _check_ast_sql_injection(code):
        matched_topics.append("sql_injection")

    # 3. Unmasked phone logging
    if ("logger_fn" in low or "logger." in low) and "phone" in low:
        if "****" not in code and "[:3]" not in code:
            matched_topics.append("phone_logging")

    # 4. Fixed-window / missing validation in rate-limit & refund policy
    if lab_id == "lab_ratelimit_api" or "check_rate_limit" in low or "handle_refund_query" in low:
        has_sliding = "popleft" in low and "window_sec" in low
        has_neg_guard = ("< 0" in code or "<= 0" in code or "order_days < 0" in low) and "not is_opened" in low
        if not has_sliding or not has_neg_guard:
            matched_topics.append("rate_limit_refund")

    learned_hits = []
    with db_session() as conn:
        for row in conn.execute("SELECT * FROM memory_case_studies WHERE status='published' AND access_role='all'"):
            c = dict(row)
            from app.engine.memory_learning import support_summary
            if not support_summary(conn,c['id'])['old_failure_source_count']:
                continue  # No observed old failure: do not call it a deprecated defect.
            new_lines = {line.strip() for line in c['replacement_code'].splitlines()}
            old_lines = [line.strip() for line in c['deprecated_code'].splitlines()
                         if line.strip() not in new_lines and len(line.strip()) >= 8
                         and not line.strip().startswith(('def ', 'class ', 'import ', 'from ', '#'))]
            if any(line in code for line in old_lines):
                sop = conn.execute("SELECT steps_json FROM procedural_sops WHERE id=? AND status='active'", (c['sop_id'],)).fetchone()
                learned_hits.append({**c, "norm_citation": f"CASE:{c['id']}@v{c['version']}",
                                     "incident_ref": c['id'], "linked_sop_id": c['sop_id'],
                                     "sop_steps": json.loads(sop['steps_json']) if sop else []})
    if not matched_topics:
        return learned_hits

    placeholders = ",".join("?" for _ in matched_topics)
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM decision_evolutions WHERE access_role = 'all' AND topic IN ({placeholders})",
            tuple(matched_topics),
        ).fetchall()
        sops_map = {
            r["id"]: json.loads(r["steps_json"] or "[]")
            for r in conn.execute("SELECT id, steps_json FROM procedural_sops").fetchall()
        }
        out: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            if record_hit:
                conn.execute(
                    "UPDATE decision_evolutions SET helped_intern_count = helped_intern_count + 1 WHERE id = ?",
                    (item["id"],),
                )
                item["helped_intern_count"] = int(item.get("helped_intern_count", 0)) + 1
            item["sop_steps"] = sops_map.get(item.get("linked_sop_id", ""), [])
            out.append(item)

    order_map = {t: i for i, t in enumerate(matched_topics)}
    out.sort(key=lambda d: order_map.get(d["topic"], 99))
    return learned_hits + out


def get_intern_memory_state(user_id: str) -> List[Dict[str, Any]]:
    """Return personal growth & mastery decay state (scoped purely to teaching feedback)."""
    if not user_id:
        return []
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM intern_memory_states WHERE user_id = ? ORDER BY weakness_weight DESC, updated_at DESC",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def build_dynamic_working_memory_slot(
    user_id: str,
    code: str,
    lab_id: str,
    include_replacement_code: bool = False,
    record_hit: bool = True,
) -> Dict[str, Any]:
    """Dual-zone working memory paging: never mutates static Prefix Cache; appends compact tail recall."""
    t0 = time.perf_counter()
    recalled = detect_deprecated_code_patterns(code, lab_id=lab_id, record_hit=record_hit)
    intern_mem = get_intern_memory_state(user_id)

    slot_lines: List[str] = []
    if recalled:
        slot_lines.append("<working_memory_recall>")
        for d in recalled[:2]:
            slot_lines.append(
                f"- [团队演进记忆 · {d['norm_citation']} · 关联 {d['incident_ref']}] {d['title']} | 舍弃原因：{d['why_abandoned']}"
            )
            if include_replacement_code:
                slot_lines.append(f"  现行标准替代片段：\n{d['replacement_code']}")
            else:
                slot_lines.append("  教学约束：先结合上述事故背景引导实习生自行推导，不要直接给出完整答案代码。")
        for m in intern_mem:
            if float(m.get("weakness_weight", 0.0)) >= 0.25:
                slot_lines.append(
                    f"- [个人成长档案 · {m['topic_label']}] 连续踩坑 {m['error_streak']} 次（权重 {m['weakness_weight']}），请重点拆解边界原理。"
                )
        slot_lines.append("</working_memory_recall>")

    prompt_slot = "\n".join(slot_lines)
    paged_tokens = max(0, len(prompt_slot) // 2)
    return {
        "prompt_slot": prompt_slot,
        "recalled_decisions": recalled,
        "intern_memory": intern_mem,
        "paged_tokens": paged_tokens,
        "local_latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _extract_diff_snippets(prev_code: str, new_code: str) -> Tuple[str, str]:
    """Extract concise removed/added code blocks locally using difflib (0 API calls)."""
    removed: List[str] = []
    added: List[str] = []
    for line in difflib.ndiff((prev_code or "").splitlines(), (new_code or "").splitlines()):
        if line.startswith("- ") and len(removed) < 8:
            removed.append(line[2:])
        elif line.startswith("+ ") and len(added) < 8:
            added.append(line[2:])
    bad = "\n".join(removed) if removed else "\n".join((prev_code or "").splitlines()[:6])
    good = "\n".join(added) if added else "\n".join((new_code or "").splitlines()[:6])
    return bad, good


def record_submission_memory_lifecycle(
    user_id: str,
    intern_name: str,
    session_id: str,
    lab_id: str,
    prev_code: str,
    new_code: str,
    sandbox_passed: bool,
    detected_rules: List[str],
) -> Dict[str, Any]:
    """Write episode + update intern mastery decay (0.35x on independent pass) locally with 0 API calls."""
    hit_topics: List[str] = []
    for rc in detected_rules or []:
        t = RULE_TO_TOPIC.get(str(rc).upper())
        if t and t not in hit_topics:
            hit_topics.append(t)
    default_topics = LAB_DEFAULT_TOPICS.get(lab_id, [f"custom:{lab_id}"])
    if not hit_topics:
        hit_topics = list(default_topics)

    now = utc_now_iso()
    ep_ids: List[str] = []
    bad_snip, good_snip = _extract_diff_snippets(prev_code, new_code)

    with db_session() as conn:
        if not sandbox_passed:
            for t in hit_topics[:2]:
                eid = new_id("ep")
                ep_ids.append(eid)
                conn.execute(
                    """
                    INSERT INTO memory_episodes
                    (id, event_type, topic, actor, session_id, lab_id, rule_code, incident_ref,
                     why_abandoned, bad_code_snippet, good_code_snippet, consolidated_to, access_role, created_at)
                    VALUES (?, 'submission_defect', ?, ?, ?, ?, ?, ?, ?, ?, '', ?, 'enterprise_only', ?)
                    """,
                    (
                        eid,
                        t,
                        intern_name,
                        session_id,
                        lab_id,
                        ",".join(detected_rules or [t]),
                        session_id,
                        f"实战提交触发 {', '.join(detected_rules) if detected_rules else TOPIC_LABELS.get(t, t)}，未通过隔离压测校验。",
                        bad_snip or new_code[:240],
                        f"dec_{t}",
                        now,
                    ),
                )
                if user_id:
                    cur = conn.execute(
                        "SELECT * FROM intern_memory_states WHERE user_id = ? AND topic = ?",
                        (user_id, t),
                    ).fetchone()
                    old_streak = int(cur["error_streak"]) if cur else 0
                    old_pass = int(cur["pass_count"]) if cur else 0
                    old_w = float(cur["weakness_weight"]) if cur else 0.0
                    new_w = min(1.0, round(old_w + 0.45, 3))
                    reason = (
                        f"会话 {session_id[-4:]} 压测暴露问题（{', '.join(detected_rules) or TOPIC_LABELS.get(t, t)}），"
                        "导师已自动增强相关原理提示力度"
                    )
                    conn.execute(
                        """
                        INSERT INTO intern_memory_states
                        (user_id, topic, topic_label, error_streak, pass_count, weakness_weight, status, last_reason, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, 'reinforcing', ?, ?)
                        ON CONFLICT(user_id, topic) DO UPDATE SET
                            error_streak = excluded.error_streak,
                            weakness_weight = excluded.weakness_weight,
                            status = excluded.status,
                            last_reason = excluded.last_reason,
                            updated_at = excluded.updated_at
                        """,
                        (user_id, t, TOPIC_LABELS.get(t, t), old_streak + 1, old_pass, new_w, reason, now),
                    )
        else:
            primary_topic = default_topics[0]
            eid = new_id("ep")
            ep_ids.append(eid)
            conn.execute(
                """
                INSERT INTO memory_episodes
                (id, event_type, topic, actor, session_id, lab_id, rule_code, incident_ref,
                 why_abandoned, bad_code_snippet, good_code_snippet, consolidated_to, access_role, created_at)
                VALUES (?, 'verified_fix', ?, ?, ?, ?, 'PASSED', ?, ?, ?, ?, ?, 'enterprise_only', ?)
                """,
                (
                    eid,
                    primary_topic,
                    intern_name,
                    session_id,
                    lab_id,
                    session_id,
                    "通过本地沙箱高并发/安全回归实测，已自动截取改前旧写法与改后有效实现。",
                    bad_snip,
                    good_snip,
                    f"dec_{primary_topic}",
                    now,
                ),
            )
            for t in default_topics:
                if user_id:
                    cur = conn.execute(
                        "SELECT * FROM intern_memory_states WHERE user_id = ? AND topic = ?",
                        (user_id, t),
                    ).fetchone()
                    old_pass = int(cur["pass_count"]) if cur else 0
                    old_w = float(cur["weakness_weight"]) if cur else 0.0
                    # Exponential decay forgetting: old mistakes fade out once mastered independently
                    new_w = round(old_w * 0.35, 3)
                    next_status = "digested" if new_w < 0.25 else "reinforcing"
                    reason = "已独立通过隔离压测，旧错权重按 0.35x 指数衰减淡出（仅作本人教学反馈，不计入考核评分）"
                    conn.execute(
                        """
                        INSERT INTO intern_memory_states
                        (user_id, topic, topic_label, error_streak, pass_count, weakness_weight, status, last_reason, updated_at)
                        VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?)
                        ON CONFLICT(user_id, topic) DO UPDATE SET
                            error_streak = 0,
                            pass_count = excluded.pass_count,
                            weakness_weight = excluded.weakness_weight,
                            status = excluded.status,
                            last_reason = excluded.last_reason,
                            updated_at = excluded.updated_at
                        """,
                        (user_id, t, TOPIC_LABELS.get(t, t), old_pass + 1, new_w, next_status, reason, now),
                    )

    return {"episode_ids": ep_ids, "sandbox_passed": sandbox_passed, "topics": hit_topics}


def record_supervisor_review_episode(
    session_id: str,
    decision: str,
    note: str,
    supervisor_name: str = "王主管",
) -> Dict[str, Any]:
    """Capture supervisor final review verdict & sanitized note directly into the unified Episodic stream."""
    sanitized_note = sanitize_text((note or "").strip() or ("主管验收准予交付" if decision == "approved" else "主管退回补强"))["sanitized_text"]
    now = utc_now_iso()
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT s.id, s.intern_name, s.current_code, t.lab_id
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        if not row:
            return {}
        lab_id = row["lab_id"]
        topics = LAB_DEFAULT_TOPICS.get(lab_id, [f"custom:{lab_id}"])
        primary_topic = topics[0]
        eid = new_id("ep")
        conn.execute(
            """
            INSERT INTO memory_episodes
            (id, event_type, topic, actor, session_id, lab_id, rule_code, incident_ref,
             why_abandoned, bad_code_snippet, good_code_snippet, consolidated_to, access_role, created_at)
            VALUES (?, 'supervisor_review', ?, ?, ?, ?, ?, ?, ?, '', '', ?, 'enterprise_only', ?)
            """,
            (
                eid,
                primary_topic,
                supervisor_name,
                session_id,
                lab_id,
                decision.upper(),
                session_id,
                f"[主管终审:{'通过' if decision == 'approved' else '退回'}] {sanitized_note}",
                f"dec_{primary_topic}",
                now,
            ),
        )
    return {"episode_id": eid, "topic": primary_topic, "decision": decision}


def get_memory_overview(role: str = "enterprise") -> Dict[str, Any]:
    """Return unified multi-layer memory pipeline overview filtered by RBAC role."""
    with db_session() as conn:
        norms = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms ORDER BY status ASC, is_custom DESC, effective_date DESC, code ASC").fetchall()]
        rels = [dict(r) for r in conn.execute("SELECT * FROM memory_relations WHERE status='active' ORDER BY created_at DESC, id ASC").fetchall()]
        sops = [dict(r) for r in conn.execute("SELECT * FROM procedural_sops WHERE status='active' ORDER BY created_at DESC").fetchall()]
        decisions = [dict(r) for r in conn.execute("SELECT * FROM decision_evolutions ORDER BY helped_intern_count DESC, updated_at DESC").fetchall()]
        episodes = [dict(r) for r in conn.execute("SELECT * FROM memory_episodes ORDER BY created_at DESC LIMIT 20").fetchall()]
        total_episodes = conn.execute("SELECT COUNT(*) FROM memory_episodes WHERE (?='enterprise' OR access_role='all')", (role,)).fetchone()[0]
        learned = [dict(r) for r in conn.execute("SELECT * FROM memory_case_studies WHERE status='published' AND (?='enterprise' OR access_role='all') ORDER BY updated_at DESC", (role,))]
        from app.engine.memory_learning import support_summary
        for c in learned:
            c.update(support_summary(conn,c['id']))
            validation=json.loads(c['validation_json'])
            c['baseline_references']=[{'case_id':ref, 'title':CASE_BY_ID[ref]['title'],
                                      'version':CASE_BY_ID[ref]['baseline_version']}
                                     for ref in validation.get('baseline_references',[]) if ref in CASE_BY_ID]
            c['baseline_decision']=validation.get('baseline_decision')
            decision=conn.execute('SELECT decision_json FROM memory_case_comparisons WHERE case_id=?',(c['id'],)).fetchone()
            c['publication_decision']=json.loads(decision[0]) if decision else None
            c['publication_history']=[{'decision':json.loads(r['decision_json']),'created_at':r['created_at']} for r in conn.execute(
                'SELECT decision_json,created_at FROM memory_case_publication_log WHERE case_id=? ORDER BY id DESC LIMIT 8',(c['id'],))]


    if role != "enterprise":
        norms = [n for n in norms if n.get("access_role", "all") == "all"]
        rels = [r for r in rels if r.get("access_role", "all") == "all"]
        sops = [s for s in sops if s.get("access_role", "all") == "all"]
        decisions = [d for d in decisions if d.get("access_role", "all") == "all"]
        episodes = [e for e in episodes if e.get("access_role", "all") == "all"]

    for n in norms:
        n["is_redline"] = bool(n["is_redline"])
        n["is_custom"] = bool(n["is_custom"])
    sops_by_id: Dict[str, Dict[str, Any]] = {}
    for s in sops:
        s["steps"] = json.loads(s.pop("steps_json") or "[]")
        s["source_refs"] = json.loads(s.pop("source_refs_json") or "[]")
        sops_by_id[s["id"]] = s

    for c in learned:
        decisions.insert(0, {**c, "norm_citation": f"CASE:{c['id']}@v{c['version']}",
                             "incident_ref": c['id'], "superseded_norm": "", "linked_sop_id": c['sop_id'],
                             "source_episode_count": c['support_count'], "helped_intern_count": 0, "origin": "approved_session"})
    for d in decisions:
        if d["id"] in CASE_BY_ID:
            d.update(teaching_metadata(CASE_BY_ID[d["id"]]))
        else:
            d.setdefault("origin", "demo_seed")
        sop_obj = sops_by_id.get(d.get("linked_sop_id", ""), {})
        d["sop_title"] = sop_obj.get("title", "")
        d["sop_steps"] = sop_obj.get("steps", [])
        d["relation_chain"] = f"{d['code_symbol']} ↔ {d['incident_ref']} ↔ {d['norm_citation']}"

    pipeline_funnel = {
        "episodes_count": total_episodes,
        "learned_cases_count": len(learned),
        "decisions_count": len(decisions),
        "sops_count": len(sops),
        "helped_interns_total": sum(int(d.get("helped_intern_count", 0)) for d in decisions),
        "external_api_calls": 0,
        "teaching_cases_count": sum(d["origin"] == "public_reference_teaching" for d in decisions),
        "baseline_cases_count": sum(d["origin"] == "scenario_baseline" for d in decisions),
    }

    return {
        "pipeline_funnel": pipeline_funnel,
        "decision_evolutions": decisions,
        "recent_episodes": episodes,
        "episodic_norms": norms,
        "semantic_relations": rels,
        "procedural_sops": sops,
    }


def consolidate_session_to_sop(session_id: str, decision=None) -> Dict[str, Any]:
    """Publish actual validated changes, evidence, graph links and a reproducible SOP."""
    from app.engine.memory_learning import publish_verified_case
    return publish_verified_case(session_id,decision)



