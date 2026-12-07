"""A common, permission-filtered corpus for retrieval comparisons and source evidence."""

import json
from typing import Any, Dict, List

from app.database import db_session


def build_memory_corpus(role: str = "intern") -> List[Dict[str, Any]]:
    docs = []
    with db_session() as conn:
        for table, kind in (("enterprise_norms", "norm"), ("decision_evolutions", "decision"),
                            ("procedural_sops", "sop"), ("memory_relations", "relation"),
                            ("memory_case_studies", "case"), ("memory_episodes", "episode")):
            for raw in conn.execute(f"SELECT * FROM {table} WHERE (? = 'enterprise' OR access_role = 'all')", (role,)):
                row = dict(raw)
                title = row.get("title", row.get("source_entity", row.get("event_type", "")))
                if kind == "norm":
                    body = row["content"]
                    code = row["code"]
                elif kind == "decision":
                    from app.data.knowledge_cases import decision_content
                    body = decision_content(row)
                    code = row["norm_citation"]
                elif kind == "sop":
                    body = "\n".join(json.loads(row["steps_json"]))
                    code = row["id"]
                elif kind == "relation":
                    body = f"{row['source_entity']} --[{row['relation']}]--> {row['target_entity']} (依据 {row['source_ref']})"
                    code = row["id"]
                elif kind == "case":
                    body = f"修复依据：{row['why_abandoned']}\n已验证实现：\n{row['replacement_code']}"
                    code = row["id"]
                else:
                    body = row["why_abandoned"]
                    code = row["id"]
                docs.append({
                    "source_id": f"{kind}:{row['id']}", "kind": kind, "id": row["id"],
                    "title": title, "body": body, "code": code,
                    "version": str(row.get("version", "")), "status": row.get("status", "active"),
                    "search_text": " ".join(str(row.get(key, "")) for key in (
                        "title", "code", "topic", "code_symbol", "source_entity", "target_entity", "source_ref",
                        "incident_ref", "deprecated_code", "supersedes_code", "norm_citation", "norm_refs_json")) + " " + body,
                    "record": row,
                })
    return docs


def attach_source_evidence(result: Dict[str, Any], role: str, graph_ids: List[str]) -> Dict[str, Any]:
    """Check that rendered extracts come from visible stored records, not fabricated labels.

    This verifies source existence and verbatim support only, not general answer correctness.
    """
    corpus = {doc["source_id"]: doc for doc in build_memory_corpus(role)}
    evidence = []
    for item in result["matched_items"]:
        doc = corpus.get(item.get("source_id"))
        reference_ok = False
        if doc:
            r = doc["record"]
            if doc["kind"] == "norm":
                reference_ok = f"{r['code'].split('@')[0]}@{r['version']}" in item["citation"]
            elif doc["kind"] == "decision":
                reference_ok = r["norm_citation"] in item["citation"] and r["incident_ref"] in item["citation"]
            else:
                reference_ok = r["id"] in item["citation"]
        supported = bool(reference_ok and item["content"] and item["content"] in doc["body"])
        item["evidence_verified"] = supported
        if doc:
            evidence.append({"source_id": doc["source_id"], "kind": doc["kind"], "title": doc["title"],
                             "version": doc["version"], "status": doc["status"],
                             "quote": item["content"], "citation": item["citation"], "verbatim_support": supported})
    for source_id in dict.fromkeys(graph_ids):
        doc = corpus.get(source_id)
        if doc:
            evidence.append({"source_id": source_id, "kind": "relation", "title": doc["title"],
                             "version": "", "status": doc["status"], "quote": doc["body"],
                             "citation": f"[{doc['record']['source_ref']}]", "verbatim_support": True})
    result["evidence"] = evidence
    result["citation_integrity"] = all(e["verbatim_support"] for e in evidence) and bool(evidence)
    return result
