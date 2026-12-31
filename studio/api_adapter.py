"""In-process streaming OpenAI-compatible adapter for Ensemble.

Replaces per-turn Python subprocess cold starts with a resident httpx2.AsyncClient
connection pool, SSE streaming with per-chunk heartbeat tracking, bounded retries
with Retry-After backoff, tolerant top-level JSON extraction, optional jsonMode,
usage accounting, and opt-in OpenAI image_url multimodal input.
"""
import asyncio
import base64
import json
import os
from pathlib import Path
import random
import re
import time
import uuid

from agent_bridge.adapters.base import Adapter
from agent_bridge.models import ProcState, TurnResult

from .api_providers import (
    chat_endpoint,
    is_api_engine,
    key_for_request,
    load_providers,
    resolve_proxy_url,
)
from .model_catalog import valid_id

MAX_HISTORY_MESSAGES = 24
MAX_HISTORY_CHARS = 90_000
HISTORY_DIR = ".ensemble_api_history"
RETRYABLE_STATUS = frozenset({429, 502, 503, 504})
MAX_RETRIES = 3
MAX_RETRY_AFTER_SEC = 20.0
THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.I)


def strip_think_blocks(text):
    return THINK_BLOCK.sub("", text).strip()


def extract_json_text(raw):
    """Extract the first valid top-level JSON object from a model reply.

    Handles optional <think> blocks, fenced ```json code blocks, and brief
    prose before/after the JSON payload. Returns the stripped original text
    if no JSON object can be decoded (protocol validation reports the exact cause).
    """
    text = strip_think_blocks(raw or "")
    if not text:
        return ""
    if text.startswith("{"):
        try:
            obj, end = json.JSONDecoder().raw_decode(text)
            if isinstance(obj, dict) and not text[end:].strip():
                return text
        except ValueError:
            pass
    fenced = re.search(r"```(?:json)?\s*\r?\n([\s\S]*?)\r?\n```", text, re.I)
    if fenced:
        candidate = fenced.group(1).strip()
        if candidate.startswith("{"):
            try:
                obj, _ = json.JSONDecoder().raw_decode(candidate)
                if isinstance(obj, dict):
                    return candidate
            except ValueError:
                pass
    decoder = json.JSONDecoder()
    idx = text.find("{")
    while idx != -1:
        try:
            obj, end = decoder.raw_decode(text, idx)
            if isinstance(obj, dict):
                return text[idx:end].strip()
        except ValueError:
            pass
        idx = text.find("{", idx + 1)
    return text


def normalize_usage(raw):
    if not isinstance(raw, dict):
        return {}
    inp = raw.get("input_tokens")
    if inp is None:
        inp = raw.get("prompt_tokens")
    out = raw.get("output_tokens")
    if out is None:
        out = raw.get("completion_tokens")
    try:
        in_val = max(0, int(inp or 0))
        out_val = max(0, int(out or 0))
    except (TypeError, ValueError):
        return {}
    if not in_val and not out_val:
        return {}
    return {
        "input_tokens": in_val,
        "output_tokens": out_val,
        "total_tokens": in_val + out_val,
    }


def _retry_after_seconds(headers, attempt):
    raw = headers.get("retry-after") if headers else None
    if raw:
        try:
            return min(MAX_RETRY_AFTER_SEC, max(0.2, float(raw.strip())))
        except ValueError:
            pass
    base = min(MAX_RETRY_AFTER_SEC, 1.0 * (2 ** attempt))
    return base + random.uniform(0.0, 0.35)


def _format_http_error(status_code, raw_body=b""):
    message = ""
    try:
        doc = json.loads(raw_body.decode("utf-8", "replace")) if raw_body else {}
        err = doc.get("error") if isinstance(doc, dict) else None
        if isinstance(err, dict):
            message = str(err.get("message") or err.get("type") or "")
        elif isinstance(err, str):
            message = err
    except (ValueError, TypeError):
        message = ""
    message = (message.strip().splitlines() or [""])[0][:180]
    if status_code in (401, 403):
        return f"HTTP {status_code}: API Key 无效或无权访问该模型"
    if status_code == 429:
        return f"HTTP {status_code}: 服务限流或额度不足"
    if status_code == 404:
        return f"HTTP {status_code}: 端点或模型不存在，请核对 Base URL 与模型 ID"
    return f"HTTP {status_code}" + (f": {message}" if message else ": 服务请求失败")


def _history_path(cwd, session_id):
    if not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise RuntimeError("会话编号无效")
    folder = Path(cwd) / HISTORY_DIR
    folder.mkdir(parents=True, exist_ok=True)
    return folder / (session_id + ".json")


def _load_history(path):
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [
                m for m in data
                if isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), (str, list))
            ]
    except (OSError, ValueError):
        pass
    return []


def _message_chars(message):
    content = message.get("content")
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(part.get("text", "")) for part in content if isinstance(part, dict))
    return 0


def _trim_history(messages):
    kept = list(messages[-MAX_HISTORY_MESSAGES:])
    while len(kept) > 2 and sum(_message_chars(m) for m in kept) > MAX_HISTORY_CHARS:
        kept.pop(0)
    return kept


def _save_history(path, messages):
    # Keep persisted history text-only so base64 images never bloat disk or later turns.
    compact = []
    for m in _trim_history(messages):
        content = m.get("content")
        if isinstance(content, list):
            text_only = "\n".join(
                part.get("text", "") if part.get("type") == "text" else "[已附带图片]"
                for part in content if isinstance(part, dict)
            ).strip()
            compact.append({"role": m["role"], "content": text_only})
        else:
            compact.append({"role": m["role"], "content": content})
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(compact, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _build_user_content(prompt, batch):
    if not batch or not batch.get("pictures"):
        return prompt
    parts = [{"type": "text", "text": prompt}]
    for _, raw in batch["pictures"]:
        encoded = base64.b64encode(raw).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{encoded}"}})
    return parts


class ApiAdapter(Adapter):
    """In-process streaming adapter sharing one AsyncClient pool per proxy URL."""

    resident = False

    def __init__(self, agent, home, env_config=None):
        super().__init__(agent, home, env_config)
        self.data_root = Path(self.home).parent
        self.image_batches = {}
        self._clients = {}
        self._active_tasks = {}
        self.last_heartbeat = 0.0
        self.stream_chars = 0

    def _client_for(self, proxy_url):
        import httpx2
        key = proxy_url or ""
        client = self._clients.get(key)
        if client is None or client.is_closed:
            timeout = httpx2.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0)
            client = httpx2.AsyncClient(
                proxy=proxy_url,
                timeout=timeout,
                trust_env=False,
                limits=httpx2.Limits(max_connections=16, max_keepalive_connections=8),
            )
            self._clients[key] = client
        return client

    async def ensure_session(self, session):
        if not is_api_engine(session.agent):
            raise RuntimeError("API 服务商编号无效")
        if session.native_session_id:
            hpath = _history_path(session.cwd, session.native_session_id)
            if not hpath.is_file():
                raise RuntimeError("原 API 会话记录不存在，未创建新会话")
        else:
            session.native_session_id = uuid.uuid4().hex
        session.proc_state = ProcState.ready

    async def _post_stream_or_json(self, client, endpoint, headers, payload, state=None):
        import httpx2
        if state is None:
            state = {"chars": 0}
        self.stream_chars = 0
        self.last_heartbeat = time.monotonic()
        chunks = []
        usage = {}
        observed = payload.get("model") or ""
        async with client.stream("POST", endpoint, headers=headers, json=payload) as response:
            if response.status_code >= 400:
                body = await response.aread()
                raise _HttpError(response.status_code, response.headers, body)
            ctype = (response.headers.get("content-type") or "").lower()
            if "text/event-stream" not in ctype:
                body = await response.aread()
                try:
                    doc = json.loads(body.decode("utf-8", "replace"))
                except ValueError as exc:
                    raise RuntimeError("API 返回内容不是合法 JSON") from exc
                if isinstance(doc, dict):
                    observed = doc.get("model") if isinstance(doc.get("model"), str) else observed
                    usage = normalize_usage(doc.get("usage"))
                    choices = doc.get("choices") or []
                    msg = choices[0].get("message") if choices and isinstance(choices[0], dict) else {}
                    content = msg.get("content") if isinstance(msg, dict) else ""
                    if isinstance(content, list):
                        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
                    if isinstance(content, str):
                        chunks.append(content)
                return "".join(chunks), usage, observed

            async for line in response.aiter_lines():
                self.last_heartbeat = time.monotonic()
                if not line or line.startswith(":"):
                    continue
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    if data == "[DONE]":
                        break
                    continue
                try:
                    evt = json.loads(data)
                except ValueError:
                    continue
                if not isinstance(evt, dict):
                    continue
                if isinstance(evt.get("model"), str) and evt["model"]:
                    observed = evt["model"]
                if evt.get("usage"):
                    usage = normalize_usage(evt["usage"])
                choices = evt.get("choices")
                if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                    delta = choices[0].get("delta") or {}
                    part = delta.get("content") if isinstance(delta, dict) else None
                    if isinstance(part, str) and part:
                        chunks.append(part)
                        state["chars"] += len(part)
                        self.stream_chars += len(part)
                    elif isinstance(part, list):
                        for item in part:
                            if isinstance(item, dict) and isinstance(item.get("text"), str):
                                chunks.append(item["text"])
                                state["chars"] += len(item["text"])
                                self.stream_chars += len(item["text"])
        return "".join(chunks), usage, observed

    async def _invoke_with_retry(self, client, endpoint, headers, payload, spec):
        import httpx2
        current_payload = dict(payload)
        json_fallback_used = False
        stream_opt_fallback_used = False
        for attempt in range(MAX_RETRIES + 1):
            state = {"chars": 0}
            try:
                return await self._post_stream_or_json(client, endpoint, headers, current_payload, state)
            except _HttpError as exc:
                # Some compatible gateways reject response_format or stream_options; strip and retry once.
                if (exc.status_code == 400 and "response_format" in current_payload
                        and not json_fallback_used):
                    json_fallback_used = True
                    current_payload.pop("response_format", None)
                    continue
                if (exc.status_code == 400 and "stream_options" in current_payload
                        and not stream_opt_fallback_used):
                    stream_opt_fallback_used = True
                    current_payload.pop("stream_options", None)
                    continue
                if exc.status_code in RETRYABLE_STATUS and attempt < MAX_RETRIES and state["chars"] == 0:
                    await asyncio.sleep(_retry_after_seconds(exc.headers, attempt))
                    continue
                raise RuntimeError(_format_http_error(exc.status_code, exc.body)) from None
            except (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.ReadTimeout, httpx2.RemoteProtocolError):
                if attempt < MAX_RETRIES and state["chars"] == 0:
                    await asyncio.sleep(_retry_after_seconds({}, attempt))
                    continue
                raise RuntimeError("API 网络连接失败或响应超时，请检查网络和代理设置后重试") from None

    async def run_turn(self, session, task):
        await self.ensure_session(session)
        providers = load_providers(self.data_root, include_key_status=False)
        spec = providers.get(session.agent)
        if not spec:
            raise RuntimeError("未找到对应的 API 服务商配置")
        model = task.model or session.model or spec.get("defaultModel") or ""
        if not valid_id(model):
            raise RuntimeError("模型 ID 无效")
        api_key = key_for_request(session.agent, spec["baseUrl"])

        batch = self.image_batches.get(task.message)
        if batch:
            if session.agent != batch["agent"] or task.cwd != batch["cwd"]:
                raise ValueError("图片接收方与当前任务不匹配")
            if not spec.get("supportsImage"):
                raise ValueError("当前 API 服务商未启用图片输入，请在服务商设置中开启或更换识图成员")

        hpath = _history_path(session.cwd, session.native_session_id)
        history = _load_history(hpath)
        user_content = _build_user_content(task.message, batch)
        messages = _trim_history(history + [{"role": "user", "content": user_content}])
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if spec.get("jsonMode"):
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream, application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        proxy_url = resolve_proxy_url(self.data_root)
        client = self._client_for(proxy_url)
        endpoint = chat_endpoint(spec["baseUrl"])

        current = asyncio.current_task()
        self._active_tasks[session.session_id] = current
        session.proc_state = ProcState.busy
        try:
            raw_text, usage, observed = await self._invoke_with_retry(client, endpoint, headers, payload, spec)
            if batch:
                batch["sent"] = True
            cleaned = extract_json_text(raw_text)
            if not cleaned:
                raise RuntimeError("API 返回内容为空")
            _save_history(hpath, messages + [{"role": "assistant", "content": cleaned}])
            return TurnResult(
                text=cleaned,
                usage=usage,
                native_session_id=session.native_session_id,
                observed_model=model,
                stop_reason="end_turn",
            )
        finally:
            self._active_tasks.pop(session.session_id, None)
            session.proc_state = ProcState.idle_unloaded

    async def cancel(self, session):
        running = self._active_tasks.get(session.session_id)
        if running and not running.done():
            running.cancel()

    async def shutdown(self, session):
        await self.cancel(session)
        clients = list(self._clients.values())
        self._clients.clear()
        for client in clients:
            if not client.is_closed:
                await client.aclose()


class _HttpError(Exception):
    def __init__(self, status_code, headers, body):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code
        self.headers = headers
        self.body = body
