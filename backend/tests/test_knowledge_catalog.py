"""Teaching code must reproduce a meaningful old/new difference and restore safely."""
import sqlite3

import pytest

from app.data.knowledge_cases import KNOWLEDGE_CASES, seed_knowledge_cases
from app.database import _create_schema_and_seed, init_db
from app.engine.memory_engine import get_memory_overview, query_layered_memory


def must_raise(kind, call):
    with pytest.raises(kind):
        call()


@pytest.mark.parametrize("case", KNOWLEDGE_CASES, ids=lambda case: case["topic"])
def test_teaching_implementation_and_reproducible_old_defect(case):
    after = {"must_raise": must_raise}
    exec(compile(case["after"], case["topic"], "exec"), after)
    exec(compile(case["checks"], case["topic"]+"_checks", "exec"), after)
    before = {"must_raise": must_raise}
    exec(compile(case["before"], case["topic"]+"_old", "exec"), before)
    try:
        exec(compile(case["checks"], case["topic"]+"_checks", "exec"), before)
    except (AssertionError, ValueError, sqlite3.Error, TimeoutError, pytest.fail.Exception):
        pass
    else:
        pytest.fail("The published scenario must expose an actual defect in the old code")


def test_seed_recovery_and_restart_preserve_user_edits_and_usage():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    _create_schema_and_seed(conn)
    count = conn.execute("SELECT COUNT(*) FROM decision_evolutions").fetchone()[0]
    first = KNOWLEDGE_CASES[0]
    conn.execute("UPDATE decision_evolutions SET title='团队自己的补充',helped_intern_count=2 WHERE id=?", (first["id"],))
    seed_knowledge_cases(conn, "later")
    assert conn.execute("SELECT COUNT(*) FROM decision_evolutions").fetchone()[0] == count
    row = conn.execute("SELECT * FROM decision_evolutions WHERE id=?", (first["id"],)).fetchone()
    assert row["title"] == "团队自己的补充" and row["helped_intern_count"] == 2
    for table in ("decision_evolutions", "memory_episodes", "procedural_sops", "memory_relations"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE id LIKE '%teach_%'").fetchone()[0] >= len(KNOWLEDGE_CASES)
    assert not conn.execute("SELECT 1 FROM enterprise_norms WHERE code LIKE 'TEACH:%'").fetchone()
    conn.close()
    fresh = sqlite3.connect(":memory:")
    fresh.row_factory = sqlite3.Row
    _create_schema_and_seed(fresh)
    assert fresh.execute("SELECT COUNT(*) FROM decision_evolutions WHERE id LIKE 'dec_teach_%'").fetchone()[0] == len(KNOWLEDGE_CASES)
    assert fresh.execute("SELECT SUM(helped_intern_count) FROM decision_evolutions WHERE id LIKE 'dec_teach_%'").fetchone()[0] == 0
    fresh.close()


def test_teaching_catalog_has_sources_and_is_not_reported_as_approved_work():
    init_db()
    overview = get_memory_overview()
    assert overview["pipeline_funnel"]["teaching_cases_count"] == len(KNOWLEDGE_CASES)
    teaching = [d for d in overview["decision_evolutions"] if d["origin"] == "public_reference_teaching"]
    assert len(teaching) == len(KNOWLEDGE_CASES)
    for item in teaching:
        assert item["sources"] and item["applicability"] and item["validation_examples"]
        assert len(item["sop_steps"]) == 5
        assert item["source_episode_count"] == 1


@pytest.mark.parametrize("query,case_id", [
    ("客户变更后配送费如何计算", "dec_teach_shipping_change"),
    ("重复回调如何幂等", "dec_teach_idempotency"),
    ("缓存规范更新后版本仍旧", "dec_teach_cache_version"),
    ("同秒分页漏单", "dec_teach_pagination"),
    ("teaching/money.py::to_cents关联哪些规则", "dec_teach_money"),
])
def test_teaching_examples_are_retrievable_with_valid_evidence(query, case_id):
    init_db()
    result = query_layered_memory(query, role="intern")
    found = [item for item in result["matched_items"] if item["source_id"] == "decision:"+case_id]
    assert found and found[0]["origin"] == "public_reference_teaching"
    assert found[0]["evidence_verified"]
    assert found[0]["sources"][0]["url"].startswith("https://")
