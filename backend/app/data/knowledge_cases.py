"""Original teaching scenarios grounded in public documentation, not customer incidents.

Scenario requirements and code are authored for this project. References explain
the engineering principles; they do not establish company rules or certify code.
Keep stable IDs: startup inserts missing seeds without replacing user knowledge.
"""
import ast
from textwrap import dedent
from app.data.knowledge_baselines import GROUPBUY_V1_BASELINE

CATALOG_VERSION = "2026-12-07.1"


def _case(key, title, domain, keywords, scenario, rule, why, scope, source_title,
          source_url, principle, before, after, checks, examples, questions):
    symbol = next(node.name for node in ast.parse(dedent(after)).body if isinstance(node, ast.FunctionDef))
    return dict(id=f"dec_teach_{key}", topic=f"teach_{key}", title=title, domain=domain,
                code_symbol=f"teaching/{key}.py::{symbol}",
                keywords=keywords, scenario=scenario, rule=rule, why=why, scope=scope,
                sources=[dict(title=source_title, url=source_url, principle=principle)],
                before=dedent(before).strip(), after=dedent(after).strip(),
                checks=dedent(checks).strip(), examples=examples, questions=questions,
                origin="public_reference_teaching", catalog_version=CATALOG_VERSION)


KNOWLEDGE_CASES = [
    _case("money", "订单金额：从浮点截断改为十进制明确舍入", "商品计价", ["金额", "精度", "decimal", "舍入"],
          "【教学情景】企业接入字符串报价，0.105元按本工单的四舍五入规则应记为11分。",
          "只接收有限、非负的十进制字符串，ROUND_HALF_UP到分；这是一条示例工单约定。",
          "浮点近似和直接int截断混在一起，可能把应计金额少记一分；先确定舍入规则再编码。",
          "单币种、字符串金额教学实现；多币种小数位、税费和超大金额需另定精度与边界。",
          "Python decimal", "https://docs.python.org/3/library/decimal.html",
          "十进制表示与显式舍入模式适合需要明确金额精度的计算。",
          '''
          def to_cents(text):
              return int(float(text) * 100)
          ''', '''
          from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
          def to_cents(text):
              if not isinstance(text, str):
                  raise ValueError("amount must be decimal text")
              try:
                  value = Decimal(text)
                  if not value.is_finite() or value < 0:
                      raise ValueError("invalid amount")
                  return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
              except InvalidOperation as exc:
                  raise ValueError("invalid amount") from exc
          ''', '''
          assert to_cents("0.105") == 11
          assert to_cents("19.99") == 1999
          assert to_cents("0") == 0
          for value in ("NaN", "Infinity", "-0.01", "bad", True):
              must_raise(ValueError, lambda: to_cents(value))
          ''', ["0.105元→11分", "19.99元→1999分", "拒绝NaN、负数与布尔值"],
          ["为什么此工单不能直接int(float金额*100)？", "换一种舍入规则时，需要同步修改哪些验收例子？"]),
    _case("shipping_change", "客户中途变更：优惠后满额包邮，优惠券不抵配送费", "需求变更与回归", ["配送", "包邮", "变更", "优惠", "build_quote"],
          "【教学情景】社区团购V1只结算商品；客户追加V2：优惠后商品金额满9900分包邮，否则收600分配送费。",
          "实际优惠=min(商品金额,券额)；按优惠后商品金额判断包邮，配送费在抵扣后单独相加。",
          "沿用优惠前金额判断包邮，会让10000分商品抵扣2000分后仍误免配送费。",
          "仅当主管正式发布这个V2变更时适用；不能据此要求V1学生实现配送功能。",
          "Python decimal：金额表示背景", "https://docs.python.org/3/library/decimal.html",
          "金额精度需要明确定义；本例门槛和计费顺序均为原创教学工单要求，并非来源规定。",
          '''
          def build_quote(subtotal, coupon):
              net = max(0, subtotal - coupon)
              shipping = 0 if subtotal >= 9900 else 600
              return {"merchandise": net, "shipping": shipping, "payable": net + shipping}
          ''', '''
          def build_quote(subtotal, coupon):
              if any(type(x) is not int or x < 0 for x in (subtotal, coupon)):
                  raise ValueError("nonnegative integer cents required")
              net = subtotal - min(subtotal, coupon)
              shipping = 0 if net >= 9900 else 600
              return {"merchandise": net, "shipping": shipping, "payable": net + shipping}
          ''', '''
          assert build_quote(10000, 2000) == {"merchandise":8000,"shipping":600,"payable":8600}
          assert build_quote(9900, 0)["shipping"] == 0
          assert build_quote(9899, 0)["shipping"] == 600
          assert build_quote(1000, 5000)["payable"] == 600
          must_raise(ValueError, lambda: build_quote(True, 0))
          must_raise(ValueError, lambda: build_quote(-1, 0))
          ''', ["10000−2000：实付8600分", "门槛9900/9899分别免运/收费", "超额券不抵600分配送费"],
          ["客户变更后，原测试通过为什么仍可能交付错误？", "优惠先算还是运费先算，哪个输入最容易揭示差异？"]),
    _case("idempotency", "支付回调重复到达：按事件键去重并核对原始金额", "回调与防重复处理", ["回调", "幂等", "重复", "event_key"],
          "【教学情景】客户端超时后重发同一支付事件；重复回调不得重复入账，相同事件键换金额必须拒绝。",
          "事件键由可信上游提供；同键同金额返回原记录，同键不同金额报冲突。",
          "每次回调直接插入会造成重复处理，或把唯一约束异常直接暴露为失败；去重还须核对请求内容。",
          "仅演示SQLite单库事件落账；真实支付还需验签、订单归属、金额校验、持久幂等键和并发测试。",
          "Stripe Idempotent requests", "https://docs.stripe.com/api/idempotent_requests",
          "重试请求可使用幂等键避免重复执行；这里是本系统自定义的事件处理示例。",
          '''
          def record_event(conn, key, amount):
              with conn:
                  conn.execute("INSERT INTO charges VALUES (?, ?)", (key, amount))
              return amount
          ''', '''
          def record_event(conn, key, amount):
              if not isinstance(key, str) or not key or type(amount) is not int or amount <= 0:
                  raise ValueError("invalid event")
              with conn:
                  conn.execute("INSERT INTO charges VALUES (?, ?) ON CONFLICT(event_key) DO NOTHING", (key, amount))
                  saved = conn.execute("SELECT amount FROM charges WHERE event_key=?", (key,)).fetchone()[0]
                  if saved != amount:
                      raise ValueError("event payload conflict")
              return saved
          ''', '''
          import sqlite3
          conn = sqlite3.connect(":memory:")
          conn.execute("CREATE TABLE charges(event_key TEXT PRIMARY KEY, amount INTEGER)")
          assert record_event(conn, "evt-1", 1200) == 1200
          assert record_event(conn, "evt-1", 1200) == 1200
          assert conn.execute("SELECT COUNT(*) FROM charges").fetchone()[0] == 1
          must_raise(ValueError, lambda: record_event(conn, "evt-1", 900))
          assert conn.execute("SELECT SUM(amount) FROM charges").fetchone()[0] == 1200
          conn.close()
          ''', ["同一事件调用两次仍一条账", "同键改金额报冲突", "冲突后原金额保留"],
          ["为什么只捕获重复插入异常还不足以证明幂等？", "同一键金额变化时为什么不能直接返回成功？"]),
    _case("rollback", "扣款成功但凭据失败：事务内保证一起提交或回滚", "数据一致性", ["事务", "回滚", "扣款", "凭据"],
          "【教学情景】实训积分扣减后需要写凭据；凭据服务模拟失败时，不应留下已扣积分。",
          "本地余额扣减与本地凭据记录必须在同一个数据库事务中完成。",
          "提前提交扣减使后续异常无法恢复余额；只有把所有本地变更纳入事务才能一起回滚。",
          "仅覆盖同一SQLite连接内的本地事务，不能保证外部支付或跨服务事务原子性。",
          "SQLite Transaction", "https://www.sqlite.org/lang_transaction.html",
          "BEGIN/COMMIT/ROLLBACK控制事务边界；SQLite同时只允许一个写事务。",
          '''
          def debit(conn, amount, audit_ok=True):
              conn.execute("UPDATE wallet SET balance=balance-? WHERE id=1", (amount,))
              conn.commit()
              if not audit_ok:
                  raise RuntimeError("audit failed")
              conn.execute("INSERT INTO audit VALUES (?)", (amount,))
              conn.commit()
          ''', '''
          def debit(conn, amount, audit_ok=True):
              if type(amount) is not int or amount <= 0:
                  raise ValueError("invalid amount")
              with conn:
                  cur = conn.execute("UPDATE wallet SET balance=balance-? WHERE id=1 AND balance>=?", (amount, amount))
                  if cur.rowcount != 1:
                      raise ValueError("insufficient balance")
                  if not audit_ok:
                      raise RuntimeError("audit failed")
                  conn.execute("INSERT INTO audit VALUES (?)", (amount,))
          ''', '''
          import sqlite3
          conn = sqlite3.connect(":memory:")
          conn.executescript("CREATE TABLE wallet(id INTEGER PRIMARY KEY,balance INTEGER); INSERT INTO wallet VALUES(1,100); CREATE TABLE audit(amount INTEGER);")
          must_raise(RuntimeError, lambda: debit(conn, 30, False))
          assert conn.execute("SELECT balance FROM wallet").fetchone()[0] == 100
          assert conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0] == 0
          debit(conn, 30)
          assert conn.execute("SELECT balance FROM wallet").fetchone()[0] == 70
          must_raise(ValueError, lambda: debit(conn, 80))
          assert conn.execute("SELECT balance FROM wallet").fetchone()[0] == 70
          conn.close()
          ''', ["凭据失败：余额100保留", "成功扣30：余额70且一条凭据", "余额不足拒绝且不改账"],
          ["为什么第一步成功不代表整个业务成功？", "本地回滚能否撤销已经发给外部服务的请求？"]),
    _case("ownership", "订单查询：参数化之外还要验证所属用户", "数据访问范围", ["越权", "隔离", "归属", "订单", "owner"],
          "【教学情景】两个实习生模拟不同客户，猜中订单ID不能查看其他客户订单。",
          "owner取自已认证身份，查询同时约束订单ID与owner，不信任浏览器自报owner。",
          "参数化能防SQL注入，但只按订单ID查询仍会产生横向越权。",
          "示例仅查询行级归属；团队共享、主管权限和审计需另定义访问策略。",
          "OWASP Authorization Cheat Sheet", "https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html",
          "权限需要逐请求校验，不能把难猜的对象ID当作授权。",
          '''
          def get_order(conn, order_id, authenticated_owner):
              return conn.execute("SELECT id, amount FROM orders WHERE id=?", (order_id,)).fetchone()
          ''', '''
          def get_order(conn, order_id, authenticated_owner):
              return conn.execute("SELECT id, amount FROM orders WHERE id=? AND owner=?", (order_id, authenticated_owner)).fetchone()
          ''', '''
          import sqlite3
          conn = sqlite3.connect(":memory:")
          conn.executescript("CREATE TABLE orders(id INTEGER, owner TEXT, amount INTEGER); INSERT INTO orders VALUES(1,'alice',100),(2,'bob',200);")
          assert get_order(conn, 1, "alice") == (1, 100)
          assert get_order(conn, 2, "alice") is None
          assert get_order(conn, 2, "bob") == (2, 200)
          assert get_order(conn, "1 OR 1=1", "alice") is None
          conn.close()
          ''', ["本人订单可见", "其他用户订单不可见", "注入字串按普通参数处理"],
          ["SQL已经参数化了，为什么仍可能泄露别人的订单？", "owner应该从哪里取得，为什么？"]),
    _case("pagination", "订单列表同秒创建：用时间与ID共同确定翻页顺序", "列表与数据导出", ["分页", "游标", "漏单", "created_at"],
          "【教学情景】同一秒有多条订单，导出下一页时仅用创建时间作为游标，导致同秒剩余订单消失。",
          "按(created_at,id)升序，下一页用同样的二元组严格大于上页尾记录。",
          "只比较时间会跳过时间相同的记录；唯一次序和游标条件必须保持一致。",
          "示例验证静态数据集；若导出期间允许历史时间回填或修改排序字段，还需快照策略。",
          "PostgreSQL LIMIT and OFFSET", "https://www.postgresql.org/docs/current/queries-limit.html",
          "分页结果需要唯一且可预期的排序；本例用SQLite演示复合游标。",
          '''
          def page_orders(conn, after, size):
              return conn.execute("SELECT created_at,id FROM orders WHERE created_at>? ORDER BY created_at,id LIMIT ?", (after[0],size)).fetchall()
          ''', '''
          def page_orders(conn, after, size):
              if type(size) is not int or not 1 <= size <= 100:
                  raise ValueError("invalid page size")
              return conn.execute("SELECT created_at,id FROM orders WHERE (created_at,id)>(?,?) ORDER BY created_at,id LIMIT ?", (*after,size)).fetchall()
          ''', '''
          import sqlite3
          conn = sqlite3.connect(":memory:")
          conn.executescript("CREATE TABLE orders(created_at INTEGER,id INTEGER PRIMARY KEY); INSERT INTO orders VALUES(10,1),(10,2),(10,3),(11,4);")
          first = page_orders(conn, (0,0), 2)
          second = page_orders(conn, first[-1], 2)
          assert first + second == [(10,1),(10,2),(10,3),(11,4)]
          assert page_orders(conn, second[-1], 2) == []
          must_raise(ValueError, lambda: page_orders(conn, (0,0), 0))
          conn.close()
          ''', ["同秒3条记录跨页不丢失", "合并两页无重复", "末页之后为空"],
          ["为什么ORDER BY created_at仍不足以稳定翻页？", "排序字段允许修改时，这个游标方案还有什么限制？"]),
    _case("safe_logging", "故障排查保留订单号，日志不复制整份请求", "可观测性与脱敏", ["日志", "脱敏", "token", "手机号", "日志注入"],
          "【教学情景】业务排障需要订单号和状态，但请求中同时有令牌、完整手机号和可控换行。",
          "只记录允许字段；手机号示例掩码；清理事件文本换行；不记录令牌。",
          "直接格式化整个请求会让认证信息与个人信息进入日志，也让换行伪造日志边界。",
          "示例输出结构化字典；真实系统还需日志访问控制、留存政策和完整输入编码策略。",
          "OWASP Logging Cheat Sheet", "https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html",
          "日志应避免敏感数据，并对不可信事件数据进行适当清理。",
          '''
          def safe_event(payload):
              return dict(payload)
          ''', '''
          def safe_event(payload):
              phone = str(payload.get("phone", ""))
              masked = phone[:3] + "****" + phone[-4:] if len(phone)==11 and phone.isdigit() else "***"
              clean = lambda value: str(value).replace("\\r", " ").replace("\\n", " ")[:120]
              return {"order_id":clean(payload.get("order_id", "")), "status":clean(payload.get("status", "")), "phone":masked}
          ''', '''
          payload = {"order_id":"demo-1", "phone":"13800001234", "token":"demo-secret", "status":"failed\\nforged"}
          result = safe_event(payload)
          assert result["phone"] == "138****1234"
          assert "token" not in result and "demo-secret" not in str(result)
          assert "\\n" not in result["status"]
          assert payload["phone"] == "13800001234"
          ''', ["保留订单号和错误状态", "完整手机号与令牌不输出", "状态中的换行被清理"],
          ["只在前端隐藏手机号能否保护日志？", "哪些字段足够定位问题而无需复制整份请求？"]),
    _case("timeout", "外部接口超时：记录待确认，避免误报成功", "外部依赖与状态", ["超时", "timeout", "待确认", "状态"],
          "【教学情景】查询外部配送状态时网络超时，页面不能把未知状态显示为已送达。",
          "请求设显式超时；超时返回待确认，不推断远端成功或失败。",
          "无限等待占用资源，捕获超时后默认成功又会形成错误业务状态。",
          "这里使用可注入客户端模拟超时；Requests timeout不是完整请求的绝对总时限，生产需另设整体预算。",
          "Requests Quickstart: Timeouts", "https://docs.python-requests.org/en/latest/user/quickstart/#timeouts",
          "生产请求应明确设置超时，超时异常应由调用方处理。",
          '''
          def delivery_status(get, url):
              try:
                  return get(url)
              except TimeoutError:
                  return {"status":"delivered"}
          ''', '''
          def delivery_status(get, url):
              try:
                  return get(url, timeout=2.0)
              except TimeoutError:
                  return {"status":"pending_confirmation"}
          ''', '''
          calls = []
          def slow(url, **kwargs):
              calls.append(kwargs)
              raise TimeoutError()
          assert delivery_status(slow, "https://example.invalid/status") == {"status":"pending_confirmation"}
          assert calls == [{"timeout":2.0}]
          assert delivery_status(lambda url, **kw: {"status":"in_transit"}, "demo") == {"status":"in_transit"}
          ''', ["超时→待确认", "客户端收到显式2秒参数", "正常查询保留真实状态"],
          ["网络超时能否证明远端业务失败？", "为什么不能用默认成功掩盖外部查询失败？"]),
    _case("retry", "短暂故障重试：限次数、退避，并保留永久错误", "服务可靠性", ["重试", "退避", "抖动", "retry"],
          "【教学情景】只读状态查询偶发超时；不能无限立即重试，也不能吞掉身份校验错误。",
          "仅对TimeoutError重试，最多3次；等待随次数增加并添加注入的抖动，非临时错误直接抛出。",
          "无限重试会放大故障流量；把所有异常都重试可能让非法请求持续冲击服务。",
          "示例针对幂等只读调用；有副作用的写操作必须先建立幂等与总耗时预算。",
          "AWS Builders' Library: timeouts, retries and backoff", "https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/",
          "有界重试、退避与抖动用于降低临时故障被放大的风险。",
          '''
          def fetch(call, sleep, jitter):
              return call()
          ''', '''
          def fetch(call, sleep, jitter):
              for attempt in range(3):
                  try:
                      return call()
                  except TimeoutError:
                      if attempt == 2:
                          raise
                      sleep(min(1.0, 0.1 * 2**attempt) + jitter())
          ''', '''
          count, waits = [0], []
          def transient():
              count[0] += 1
              if count[0] < 3:
                  raise TimeoutError()
              return "ok"
          assert fetch(transient, waits.append, lambda:0.01) == "ok"
          assert count[0] == 3 and len(waits)==2 and waits[1] > waits[0]
          count[0] = 0
          def always_timeout():
              count[0] += 1
              raise TimeoutError()
          must_raise(TimeoutError, lambda: fetch(always_timeout, waits.append, lambda:0))
          assert count[0] == 3
          must_raise(ValueError, lambda: fetch(lambda: (_ for _ in ()).throw(ValueError()), waits.append, lambda:0))
          ''', ["两次短暂超时后第三次成功", "持续失败最多3次", "永久错误不重试"],
          ["重试次数越多一定越可靠吗？", "只读查询的重试策略能直接套在扣款请求上吗？"]),
    _case("cache_version", "规范更新仍读旧缓存：把租户与版本纳入缓存键", "知识版本与缓存", ["缓存", "版本", "租户", "规范更新", "cache"],
          "【教学情景】不同团队有不同退款策略；团队A升级V2后，助理还读取V1缓存。",
          "缓存键必须包含租户及被查询的不可变规则版本；先从可信来源解析当前版本。",
          "只按规则名缓存会混淆团队和版本，造成跨团队内容串用或旧规则继续生效。",
          "仅演示单进程键设计；还需容量、失效、权限与版本指针更新策略，不是分布式缓存完整实现。",
          "Python functools.lru_cache", "https://docs.python.org/3/library/functools.html#functools.lru_cache",
          "缓存结果由调用参数区分，更新和失效策略需由应用设计。",
          '''
          def get_rule(cache, tenant, version, load):
              key = "refund"
              if key not in cache:
                  cache[key] = load(tenant, version)
              return cache[key]
          ''', '''
          def get_rule(cache, tenant, version, load):
              key = (tenant, "refund", version)
              if key not in cache:
                  cache[key] = load(tenant, version)
              return cache[key]
          ''', '''
          cache, calls = {}, []
          def load(tenant, version):
              calls.append((tenant, version))
              return tenant + ":" + version
          assert get_rule(cache,"A","v1",load) == "A:v1"
          assert get_rule(cache,"A","v2",load) == "A:v2"
          assert get_rule(cache,"B","v1",load) == "B:v1"
          assert get_rule(cache,"A","v2",load) == "A:v2"
          assert len(calls)==3
          ''', ["A升级V2得到新规则", "B不复用A的缓存", "同租户同版本重复查询命中缓存"],
          ["旧规范为什么在缓存命中后继续出现？", "如何证明新版本生效且没有混入其他团队内容？"]),
    _case("timezone", "跨时区截止时间：按明确时区比较同一时刻", "时间与业务边界", ["时区", "截止", "过期", "UTC", "datetime"],
          "【教学情景】任务在北京时间18点截止，系统收到10点UTC的提交，必须识别这是同一时刻。",
          "只接收带时区的datetime，统一转UTC比较；本教学工单规定到达截止时刻即过期。",
          "去掉时区后比较钟面数字会把同一时刻误判为提前8小时。",
          "截止点是否包含由工单决定；naive时间拒绝处理，不能猜测用户所在地。",
          "Python datetime: aware and naive objects", "https://docs.python.org/3/library/datetime.html#aware-and-naive-objects",
          "带时区时间可定位具体时刻，缺少时区的时间需要应用额外约定。",
          '''
          def expired(now, deadline):
              return now.replace(tzinfo=None) >= deadline.replace(tzinfo=None)
          ''', '''
          from datetime import timezone
          def expired(now, deadline):
              if any(x.tzinfo is None or x.utcoffset() is None for x in (now,deadline)):
                  raise ValueError("timezone required")
              return now.astimezone(timezone.utc) >= deadline.astimezone(timezone.utc)
          ''', '''
          from datetime import datetime, timezone, timedelta
          end = datetime(2026,12,5,18,tzinfo=timezone(timedelta(hours=8)))
          assert expired(datetime(2026,12,5,10,tzinfo=timezone.utc),end)
          assert not expired(datetime(2026,12,5,9,59,59,tzinfo=timezone.utc),end)
          assert expired(datetime(2026,12,5,10,0,1,tzinfo=timezone.utc),end)
          must_raise(ValueError, lambda: expired(datetime(2026,12,5,10),end))
          ''', ["UTC10点=北京时间18点，已截止", "提前1秒未截止", "拒绝无时区时间"],
          ["为什么两个不同的钟面时间可能是同一时刻？", "截止边界包含还是不包含，应该由谁决定？"]),
    _case("sort_allowlist", "报表动态排序：参数化值与白名单标识符各司其职", "查询契约与安全", ["排序", "白名单", "SQL", "动态列", "sort"],
          "【教学情景】客户增加订单报表排序，允许按金额或ID排序；用户输入不能成为任意SQL片段。",
          "只允许预定义排序列和asc/desc；用户筛选值仍用绑定参数传递。",
          "动态列名通常不能用值占位符替代；直接拼入用户排序字符串会把SQL结构交给用户。",
          "只覆盖两列排序示例，生产查询仍需用户隔离、分页、索引与授权。",
          "OWASP SQL Injection Prevention Cheat Sheet", "https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html",
          "绑定参数适合值；不可绑定的表列或排序结构需要严格允许列表。",
          '''
          def query_sorted(conn, field, direction):
              return conn.execute(f"SELECT id,amount FROM orders ORDER BY {field} {direction}").fetchall()
          ''', '''
          def query_sorted(conn, field, direction):
              columns = {"id":"id", "amount":"amount"}
              directions = {"asc":"ASC", "desc":"DESC"}
              if field not in columns or direction not in directions:
                  raise ValueError("unsupported sort")
              sql = "SELECT id,amount FROM orders ORDER BY " + columns[field] + " " + directions[direction] + ",id ASC"
              return conn.execute(sql).fetchall()
          ''', '''
          import sqlite3
          conn = sqlite3.connect(":memory:")
          conn.executescript("CREATE TABLE orders(id INTEGER,amount INTEGER); INSERT INTO orders VALUES(1,200),(2,100);")
          assert query_sorted(conn,"amount","asc") == [(2,100),(1,200)]
          assert query_sorted(conn,"amount","desc") == [(1,200),(2,100)]
          must_raise(ValueError, lambda: query_sorted(conn,"amount DESC --","asc"))
          must_raise(ValueError, lambda: query_sorted(conn,"amount","desc; DROP TABLE orders"))
          assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 2
          conn.close()
          ''', ["两种合法排序结果正确", "列名和方向载荷拒绝", "拒绝后原表保留"],
          ["为什么ORDER BY ?不能直接解决任意动态列名？", "怎么区分SQL结构白名单和用户值参数化？"]),
    _case("restore_drill", "GitLab复盘启发：有备份任务不等于能恢复业务数据", "数据库备份与恢复演练", ["备份", "恢复", "GitLab", "backup"],
          "【公开复盘启发的教学情景】GitLab公开了2017年数据库事故和恢复环节的问题；本例改编为实训记录备份，要求恢复后核对业务行。",
          "从已提交的源数据库生成独立快照，打开副本后核对结构和实际记录；只创建空表不能算备份成功。",
          "仅检查备份文件或空库完整性，不能证明交付记录真的被保存；必须实际读取副本核对关键内容。",
          "本例是SQLite内存快照教学验证，非GitLab生产实现；需另加持久目标、外部副本、保留周期和定期恢复演练。",
          "GitLab: Postmortem of database outage of January 31", "https://about.gitlab.com/blog/postmortem-of-database-outage-of-january-31/",
          "该公开复盘记录了数据库事故及备份恢复问题，启发我们验证恢复能力，而非只看备份任务存在。",
          '''
          import sqlite3
          def make_backup(source):
              backup = sqlite3.connect(":memory:")
              backup.execute("CREATE TABLE events(id INTEGER PRIMARY KEY,note TEXT)")
              return backup
          ''', '''
          import sqlite3
          def make_backup(source):
              backup = sqlite3.connect(":memory:")
              try:
                  source.backup(backup)
                  if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                      raise ValueError("backup integrity failed")
                  return backup
              except Exception:
                  backup.close()
                  raise
          ''', '''
          import sqlite3
          source = sqlite3.connect(":memory:")
          source.execute("CREATE TABLE events(id INTEGER PRIMARY KEY,note TEXT)")
          source.execute("INSERT INTO events VALUES(1,'approved demo')")
          source.commit()
          backup = make_backup(source)
          assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
          assert backup.execute("SELECT * FROM events").fetchall() == [(1,"approved demo")]
          source.execute("INSERT INTO events VALUES(2,'later')")
          source.commit()
          assert backup.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
          backup.close()
          source.close()
          ''', ["副本含原有审核记录", "副本完整性检查通过", "备份后新写入不改变旧快照"],
          ["为什么空备份文件也可能通过形式检查？", "你怎样证明备份能恢复任务、提交与审核的关联？"]),
    _case("regex_budget", "Cloudflare复盘启发：校验规则也要有输入与复杂度边界", "规则发布与性能回归", ["正则", "Cloudflare", "复杂度", "regex"],
          "【公开复盘启发的教学情景】Cloudflare公开复盘了2019年7月2日与正则回溯相关的故障；本例简化为校验最多64个a字符的教学规则。",
          "本示例业务仅允许1至64个a字符；先限制输入规模，再使用无嵌套量词的简单匹配。",
          "不必要的嵌套重复增加回溯风险；只测试几个正常字符串无法证明规则面对不匹配输入仍有稳定成本。",
          "并非事故原始正则或生产修复；示例不进行灾难回溯耗时跑分，复杂规则还需性能预算、灰度与可回滚发布。",
          "Cloudflare: Details of the outage on July 2, 2019", "https://blog.cloudflare.com/details-of-the-cloudflare-outage-on-july-2-2019/",
          "复盘指出规则中的正则回溯与CPU耗尽有关；规则更新也需性能与发布防护。",
          '''
          import re
          def valid_code(text):
              return re.fullmatch(r"(a+)+", text) is not None
          ''', '''
          import re
          def valid_code(text):
              if not isinstance(text, str) or len(text) > 64:
                  raise ValueError("invalid input size")
              return re.fullmatch(r"a+", text) is not None
          ''', '''
          assert valid_code("a") and valid_code("a"*64)
          assert not valid_code("") and not valid_code("aa!")
          must_raise(ValueError, lambda: valid_code("a"*65))
          must_raise(ValueError, lambda: valid_code(None))
          ''', ["合法长度1与64均通过", "非匹配输入拒绝", "超长输入先拒绝且不进入正则"],
          ["为什么输入很短时测试通过不代表规则可安全上线？", "规则变更时除正确率外还要验收什么？"]),
]

KNOWLEDGE_CASES.append(GROUPBUY_V1_BASELINE)
CASE_BY_ID = {item["id"]: item for item in KNOWLEDGE_CASES}


def decision_content(record):
    """Keep historical baselines distinct from current replacement instructions."""
    case = CASE_BY_ID.get(record["id"], {})
    if case.get("origin") == "scenario_baseline":
        return f"V1原需求与版本边界：{record['why_abandoned']}\nV1基线实现（非V2现行标准）：\n{record['replacement_code']}"
    return f"弃用原因：{record['why_abandoned']}\n现行替代写法：\n{record['replacement_code']}"


def teaching_metadata(case):
    """Public metadata contains examples, never credentials or learner records."""
    result = {"origin": case["origin"], "catalog_version": CATALOG_VERSION,
            "scenario": case["scenario"], "business_rule": case["rule"],
            "applicability": case["scope"], "sources": case["sources"],
            "validation_examples": case["examples"], "discussion_questions": case["questions"],
            "validation_scope": "项目自编教学代码通过仓库回归用例；未声称真实生产验证或主管签批。"}
    if case["origin"] == "scenario_baseline":
        result.update(baseline_version=case["baseline_version"], historical_baseline=True,
                      validation_code=case["validation_code"],
                      comparison_scope="匹配社区团购业务、build_quote的两个金额参数及V2配送约定时，作为发布前比较候选；V1历史始终保留。")
    return result


def seed_knowledge_cases(conn, now):
    """Insert missing teaching records on both new and pre-existing databases."""
    import json
    for case in KNOWLEDGE_CASES:
        key = case["topic"]
        episode_id, sop_id, ref = f"ep_{key}", f"sop_{key}", f"TEACH:{key}@v1.0"
        baseline = case["origin"] == "scenario_baseline"
        if baseline:
            ref = "BASELINE:groupbuy_quote@v1.0"
        why = case["scenario"] + ("\n版本演进依据：" if baseline else "\n弃用原因：") + case["why"] + "\n适用边界：" + case["scope"]
        steps = ["1. 确认本工单业务约定：" + case["rule"],
                 ("2. 核对V1到V2的需求差异：" if baseline else "2. 对照旧写法定位原因：") + case["why"],
                 "3. 对照示例实现，逐步解释关键判断与计算，不直接替代本人交付。",
                 "4. 运行本案例验证场景：" + "；".join(case["examples"]),
                 "5. 复用前核对适用边界并重新验证：" + case["scope"]]
        conn.execute("INSERT OR IGNORE INTO memory_episodes "
                     "(id,event_type,topic,actor,rule_code,incident_ref,why_abandoned,bad_code_snippet,good_code_snippet,consolidated_to,access_role,created_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,'all',?)",
                     (episode_id,"scenario_baseline" if baseline else "teaching_case",key,
                      "原创工单V1教学基线" if baseline else "公开资料教学改编",
                      ref,episode_id,why,case["before"],case["after"],case["id"],now))
        conn.execute("INSERT OR IGNORE INTO procedural_sops (id,title,domain,steps_json,source_refs_json,access_role,created_at) "
                     "VALUES (?,?,?,?,?,'all',?)", (sop_id,case["title"]+" · 教学SOP",case["domain"],json.dumps(steps,ensure_ascii=False),
                     json.dumps([episode_id]+[s["url"] for s in case["sources"]]),now))
        conn.execute("INSERT OR IGNORE INTO decision_evolutions "
                     "(id,topic,title,code_symbol,deprecated_pattern_desc,deprecated_code,replacement_code,why_abandoned,incident_ref,norm_citation,linked_sop_id,helped_intern_count,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?)", (case["id"],key,case["title"],case["code_symbol"],case["why"],case["before"],case["after"],why,episode_id,ref,sop_id,now))
        edges = [(case["title"],"teaching_case","来自教学情景",episode_id,"episode"),
                 (episode_id,"episode","形成操作步骤",sop_id,"sop"),
                 (case["title"],"teaching_case","参考工程原理",case["sources"][0]["url"],"reference"),
                 (case["code_symbol"],"code_symbol","演示业务规则",case["title"],"teaching_case")]
        for index,(source,stype,relation,target,ttype) in enumerate(edges):
            conn.execute("INSERT OR IGNORE INTO memory_relations (id,source_entity,source_type,relation,target_entity,target_type,source_ref,access_role,created_at) "
                         "VALUES (?,?,?,?,?,?,?,'all',?)", (f"rel_{key}_{index}",source,stype,relation,target,ttype,episode_id,now))
