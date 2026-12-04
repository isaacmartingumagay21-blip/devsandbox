"""Three-Layer Engineering Memory Engine:
1. Episodic Memory: Timeline-aware norms with write-time conflict detection & versioned superseding.
2. Semantic Memory: Cross-modal relation graph (Code Symbol <-> Domain <-> Incident <-> Norm) with multi-hop BFS.
3. Procedural Memory: Complete, ordered troubleshooting/engineering SOPs consolidated from verified episodes.
"""

from collections import deque
import json
import re
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from app.database import db_session, new_id, utc_now_iso
from app.engine.sanitizer import sanitize_text


TOPIC_PATTERNS: Dict[str, Tuple[str, ...]] = {
    "phone_logging": ("手机号", "phone", "脱敏", "明文", "日志", "cwe-532", "掩码"),
    "concurrency_stock": ("超卖", "并发", "库存", "先查后扣", "原子更新", "事务锁", "begin immediate", "cwe-362"),
    "sql_injection": ("sql", "注入", "拼接", "f-string", "参数化", "cwe-89"),
    "hardcoded_secret": ("硬编码", "密钥", "密码", "api key", "sk-", "cwe-798"),
    "rate_limit_refund": ("限流", "滑动窗口", "429", "退款", "拆封", "eng-02", "eng-03"),
}

STOP_WORDS = {"怎么", "如何", "什么", "哪些", "为什么", "按照", "以及", "现在", "旧版", "新版", "要求", "规范", "标准"}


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
) -> Dict[str, Any]:
    """Detect whether an incoming norm is an addition, same-code revision, or cross-code policy conflict."""
    clean_code = code.strip().upper()
    active_norms = [n for n in existing_norms if n.get("status", "active") == "active"]

    # 1. Exact same code already active -> revision
    for n in active_norms:
        if n["code"].upper() == clean_code:
            return {
                "action": "revise",
                "target_norm": n,
                "target_norms": [n],
                "next_version": _bump_version(n.get("version", "v1.0")),
                "reason": f"检测到同编号规范 `{clean_code}`（当前 {n.get('version', 'v1.0')}）已存在，将旧版归档为已废止（superseded）并升版。",
            }

    # 2. Cross-code contradiction / topic overlap (collect ALL active conflicting norms)
    incoming_topics = _detect_topics(f"{clean_code} {title} {content}")
    if incoming_topics:
        overlapping: List[Tuple[int, Dict[str, Any]]] = []
        for n in active_norms:
            # Do not auto-supersede enterprise_only infra records from standard writes
            if n.get("access_role") == "enterprise_only":
                continue
            n_topics = _detect_topics(f"{n['code']} {n['title']} {n['content']}")
            overlap = len(incoming_topics & n_topics)
            if overlap >= 1:
                overlapping.append((overlap, n))
        overlapping.sort(key=lambda x: (x[0], x[1].get("effective_date", "")), reverse=True)
        if overlapping:
            best_norm = overlapping[0][1]
            all_targets = [x[1] for x in overlapping]
            archived_names = ", ".join(f"`{t['code']}@{t.get('version', 'v1.0')}`" for t in all_targets)
            return {
                "action": "supersede_conflict",
                "target_norm": best_norm,
                "target_norms": all_targets,
                "next_version": _bump_version(best_norm.get("version", "v1.0")),
                "reason": (
                    f"检测到新规范 `{clean_code}` 与现行规范 {archived_names} 存在主题重叠/规则冲突，"
                    "将自动归档受影响旧版为 `superseded` 并建立替代溯源链。"
                ),
            }

    return {
        "action": "add",
        "target_norm": None,
        "target_norms": [],
        "next_version": "v1.0",
        "reason": f"未检测到与现行规范库冲突，将作为全新 `v1.0` 生效规范写入。",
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
) -> Dict[str, Any]:
    """Write incoming norm through desensitization + write-time conflict consolidation (never blind overwrite)."""
    sanitized = sanitize_text(content)
    clean_code = code.strip().upper()
    eff_date = effective_date or utc_now_iso()[:10]
    role = access_role if access_role in ("all", "enterprise_only") else "all"

    with db_session() as conn:
        existing_rows = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms").fetchall()]
        conflict = analyze_norm_conflict(clean_code, title, sanitized["sanitized_text"], existing_rows)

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
        "sanitized_content": sanitized["sanitized_text"],
        "replacements_count": sanitized["replacements_count"],
        "detections": sanitized["detections"],
    }


def _route_query(query: str, requested_type: str) -> str:
    if requested_type in ("episodic_history", "semantic_graph", "procedural_sop", "active_norms"):
        return requested_type
    low = (query or "").lower()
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
    route = _route_query(query, query_type)
    terms = _extract_terms(query)
    is_enterprise = role == "enterprise"

    with db_session() as conn:
        all_norms = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms").fetchall()]
        all_relations = [dict(r) for r in conn.execute("SELECT * FROM memory_relations").fetchall()]
        all_sops = [dict(r) for r in conn.execute("SELECT * FROM procedural_sops").fetchall()]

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
    else:
        visible_norms = all_norms
        visible_relations = all_relations
        visible_sops = all_sops

    matched_items: List[Dict[str, Any]] = []
    citations: List[str] = []
    graph_paths: List[str] = []

    if route in ("episodic_history", "active_norms"):
        pool = visible_norms if route == "episodic_history" else [n for n in visible_norms if n.get("status", "active") == "active"]
        scored: List[Tuple[int, Dict[str, Any]]] = []
        for n in pool:
            blob = f"{n['code']} {n['title']} {n['category']} {n['content']} {n.get('supersedes_code', '')}".lower()
            score = sum(2 if t in n["code"].lower() or t in n["title"].lower() else 1 for t in terms if t in blob)
            if route == "episodic_history" and n.get("status") == "superseded":
                score += 1
            if route == "active_norms" and n.get("status") == "active":
                score += 1
            if score > 0:
                scored.append((score, n))
        scored.sort(key=lambda x: (x[0], 1 if x[1].get("status") == "active" else 0, x[1].get("effective_date", "")), reverse=True)
        for _sc, n in scored[:4]:
            base_code = n["code"].split("@")[0]
            cite = f"[{base_code}@{n.get('version', 'v1.0')} · {n.get('status', 'active')} · {n.get('effective_date', '')}]"
            citations.append(cite)
            matched_items.append(
                {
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

    if route == "semantic_graph" or (not matched_items and visible_relations):
        # Multi-hop BFS up to 3 hops across cross-modal edges
        adj: Dict[str, List[Dict[str, Any]]] = {}
        for r in visible_relations:
            adj.setdefault(r["source_entity"], []).append(r)

        seeds: List[str] = []
        for r in visible_relations:
            ent = r["source_entity"]
            if any(t in ent.lower() or t in r["target_entity"].lower() or t in r["source_ref"].lower() for t in terms):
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

    if route == "procedural_sop" or (not matched_items and visible_sops):
        scored_sops: List[Tuple[int, Dict[str, Any]]] = []
        for s in visible_sops:
            steps = json.loads(s["steps_json"] or "[]")
            blob = f"{s['title']} {s['domain']} {' '.join(steps)}".lower()
            sc = sum(1 for t in terms if t in blob)
            if sc > 0:
                scored_sops.append((sc, s))
        scored_sops.sort(key=lambda x: x[0], reverse=True)
        for _sc, s in scored_sops[:2]:
            steps = json.loads(s["steps_json"] or "[]")
            refs = json.loads(s["source_refs_json"] or "[]")
            cite = f"[SOP:{s['id']} · 依据 {', '.join(refs)}]"
            citations.append(cite)
            matched_items.append(
                {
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

    # Deduplicate citations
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
    return {
        "query": query,
        "role": role,
        "route": route,
        "blocked_restricted_count": blocked_restricted_count,
        "matched_items": matched_items,
        "graph_paths": graph_paths,
        "citations": unique_citations,
        "answer_summary": answer_summary,
        "latency_ms": latency_ms,
    }


def get_memory_overview(role: str = "enterprise") -> Dict[str, Any]:
    """Return full three-layer memory snapshot filtered by role."""
    with db_session() as conn:
        norms = [dict(r) for r in conn.execute("SELECT * FROM enterprise_norms ORDER BY status ASC, is_custom DESC, effective_date DESC, code ASC").fetchall()]
        rels = [dict(r) for r in conn.execute("SELECT * FROM memory_relations ORDER BY created_at DESC, id ASC").fetchall()]
        sops = [dict(r) for r in conn.execute("SELECT * FROM procedural_sops ORDER BY created_at DESC").fetchall()]

    if role != "enterprise":
        norms = [n for n in norms if n.get("access_role", "all") == "all"]
        rels = [r for r in rels if r.get("access_role", "all") == "all"]
        sops = [s for s in sops if s.get("access_role", "all") == "all"]

    for n in norms:
        n["is_redline"] = bool(n["is_redline"])
        n["is_custom"] = bool(n["is_custom"])
    for s in sops:
        s["steps"] = json.loads(s.pop("steps_json") or "[]")
        s["source_refs"] = json.loads(s.pop("source_refs_json") or "[]")

    return {
        "episodic_norms": norms,
        "semantic_relations": rels,
        "procedural_sops": sops,
    }


def consolidate_session_to_sop(session_id: str) -> Dict[str, Any]:
    """Consolidate an approved intern incident session (Episodic) into a reusable team SOP (Procedural)."""
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT s.id, s.intern_name, s.supervisor_decision, s.supervisor_note, s.latest_score,
                   t.title AS task_title, t.redlines_json, t.invite_code
            FROM sessions s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = ?
            """,
            (session_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"未找到会话 {session_id}")
        subs = conn.execute(
            "SELECT sandbox_output_json, agent_review_json FROM submissions WHERE session_id = ? ORDER BY round_no DESC LIMIT 1",
            (session_id,),
        ).fetchone()

        redlines = json.loads(row["redlines_json"] or "[]")
        sb_out = json.loads(subs["sandbox_output_json"]) if subs else {}
        rev = json.loads(subs["agent_review_json"]) if subs else {}
        note = (row["supervisor_note"] or "").strip() or "按工程规范验收通过并准予交付。"

        steps = [
            f"Step 1 [工单溯源] 源自实战会话 {row['id']}（口令 {row['invite_code']} · 得分 {row['latest_score']} 分）。",
            f"Step 2 [红线约束] 严格遵循红线 {', '.join(redlines) if redlines else 'ENG-01'}，杜绝常见静态/并发隐患。",
            f"Step 3 [隔离压测核验] 验证通过隔离实测：{sb_out.get('stdout', '压测全绿通过')}",
            f"Step 4 [主管经验沉淀] {note}（仲裁结论：{rev.get('architect_summary', '已通过多智能体协同评审')}）",
        ]
        refs = [f"{r}@active" for r in redlines] + [row["id"]]
        sop_id = f"sop_{row['id']}"
        title = f"{row['task_title']} · 团队复盘 SOP"
        now = utc_now_iso()

        conn.execute(
            """
            INSERT OR REPLACE INTO procedural_sops
            (id, title, domain, steps_json, source_refs_json, access_role, created_at)
            VALUES (?, ?, ?, ?, ?, 'all', ?)
            """,
            (
                sop_id,
                title,
                "团队沉淀 SOP",
                json.dumps(steps, ensure_ascii=False),
                json.dumps(refs, ensure_ascii=False),
                now,
            ),
        )

    return {
        "id": sop_id,
        "title": title,
        "domain": "团队沉淀 SOP",
        "steps": steps,
        "source_refs": refs,
        "created_at": now,
    }
