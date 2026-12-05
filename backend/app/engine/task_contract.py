"""Published task facts. Model output cannot change interface or acceptance rules."""
import ast

BUILTIN_FACTS = {
    "lab_concurrency_hotfix": {
        "interfaces": [
            {"path": "app/service.py", "signature": "claim_coupon(db_path: str, user_id: str, coupon_id: int) -> bool", "returns": "成功返回 True；库存不足返回 False；不得改成响应字典或抛出未捕获异常。"},
            {"path": "app/api.py", "signature": "post_claim_coupon(request_body: dict) -> dict", "returns": "响应对象包含 code、ok、message：成功 code=200、ok=True；库存不足 code=409、ok=False；缺少 user_id 时 code=400。code 是响应对象字段。"},
        ],
        "requirements": ["初始库存 10 张，验收同时发起 30 个并发领券请求。", "最终最多成功发放 10 张，库存不为负；领券记录与库存结果一致，失败请求稳定返回 False。", "保留真实并发和原有接口，不得通过改大库存或绕过验收获得通过。"],
    },
    "lab_sqli_redaction": {
        "interfaces": [{"path": "app/repository.py", "signature": "query_user_orders(db_path, username, status_filter=None, logger_fn=print) -> List[Dict]", "returns": "返回指定用户的订单列表；可按 status_filter 筛选。返回数据与审计日志中的手机号均须脱敏。"}],
        "requirements": ["仅查询目标用户订单，可选状态筛选应生效。", "攻击载荷不能读取其他用户数据，日志和输出不能暴露完整手机号。", "保留现有接口及调用关系。"],
    },
    "lab_ratelimit_api": {
        "interfaces": [{"path": "app/policy_service.py", "signature": "RefundPolicyService(max_requests=5, window_sec=1.0).handle_refund_query(client_id, order_days, is_opened, now_ts) -> Dict", "returns": "返回包含 code、approved、reason 的对象；正常请求 code=200，非法输入 code=400，超过限流要求 code=429。"}],
        "requirements": ["同一 client_id 在 1 秒窗口内最多允许 5 次请求，窗口过期后应恢复。", "0 到 7 天且未拆封时允许退款，超过 7 天或已拆封时拒绝。", "负数天数及非法输入必须拒绝，不得自行编造退款承诺。"],
    },
}


def public_task_facts(lab):
    if lab["id"] in BUILTIN_FACTS:
        return BUILTIN_FACTS[lab["id"]]
    interfaces = []
    for f in lab.get("project_files", []):
        if not f["path"].endswith(".py"):
            continue
        try:
            tree = ast.parse(f["content"])
        except SyntaxError:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                returns = ast.unparse(node.returns) if node.returns else "未声明返回类型"
                interfaces.append({"path": f["path"], "signature": f"{node.name}({ast.unparse(node.args)}) -> {returns}", "returns": "具体业务返回约定以教师填写的接口与验收约定为准；未声明的内容请联系教师补充。"})
            elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                interfaces.append({"path": f["path"], "signature": node.name, "returns": "请遵循项目公开接口及教师发布的验收约定。"})
    notes = lab.get("contract_notes", "").strip()
    return {"interfaces": interfaces[:30], "requirements": [notes] if notes else ["教师尚未补充具体业务返回值与边界，请按已发布业务说明作答；有疑问时请教师确认，不推断隐藏测试内容。"]}


def render_facts(contract, section="all"):
    parts = []
    if section in ("all", "goal"):
        parts.append("【已发布任务】\n" + contract["goal"])
    if section in ("all", "interfaces"):
        parts.append("【接口约定】\n" + "\n".join(f"- {f['signature']}：{f['returns']}" for f in contract.get("interfaces", [])))
    if section in ("all", "requirements"):
        parts.append("【验收要求】\n" + "\n".join("- " + r for r in contract.get("requirements", [])))
    return "\n\n".join(parts)
