"""Tests always use a disposable database and never call a paid model endpoint."""
import os
import sys
import tempfile
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DEVSANDBOX_DB_PATH"] = str(Path(tempfile.mkdtemp(prefix="devsandbox_tests_")) / "tests.db")
os.environ["DEEPSEEK_API_KEY"] = ""


@pytest.fixture(autouse=True)
def isolated_test_database(tmp_path, monkeypatch):
    """Each test owns its corpus; publications/policy revisions cannot leak."""
    from app import config, database
    path = tmp_path / 'isolated.db'
    monkeypatch.setenv('DEVSANDBOX_DB_PATH', str(path))
    monkeypatch.setenv('DEEPSEEK_API_KEY', '')
    monkeypatch.setattr(config, 'DB_PATH', path)
    monkeypatch.setattr(database, 'DB_PATH', path)
    yield


def complete_materials(client, session_id, headers):
    """Exercise real report/Q&A endpoints before a test's supervisor approval."""
    from app.engine.scoring import required_report_stages
    url = f"/api/intern/sessions/{session_id}"
    session = client.get(url, headers=headers).json()
    for stage in required_report_stages(session["pipeline_stages"]):
        if stage not in session["stage_deliverables"]:
            result = client.post(url + "/stage-deliverable", headers=headers, json={"stage_name": stage, "content": "一、目标：按任务约定完成接口与数据处理。\n二、依据：对照当前代码、输入参数与业务边界，检查事务、异常与返回值。\n三、验证：运行正常输入、负数边界、并发或安全用例，核对实际结果，失败时回滚并保留证据。"})
            assert result.status_code == 200, result.text
    if not session["qa_evaluation"]:
        result = client.post(url + "/targeted-qa/generate", headers=headers)
        assert result.status_code == 200, result.text
        answers = [{"id": q["id"], "answer": "结合当前接口检查参数和边界，使用事务、原子更新与回滚处理并发，验证rowcount和异常；SQL采用参数化并对日志脱敏，再运行独立用例核对结果。", "elapsed_sec": 25} for q in result.json()["questions"]]
        result = client.post(url + "/targeted-qa/submit", headers=headers, json={"answers": answers})
        assert result.status_code == 200, result.text
    return client.get(url, headers=headers).json()

