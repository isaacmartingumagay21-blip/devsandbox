"""Heterogeneous DeepSeek token router with Prefix Caching accounting, budget cap, and offline fallback."""

import json
import re
import time
from typing import Any, Callable, Dict, List, Optional

from openai import OpenAI

from app.config import (
    DEEPSEEK_BASE_URL,
    PEOPLE_TOKEN_BASE_URL,
    calculate_token_cost_cny,
    get_api_key,
    has_live_api_key,
)
from app.database import db_session, new_id, utc_now_iso


def _get_client() -> Optional[OpenAI]:
    if not has_live_api_key():
        return None
    base_url = PEOPLE_TOKEN_BASE_URL or DEEPSEEK_BASE_URL
    return OpenAI(api_key=get_api_key(), base_url=base_url, timeout=60.0, max_retries=0)


def record_token_ledger(
    session_id: str,
    agent_name: str,
    model: str,
    prompt_tokens: int,
    cache_hit_tokens: int,
    cache_miss_tokens: int,
    completion_tokens: int,
    cost_cny: float,
    latency_ms: int,
    saved_by_gate_tokens: int = 0,
    execution_type: Optional[str] = None,
    execution_status: str = "completed",
    usage_known: bool = True,
) -> None:
    execution_type = execution_type or ("local_check" if model == "local-ast-gate" else "model_api")
    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO token_ledger
            (id, session_id, agent_name, model, prompt_tokens, cache_hit_tokens, cache_miss_tokens,
             completion_tokens, cost_cny, latency_ms, saved_by_gate_tokens, created_at,execution_type,execution_status,usage_known)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_id("tok"),
                session_id,
                agent_name,
                model,
                prompt_tokens,
                cache_hit_tokens,
                cache_miss_tokens,
                completion_tokens,
                cost_cny,
                latency_ms,
                saved_by_gate_tokens,
                utc_now_iso(), execution_type, execution_status, int(usage_known),
            ),
        )
        total_delta = prompt_tokens + completion_tokens
        conn.execute(
            """
            UPDATE sessions
            SET total_tokens = total_tokens + ?,
                cache_hit_tokens = cache_hit_tokens + ?,
                saved_gate_tokens = saved_gate_tokens + ?,
                total_cost_cny = ROUND(total_cost_cny + ?, 6),
                updated_at = ?
            WHERE id = ?
            """,
            (total_delta, cache_hit_tokens, saved_by_gate_tokens, cost_cny, utc_now_iso(), session_id),
        )


def get_session_telemetry(session_id: str) -> Dict:
    with db_session() as conn:
        sess = conn.execute(
            "SELECT total_tokens, cache_hit_tokens, saved_gate_tokens, total_cost_cny FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        rows = conn.execute(
            "SELECT agent_name, model, prompt_tokens, cache_hit_tokens, cache_miss_tokens, completion_tokens, cost_cny, latency_ms, execution_type,execution_status,usage_known "
            "FROM token_ledger WHERE session_id = ? ORDER BY created_at DESC LIMIT 10",
            (session_id,),
        ).fetchall()

    total_prompt = sum(r["prompt_tokens"] for r in rows)
    # Query full sum across session for accurate cumulative cache hit rate
    with db_session() as conn:
        agg = conn.execute(
            "SELECT COALESCE(SUM(prompt_tokens), 0) AS p_sum, COALESCE(SUM(cache_hit_tokens), 0) AS h_sum "
            "FROM token_ledger WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    p_sum = agg["p_sum"] or 0
    h_sum = agg["h_sum"] or 0
    cum_hit_rate = round(h_sum / p_sum, 4) if p_sum > 0 else 0.0

    latest = dict(rows[0]) if rows else None
    return {
        "total_tokens": sess["total_tokens"] if sess else 0,
        "cache_hit_tokens": sess["cache_hit_tokens"] if sess else 0,
        "saved_gate_tokens": sess["saved_gate_tokens"] if sess else 0,
        "total_cost_cny": round(float(sess["total_cost_cny"]), 6) if sess else 0.0,
        "cumulative_cache_hit_rate": cum_hit_rate,
        "latest_call": latest,
        "recent_ledger": [dict(r) for r in rows],
    }


def _check_budget_ok(session_id: str, budget_cny: float) -> bool:
    with db_session() as conn:
        row = conn.execute("SELECT total_cost_cny FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            return True
        return float(row["total_cost_cny"]) < budget_cny


def call_chat_json(
    static_prefix: str,
    user_prompt: str,
    agent_name: str,
    session_id: str,
    budget_cny: float = 1.0,
    temperature: float = 0.2,
) -> Dict[str, Any]:
    """Call deepseek-chat in JSON mode with static Prefix Caching and ledger accounting."""
    if not _check_budget_ok(session_id, budget_cny):
        return {
            "ok": False,
            "budget_exceeded": True,
            "offline_fallback": True,
            "data": None,
            "error": f"已触及单次实训词元预算上限 ¥{budget_cny:.2f}，触发预算熔断。",
        }

    client = _get_client()
    if client is None:
        return {"ok": False, "budget_exceeded": False, "offline_fallback": True, "data": None, "error": "NO_API_KEY"}

    t0 = time.perf_counter()
    response_received = False
    try:
        resp = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": static_prefix},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=temperature,
        )
        response_received = True
        latency_ms = int((time.perf_counter() - t0) * 1000)
        usage = resp.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        hit_tok = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
        miss_tok = int(getattr(usage, "prompt_cache_miss_tokens", max(0, p_tok - hit_tok)) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = calculate_token_cost_cny("deepseek-chat", hit_tok, miss_tok, c_tok)
        record_token_ledger(
            session_id=session_id,
            agent_name=agent_name,
            model="deepseek-chat",
            prompt_tokens=p_tok,
            cache_hit_tokens=hit_tok,
            cache_miss_tokens=miss_tok,
            completion_tokens=c_tok,
            cost_cny=cost,
            latency_ms=latency_ms,
            usage_known=usage is not None,
        )
        content = resp.choices[0].message.content or "{}"
        parsed = json.loads(content)
        return {
            "ok": True,
            "budget_exceeded": False,
            "offline_fallback": False,
            "data": parsed,
            "usage": {
                "model": "deepseek-chat",
                "prompt_tokens": p_tok,
                "cache_hit_tokens": hit_tok,
                "cache_miss_tokens": miss_tok,
                "completion_tokens": c_tok,
                "cost_cny": cost,
                "latency_ms": latency_ms,
            },
        }
    except Exception as exc:
        if not response_received:
            record_token_ledger(session_id, agent_name, "deepseek-chat", 0, 0, 0, 0, 0.0,
                                int((time.perf_counter()-t0)*1000), execution_status="error", usage_known=False)
        return {
            "ok": False,
            "budget_exceeded": False,
            "offline_fallback": True,
            "data": None,
            "error": str(exc),
        }


def call_reasoner(
    static_prefix: str,
    user_prompt: str,
    agent_name: str,
    session_id: str,
    budget_cny: float = 1.0,
) -> Dict[str, Any]:
    """Call deepseek-reasoner (max_tokens=4096) parsing reasoning_content and content."""
    if not _check_budget_ok(session_id, budget_cny):
        return {
            "ok": False,
            "budget_exceeded": True,
            "offline_fallback": True,
            "content": "",
            "reasoning_content": "",
            "error": f"已触及单次实训词元预算上限 ¥{budget_cny:.2f}，触发预算熔断。",
        }

    client = _get_client()
    if client is None:
        return {
            "ok": False,
            "budget_exceeded": False,
            "offline_fallback": True,
            "content": "",
            "reasoning_content": "",
            "error": "NO_API_KEY",
        }

    t0 = time.perf_counter()
    response_received = False
    try:
        resp = client.chat.completions.create(
            model="deepseek-reasoner",
            messages=[
                {"role": "system", "content": static_prefix},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=4096,
        )
        response_received = True
        latency_ms = int((time.perf_counter() - t0) * 1000)
        usage = resp.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        hit_tok = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
        miss_tok = int(getattr(usage, "prompt_cache_miss_tokens", max(0, p_tok - hit_tok)) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cost = calculate_token_cost_cny("deepseek-reasoner", hit_tok, miss_tok, c_tok)
        record_token_ledger(
            session_id=session_id,
            agent_name=agent_name,
            model="deepseek-reasoner",
            prompt_tokens=p_tok,
            cache_hit_tokens=hit_tok,
            cache_miss_tokens=miss_tok,
            completion_tokens=c_tok,
            cost_cny=cost,
            latency_ms=latency_ms,
            usage_known=usage is not None,
        )
        msg = resp.choices[0].message
        return {
            "ok": True,
            "budget_exceeded": False,
            "offline_fallback": False,
            "content": msg.content or "",
            "reasoning_content": getattr(msg, "reasoning_content", "") or "",
            "usage": {
                "model": "deepseek-reasoner",
                "prompt_tokens": p_tok,
                "cache_hit_tokens": hit_tok,
                "cache_miss_tokens": miss_tok,
                "completion_tokens": c_tok,
                "cost_cny": cost,
                "latency_ms": latency_ms,
            },
        }
    except Exception as exc:
        if not response_received:
            record_token_ledger(session_id, agent_name, "deepseek-reasoner", 0, 0, 0, 0, 0.0,
                                int((time.perf_counter()-t0)*1000), execution_status="error", usage_known=False)
        return {
            "ok": False,
            "budget_exceeded": False,
            "offline_fallback": True,
            "content": "",
            "reasoning_content": "",
            "error": str(exc),
        }


def _parse_json_loose(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


def call_agent_with_tools(
    static_prefix: str,
    user_prompt: str,
    tools: List[Dict[str, Any]],
    tool_handlers: Dict[str, Callable[..., Any]],
    agent_name: str,
    session_id: str,
    budget_cny: float = 1.0,
    max_steps: int = 3,
) -> Dict[str, Any]:
    """Run a permission-isolated ReAct Function Calling loop on deepseek-chat."""
    if not _check_budget_ok(session_id, budget_cny):
        return {
            "ok": False,
            "budget_exceeded": True,
            "offline_fallback": True,
            "data": None,
            "tools_called": [],
            "latency_ms": 0,
            "error": f"已触及单次实训词元预算上限 ¥{budget_cny:.2f}",
        }

    client = _get_client()
    if client is None:
        return {
            "ok": False,
            "budget_exceeded": False,
            "offline_fallback": True,
            "data": None,
            "tools_called": [],
            "latency_ms": 0,
            "error": "NO_API_KEY",
        }

    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": static_prefix},
        {"role": "user", "content": user_prompt},
    ]
    tools_called: List[Dict[str, Any]] = []
    total_prompt = total_hit = total_miss = total_comp = 0
    total_cost = 0.0
    t0 = time.perf_counter()

    request_pending = False
    try:
        final_content = ""
        for step in range(max_steps):
            use_tools = tools if step < max_steps - 1 else None
            kwargs: Dict[str, Any] = {
                "model": "deepseek-chat",
                "messages": messages,
                "temperature": 0.1,
            }
            if use_tools:
                kwargs["tools"] = use_tools
                kwargs["tool_choice"] = "auto"
            else:
                kwargs["response_format"] = {"type": "json_object"}

            request_pending = True
            resp = client.chat.completions.create(**kwargs)
            request_pending = False
            usage = resp.usage
            p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
            hit_tok = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
            miss_tok = int(getattr(usage, "prompt_cache_miss_tokens", max(0, p_tok - hit_tok)) or 0)
            c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
            total_prompt += p_tok
            total_hit += hit_tok
            total_miss += miss_tok
            total_comp += c_tok
            total_cost += calculate_token_cost_cny("deepseek-chat", hit_tok, miss_tok, c_tok)
            record_token_ledger(session_id, f"{agent_name} · 第{step+1}轮", "deepseek-chat",
                                p_tok, hit_tok, miss_tok, c_tok,
                                calculate_token_cost_cny("deepseek-chat", hit_tok, miss_tok, c_tok),
                                int((time.perf_counter()-t0)*1000), usage_known=usage is not None)


            msg = resp.choices[0].message
            tool_calls = getattr(msg, "tool_calls", None) or []

            if not tool_calls:
                final_content = msg.content or "{}"
                break

            # Append assistant tool_calls message cleanly for OpenAI protocol
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments or "{}",
                            },
                        }
                        for tc in tool_calls
                    ],
                }
            )

            for tc in tool_calls:
                fn_name = tc.function.name
                try:
                    fn_args = json.loads(tc.function.arguments or "{}")
                    if not isinstance(fn_args, dict):
                        fn_args = {}
                except json.JSONDecodeError:
                    fn_args = {}

                handler = tool_handlers.get(fn_name)
                if handler is None:
                    result_obj = {"error": f"PERMISSION_DENIED: `{fn_name}` 不在当前智能体工具权限内"}
                else:
                    try:
                        result_obj = handler(**fn_args)
                    except TypeError:
                        result_obj = handler()
                    except Exception as exc:
                        result_obj = {"error": str(exc)}

                result_str = json.dumps(result_obj, ensure_ascii=False)
                preview = result_str[:120] + ("..." if len(result_str) > 120 else "")
                tools_called.append({"tool": fn_name, "args": fn_args, "summary": preview})

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_str,
                    }
                )

        latency_ms = int((time.perf_counter() - t0) * 1000)
        parsed = _parse_json_loose(final_content)
        return {
            "ok": True,
            "budget_exceeded": False,
            "offline_fallback": False,
            "data": parsed,
            "tools_called": tools_called,
            "latency_ms": latency_ms,
            "usage": {
                "model": "deepseek-chat",
                "prompt_tokens": total_prompt,
                "cache_hit_tokens": total_hit,
                "cache_miss_tokens": total_miss,
                "completion_tokens": total_comp,
                "cost_cny": round(total_cost, 6),
                "latency_ms": latency_ms,
            },
        }
    except Exception as exc:
        if request_pending:
            record_token_ledger(session_id, agent_name, "deepseek-chat", 0, 0, 0, 0, 0.0,
                                int((time.perf_counter()-t0)*1000), execution_status="error", usage_known=False)
        return {
            "ok": False,
            "budget_exceeded": False,
            "offline_fallback": True,
            "data": None,
            "tools_called": tools_called,
            "latency_ms": int((time.perf_counter() - t0) * 1000),
            "error": str(exc),
        }
