import test from "node:test";
import assert from "node:assert/strict";
import {
  detectLabContractMismatch,
  extractExplicitInterfaceNames,
} from "../src/utils/taskContractGuard.js";

test("detectLabContractMismatch blocks build_quote brief bound to calc lab", () => {
  const calcLab = {
    id: "lab_custom_calc",
    title: "calc核验测试",
    required_symbols: ["calc"],
    defined_symbols: ["calc"],
    interface_signatures: ["calc(value)"],
    brief: "输入非负整数并返回同一个整数。",
    contract_notes: "calc(value)",
    project_files: [{ path: "candidate.py", content: "def calc(value):\n    return value\n" }],
  };
  const mismatch = detectLabContractMismatch(
    calcLab,
    "社区团购 V2",
    "请实现接口 build_quote(subtotal_cents, coupon_cents)，返回优惠封顶与配送费五字段结果。"
  );
  assert.ok(mismatch);
  assert.deepEqual(mismatch.mismatched, ["build_quote"]);
  assert.deepEqual(mismatch.labSymbols, ["calc"]);
});

test("detectLabContractMismatch passes matching build_quote lab and normal prose briefs", () => {
  const groupbuyLab = {
    id: "lab_custom_v2",
    title: "社区团购 V2 订单结算服务",
    required_symbols: ["build_quote"],
    defined_symbols: ["build_quote"],
    interface_signatures: ["build_quote(subtotal_cents: int, coupon_cents: int) -> dict"],
    brief: "实现 build_quote 结算与满额包邮规则。",
    contract_notes: "",
    project_files: [{ path: "candidate.py", content: "def build_quote(subtotal_cents, coupon_cents):\n    return {}\n" }],
  };
  assert.equal(
    detectLabContractMismatch(
      groupbuyLab,
      "社区团购 V2",
      "按 build_quote(subtotal_cents, coupon_cents) 返回含 `shipping_cents` 的五字段结果。"
    ),
    null
  );
  assert.equal(
    detectLabContractMismatch(
      groupbuyLab,
      "双十二加练场次",
      "强调优惠后满9900分免运费、int(x) 与 max(0, x) 边界校验。"
    ),
    null
  );
  assert.deepEqual(
    extractExplicitInterfaceNames("调用 `user_id`、`subtotal_cents` 与 round(x, 2)"),
    []
  );
});
