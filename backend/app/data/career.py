"""Transparent prototype competency models. Templates are not live vacancies."""

SKILLS = {
    "requirements": "需求澄清与方案设计",
    "implementation": "代码实现与交付",
    "testing": "测试与边界验证",
    "security": "安全编码与数据合规",
    "concurrency": "并发与接口可靠性",
    "explanation": "代码理解与技术表达",
}

ROLES = {
    "backend": {"title": "Python 后端开发", "requirements": {"requirements": 70, "implementation": 75, "testing": 70, "concurrency": 70, "explanation": 70},
                "description": "从业务需求实现接口，并能验证边界、并发和失败处理。"},
    "security": {"title": "应用安全与合规开发", "requirements": {"requirements": 65, "implementation": 70, "security": 80, "testing": 75, "explanation": 70},
                 "description": "识别注入与敏感信息风险，实现并验证安全改造。"},
    "quality": {"title": "测试开发与质量保障", "requirements": {"requirements": 70, "implementation": 65, "testing": 80, "security": 65, "explanation": 75},
                "description": "把验收标准落实为可复现检查，解释缺陷并验证修复。"},
}

LAB_SKILLS = {
    "lab_concurrency_hotfix": ["requirements", "implementation", "testing", "concurrency", "explanation"],
    "lab_sqli_redaction": ["requirements", "implementation", "testing", "security", "explanation"],
    "lab_ratelimit_api": ["requirements", "implementation", "testing", "concurrency", "explanation"],
}

DIAGNOSTIC = [
    {"id": "d1", "skill": "requirements", "question": "客户只说“退款接口要更稳”，开始实现前应优先做什么？",
     "options": [{"id": "a", "text": "直接实现最常见的退款逻辑"}, {"id": "b", "text": "确认退款边界、异常返回及可验证的验收条件"}, {"id": "c", "text": "先优化页面配色"}], "answer": "b",
     "feedback": "把模糊诉求变成输入、输出、边界和验收标准。"},
    {"id": "d2", "skill": "implementation", "question": "修改已有接口时，怎样降低破坏调用方的风险？",
     "options": [{"id": "a", "text": "保持接口契约，提交最小改动并验证既有行为"}, {"id": "b", "text": "重写所有模块以统一风格"}, {"id": "c", "text": "只验证新功能能运行"}], "answer": "a",
     "feedback": "交付需要兼容已有契约，且保留可核验的修改范围。"},
    {"id": "d3", "skill": "testing", "question": "哪种测试证据更适合验证“已修复负金额缺陷”？",
     "options": [{"id": "a", "text": "AI 报告说修复成功"}, {"id": "b", "text": "只测试一个正常订单"}, {"id": "c", "text": "同一边界用例在旧版失败、修复版通过，正常用例也保持通过"}], "answer": "c",
     "feedback": "用外部验收条件和回归检查，而不是仅采信实现者的自述。"},
    {"id": "d4", "skill": "security", "question": "查询用户订单并写日志时，哪种方案更合适？",
     "options": [{"id": "a", "text": "拼接 SQL，日志保留完整手机号便于排障"}, {"id": "b", "text": "参数化 SQL，日志与输出按约定脱敏"}, {"id": "c", "text": "只在页面隐藏手机号"}], "answer": "b",
     "feedback": "同时检查查询注入、日志泄露和输出中的敏感数据。"},
    {"id": "d5", "skill": "concurrency", "question": "多个请求同时扣减最后一件库存时，主要风险是什么？",
     "options": [{"id": "a", "text": "先读后写之间存在竞争窗口，需要事务或原子条件更新"}, {"id": "b", "text": "把请求重试次数调高即可"}, {"id": "c", "text": "单线程用例通过就没有风险"}], "answer": "a",
     "feedback": "并发正确性需要覆盖竞争窗口和原子性。"},
    {"id": "d6", "skill": "explanation", "question": "AI 辅助完成代码后，哪种材料最能补充说明你理解了实现？",
     "options": [{"id": "a", "text": "只提交一张运行成功截图"}, {"id": "b", "text": "说明修改行的取舍、边界、失败路径，并接受针对代码的追问"}, {"id": "c", "text": "只提供 AI 的回答记录"}], "answer": "b",
     "feedback": "交付物可运行与本人理解是不同证据，需要分别核验。"},
]


def seed_jobs(conn, now):
    import json
    for role_id, role in ROLES.items():
        conn.execute("INSERT OR IGNORE INTO career_jobs (id,title,role_id,description,requirements_json,source_kind,created_by,created_at) "
                     "VALUES (?,?,?,?,?,'template','system',?)",
                     (f"template_{role_id}", role["title"] + " · 能力模板", role_id, role["description"], json.dumps(role["requirements"]), now))
