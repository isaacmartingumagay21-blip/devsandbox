"""Original scenario baselines, not fabricated student deliveries or approvals."""
import hashlib
from textwrap import dedent


V1_CODE = dedent('''
    def build_quote(subtotal_cents: int, coupon_cents: int) -> dict:
        if any(type(value) is not int or value < 0
               for value in (subtotal_cents, coupon_cents)):
            raise ValueError("金额必须为非负整数分")
        discount_cents = min(subtotal_cents, coupon_cents)
        merchandise_cents = subtotal_cents - discount_cents
        return {
            "subtotal_cents": subtotal_cents,
            "discount_cents": discount_cents,
            "merchandise_cents": merchandise_cents,
            "payable_cents": merchandise_cents,
        }
''').strip()

V1_CHECKS = dedent('''
    from candidate import build_quote

    def check(subtotal, coupon):
        discount = min(subtotal, coupon)
        expected = {"subtotal_cents": subtotal, "discount_cents": discount,
                    "merchandise_cents": subtotal - discount,
                    "payable_cents": subtotal - discount}
        assert build_quote(subtotal, coupon) == expected

    for args in ((10000, 2000), (1000, 5000), (0, 0), (9900, 0), (9899, 0)):
        check(*args)
    for value in (-1, True, False, 1.5, "100", None):
        for args in ((value, 0), (0, value)):
            try:
                build_quote(*args)
            except ValueError:
                pass
            else:
                raise AssertionError("拒绝非法金额：" + repr(args))
''').strip()

V1_REQUIREMENTS = [
    "金额单位为整数分；两个参数都必须满足 type(x) is int 且 x >= 0，否则抛 ValueError。",
    "discount_cents = min(subtotal_cents, coupon_cents)，优惠最多抵扣商品金额。",
    "merchandise_cents = subtotal_cents - discount_cents。",
    "V1不收配送费，payable_cents = merchandise_cents；仅返回四个约定字段。",
]

GROUPBUY_V1_BASELINE = {
    "id": "dec_teach_groupbuy_v1", "topic": "teach_groupbuy_v1",
    "title": "社区团购结算 V1：仅商品与优惠的原始需求基线",
    "domain": "社区团购需求版本演进",
    "code_symbol": "teaching/groupbuy_v1.py::build_quote",
    "keywords": ["社区团购", "团购", "groupbuy", "V1", "原始需求", "build_quote", "配送变更"],
    "scenario": "【原创教学基线】CASE-GROUPBUY-1205 的V1只结算商品与优惠，不收配送费；供后续V2追加配送要求时比较。",
    "rule": "；".join(V1_REQUIREMENTS),
    "why": "V1在原需求下正确。客户发布V2配送变更后，四字段返回和不收配送费的假设需要调整；这不代表V1在原约定下有缺陷。",
    "scope": "仅适用于社区团购V1商品与优惠结算；V2须按优惠后商品金额满9900分免运，否则另收600分，增加shipping_cents。V1历史基线保留，不能作为V2现行验收标准。",
    "sources": [{"title": "Python整数与布尔类型（工程原理参考）",
                 "url": "https://docs.python.org/3/library/stdtypes.html#numeric-types-int-float-complex",
                 "principle": "Python中bool是int的子类型；本工单明确排除布尔值，故使用type(x) is int。V1/V2业务数字由本项目原创设计，非来源规定。"}],
    # A baseline is not an old defect: both views describe the correct V1.
    "before": V1_CODE, "after": V1_CODE,
    "checks": V1_CHECKS.replace("from candidate import build_quote\n", ""),
    "validation_code": V1_CHECKS,
    "examples": ["10000,2000→商品8000、实付8000分（V1不加配送费）",
                 "1000,5000→优惠1000、商品0、实付0分", "0,0→四字段均为0",
                 "9900/9899均不收配送费", "两个参数分别拒绝负数、布尔、浮点、字符串与None"],
    "questions": ["V1不收配送费为什么不是错误？需求变更后哪些假设需要调整？",
                  "V2应按优惠前还是优惠后金额判断包邮？为什么优惠券不能抵扣配送费？"],
    "origin": "scenario_baseline", "baseline_version": "V1",
    "catalog_version": "2026-12-07.1",
    "comparison_profile": {
        "family": "groupbuy_quote", "context_terms": ["团购", "groupbuy"],
        "function": "build_quote", "parameters": ["subtotal_cents", "coupon_cents"],
        "goal": "社区团购V1：实现商品与优惠结算，不收配送费。",
        "requirements": V1_REQUIREMENTS,
        "interfaces": [{"signature": "build_quote(subtotal_cents: int, coupon_cents: int) -> dict",
                        "returns": ["subtotal_cents", "discount_cents", "merchandise_cents", "payable_cents"]}],
        "harness_hash": hashlib.sha256(V1_CHECKS.encode()).hexdigest(),
        "norm_refs": [],
    },
}
