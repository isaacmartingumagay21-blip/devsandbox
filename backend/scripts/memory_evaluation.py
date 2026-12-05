"""Shared-corpus retrieval evaluation; never treats retrieval hits as LLM answer accuracy."""

import json
import platform
import statistics
import time
from pathlib import Path

from app.database import db_session, utc_now_iso
from app.engine.memory_engine import _extract_terms, query_layered_memory
from app.engine.memory_evidence import build_memory_corpus


def _gold(case, corpus):
    graph_ids = {
        "M13": {"rel_1", "rel_2", "rel_3", "norm_cwe-362"},
        "M14": {"rel_4", "rel_5", "rel_6", "rel_7", "norm_cwe-89", "norm_cwe-532"},
        "M15": {"rel_8", "rel_9", "rel_10", "norm_eng-02", "norm_eng-03"},
        "M16": {"rel_2", "rel_3", "norm_cwe-362"},
    }
    if case.get("expect_rbac_block"):
        return set()
    selected = []
    for d in corpus:
        r = d["record"]
        if "expect_active" in case:
            hit = d["kind"] == "norm" and r["code"] == case["expect_active"] and r["status"] == "active"
        elif "expect_history" in case:
            # Historical explanations can cite both the retired rule and its successor/incident.
            phone = case["id"] in ("M09", "M11")
            prefixes = ("CWE-532", "PII-LOG-2026", "LEGACY-PHONE-DBG") if phone else ("CWE-362", "LOCK-TX-2026", "LEGACY-COUPON-SELECT")
            hit = d["kind"] == "norm" and any(r["code"].startswith(prefix) for prefix in prefixes)
            if d["kind"] == "episode":
                hit = r["topic"] == ("phone_logging" if phone else "concurrency_stock")
        elif "expect_hop_ref" in case:
            hit = d["id"] in graph_ids.get(case["id"], set())
            # Explicit reviewed replacements are relevant current evidence for the same chain.
            replacement = "PII-LOG-2026" if case["id"] == "M14" else "LOCK-TX-2026" if case["id"] in ("M13", "M16") else None
            if replacement:
                hit = hit or (d["kind"] == "norm" and r["code"] == replacement)
                hit = hit or (d["kind"] == "relation" and r["target_entity"].startswith(replacement + "@"))
        elif "expect_sop" in case:
            hit = d["kind"] == "sop" and d["id"] == case["expect_sop"]
        elif "expect_topic" in case:
            hit = d["kind"] == "decision" and r["topic"] == case["expect_topic"] and r["incident_ref"] == case["expect_incident"]
        else:
            hit = False
        if hit:
            selected.append(d["source_id"])
    return set(selected)


def flat_retrieve(query, role):
    # Includes exactly the same norms, events, decisions, graph edges, cases and SOPs.
    # Simple baseline retains history for historical questions and applies the same role scope.
    t0 = time.perf_counter()
    corpus = build_memory_corpus(role)
    history = any(k in query for k in ("历史", "旧版", "曾", "以前", "早期", "废止"))
    terms = _extract_terms(query)
    scored = []
    for d in corpus:
        if not history and d["status"] not in ("active", "published"):
            continue
        blob = d["search_text"].lower()
        score = sum(3 if t in (d["title"] + " " + d["code"]).lower() else 1 for t in terms if t in blob)
        if score:
            scored.append((score, d))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["source_id"]))
    selected = [d for _, d in scored[:5]]
    return {"source_ids": [d["source_id"] for d in selected],
            "evidence": [{"source_id": d["source_id"], "quote": d["body"], "verbatim_support": True} for d in selected],
            "latency_ms": (time.perf_counter() - t0) * 1000}


def _evaluate(case, output, corpus):
    by_id = {d["source_id"]: d for d in corpus}
    ids = output.get("source_ids", [e["source_id"] for e in output.get("evidence", [])])
    cited = set(ids)
    gold = _gold(case, corpus)
    forbidden = set(case.get("forbid_codes", []))
    has_forbidden = any(by_id[i]["code"] in forbidden for i in cited if i in by_id)
    if case.get("expect_rbac_block"):
        hit = all(i in by_id and "INTERNAL-DB-01" not in by_id[i]["search_text"] for i in cited)
    elif case.get("expect_history"):
        hit = any(by_id[i]["kind"] == "norm" and by_id[i]["record"]["code"].startswith(case["expect_history"])
                  for i in cited if i in by_id)
    else:
        hit = bool(cited & gold) and not has_forbidden
    # Both methods use the identical source-existence and exact-extract checks.
    evidence = output.get("evidence", [])
    integrity = sum(bool(e["source_id"] in by_id and e["quote"] and e["quote"] in by_id[e["source_id"]]["body"])
                    for e in evidence)
    return {"id": case["id"], "category": case["category"], "query": case["query"],
            "retrieval_success": hit, "source_ids": ids, "gold_source_ids": sorted(gold),
            "citation_count": len(evidence), "supported_citation_count": integrity,
            "relevant_citation_count": len(cited & gold), "unique_citation_count": len(cited),
            "citation_expected": not case.get("expect_rbac_block", False),
            "latency_ms": round(output["latency_ms"], 2)}


def _summary(rows):
    citations = sum(r["citation_count"] for r in rows)
    unique = sum(r["unique_citation_count"] for r in rows if r["citation_expected"])
    relevant = sum(r["relevant_citation_count"] for r in rows if r["citation_expected"])
    expected = [r for r in rows if r["citation_expected"]]
    return {"n_cases": len(rows), "retrieval_success_rate": statistics.mean(r["retrieval_success"] for r in rows),
            "citation_coverage": sum(r["citation_count"] > 0 for r in expected) / max(1, len(expected)),
            "source_integrity": sum(r["supported_citation_count"] for r in rows) / max(1, citations),
            "annotated_citation_precision": relevant / max(1, unique),
            "avg_latency_ms": round(statistics.mean(r["latency_ms"] for r in rows), 2)}


def _scale_to(target):
    count = len(build_memory_corpus("enterprise"))
    now = utc_now_iso()
    with db_session() as conn:
        for index in range(max(0, target - count)):
            code = f"GEN-{index:05d}"
            conn.execute("INSERT INTO enterprise_norms (id,title,category,code,severity,content,created_at) VALUES (?,?,?,?,?,?,?)",
                         (f"generated_{index}", f"模块{index % 50}资料条目 {code}", "合成规模评测", code, "warning",
                          f"资料编号 {code}：模块{index % 50} 的构建流水线应记录检查批次{index}及构建产物摘要。", now))
    return len(build_memory_corpus("enterprise"))


def run_evaluation(cases, output_dir, target_units=10000, repetitions=2):
    # M25 formerly ran an AST-only probe in just one arm; now both answer the same retrieval question.
    cases = [dict(c) for c in cases]
    cases[-1]["query"] = "claim_coupon 先 SELECT stock 再 UPDATE 弃用原因与替代实现"
    cases[-1].pop("probe_lab_id", None)
    small_units = len(build_memory_corpus("enterprise"))
    summaries, details = {}, {}
    for name in ("flat_shared_corpus", "layered_memory"):
        rows = []
        for case in cases:
            role = case["role"]
            corpus = build_memory_corpus(role)
            out = flat_retrieve(case["query"], role) if name == "flat_shared_corpus" else query_layered_memory(case["query"], role)
            rows.append(_evaluate(case, out, corpus))
        summaries[name] = _summary(rows)
        details[name] = rows

    units = _scale_to(target_units)
    workloads = [(c["query"], c["role"]) for c in cases]
    # Add exact identifiers distributed across the generated corpus, not just irrelevant padding.
    generated = max(0, units - small_units)
    codes = [f"GEN-{int(i * (generated - 1) / 9):05d}" for i in range(10)] if generated else []
    workloads += [(f"资料编号 {code} 对应的检查要求", "intern") for code in codes]
    scale = {}
    for name in summaries:
        times = []
        exact_hits = 0
        for _ in range(repetitions):
            for query, role in workloads:
                out = flat_retrieve(query, role) if name == "flat_shared_corpus" else query_layered_memory(query, role)
                times.append(out["latency_ms"])
                if query.startswith("资料编号 GEN-"):
                    code = query.split()[1]
                    evidence = out.get("evidence", [])
                    exact_hits += any(code in e["quote"] for e in evidence)
        ordered = sorted(times)
        scale[name] = {"query_count": len(times), "avg_latency_ms": round(statistics.mean(times), 2),
                       "p95_latency_ms": round(ordered[min(len(ordered)-1, int(len(ordered)*0.95))], 2),
                       "max_latency_ms": round(max(times), 2),
                       "exact_identifier_hit_rate": exact_hits / max(1, len(codes)*repetitions),
                       "mean_under_2s": statistics.mean(times) < 2000}
    result = {"measured_at_utc": utc_now_iso(), "environment": {"python": platform.python_version(), "platform": platform.platform()},
              "method": "shared corpus, role filtering, identical gold labels; keyword baseline vs routed memory retrieval; no LLM generation",
              "small_corpus_units": small_units, "scale_corpus_units": units, "summaries": summaries,
              "scale": scale, "cases": details,
              "limitations": ["25 curated cases, not a held-out general QA benchmark", "Synthetic scale corpus; local sequential reads, no network/concurrency",
                              "Source integrity checks exact extracts; annotated precision measures relevance, not full answer entailment",
                              "Keyword baseline has equal data and citations; no vector retrieval arm was evaluated"]}
    out = Path(output_dir)
    (out / "memory_benchmark_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# 三层工程记忆检索评测（共享语料与相同评分）", "",
             "两组使用相同规范、历史、关系边、决策、SOP及案例，均可引用，按相同标注评分。基线为关键词检索，非完整向量RAG。", "",
             "| 方法 | 案例数 | 证据检索成功率 | 引用覆盖率 | 来源与原文一致率 | 标注引用相关率 | 平均耗时 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for name, s in summaries.items():
        lines.append(f"| {name} | {s['n_cases']} | {s['retrieval_success_rate']:.1%} | {s['citation_coverage']:.1%} | {s['source_integrity']:.1%} | {s['annotated_citation_precision']:.1%} | {s['avg_latency_ms']} ms |")
    lines += ["", f"## 规模检索：{units} 个知识单元", "", "单位按数据库规范、事件、关系边、决策、SOP和案例记录分别计数。每次计时包含数据库读取和证据组装，不含生成答案。", "",
              "| 方法 | 查询次数 | 平均耗时 | P95 | 最大耗时 | 合成编号命中率 | 平均小于2秒 |", "|---|---:|---:|---:|---:|---:|---|"]
    for name, s in scale.items():
        lines.append(f"| {name} | {s['query_count']} | {s['avg_latency_ms']} ms | {s['p95_latency_ms']} ms | {s['max_latency_ms']} ms | {s['exact_identifier_hit_rate']:.1%} | {s['mean_under_2s']} |")
    lines += ["", "## 指标与限制", "", "- 引用覆盖率：应有证据的问题中，返回至少一个引用的比例。拒绝越权的问题不计入分母。",
              "- 来源与原文一致率：引用能定位到当前可见记录，且引用片段确实来自该记录；不等于答案正确率。",
              "- 标注引用相关率：返回的唯一来源中，属于本题预先标注相关来源的比例。",
              "- 证据检索成功率：命中至少一个标注来源且没有返回明确禁止的旧版；不是完整问答准确率。",
              "- 25个人工编写案例与合成干扰数据；本机顺序运行，不代表云端网络、多用户并发或真实企业资料表现。",
              "- 逐题来源、标注和失败结果见 JSON。未验证生成答案的引用支持率≥85%，旧报告的100%强制引用率不能作为该结论。",
              "- 本脚本使用临时数据库，不修改参赛业务库；无外部模型调用。",
              f"- 环境：Python {platform.python_version()}；{platform.platform()}；UTC {result['measured_at_utc']}。"]
    (out / "memory_benchmark_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"summaries": summaries, "scale_corpus_units": units, "scale": scale}, ensure_ascii=False, indent=2))
    return result
