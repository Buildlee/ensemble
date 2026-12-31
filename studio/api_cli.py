"""OpenAI-compatible JSONL adapter for Ensemble (reuses CliAdapter contract).

Reads prompt from stdin, loads API key from the OS keyring (never from CLI args
or env vars), keeps per-session history inside the isolated member workdir, and
emits a single JSONL result line matching studio/hermes_cli.py.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import uuid

# When launched with `python -I`, ensure the app root is importable.
APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from studio.api_providers import (
    chat_endpoint,
    is_api_engine,
    key_for_request,
    load_providers,
    resolve_proxy_url,
)
from studio.model_catalog import valid_id

MAX_HISTORY_MESSAGES = 24
MAX_HISTORY_CHARS = 90_000
HISTORY_DIR = ".ensemble_api_history"


def _history_path(cwd, session_id):
    if not re.fullmatch(r"[a-f0-9]{32}", session_id):
        raise RuntimeError("会话编号无效")
    folder = cwd / HISTORY_DIR
    folder.mkdir(exist_ok=True)
    return folder / (session_id + ".json")


def _load_history(path):
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [m for m in data if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
    except (OSError, ValueError):
        pass
    return []


def _trim_history(messages):
    if len(messages) <= MAX_HISTORY_MESSAGES:
        total = sum(len(m["content"]) for m in messages)
        if total <= MAX_HISTORY_CHARS:
            return messages
    kept = list(messages[-MAX_HISTORY_MESSAGES:])
    while len(kept) > 2 and sum(len(m["content"]) for m in kept) > MAX_HISTORY_CHARS:
        kept.pop(0)
    return kept


def _save_history(path, messages):
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(messages, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _extract_error(response):
    code = response.status_code
    message = ""
    try:
        body = response.json()
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            message = str(err.get("message") or err.get("type") or "")
        elif isinstance(err, str):
            message = err
    except Exception:
        message = ""
    message = (message.strip().splitlines() or [""])[0][:180]
    if code in (401, 403):
        return f"HTTP {code}: API Key 无效或无权访问该模型"
    if code == 429:
        return f"HTTP {code}: 服务限流或额度不足"
    if code == 404:
        return f"HTTP {code}: 端点或模型不存在，请核对 Base URL 与模型 ID"
    return f"HTTP {code}" + (f": {message}" if message else ": 服务请求失败")


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--resume")
    opts = parser.parse_args()

    if not is_api_engine(opts.provider):
        raise RuntimeError("API 服务商编号无效")
    if not valid_id(opts.model):
        raise RuntimeError("模型 ID 无效")

    data_root = os.environ.get("ENSEMBLE_DATA_DIR", "").strip()
    if not data_root:
        raise RuntimeError("缺少工作台数据目录配置")
    work_root = os.environ.get("STUDIO_WORK", "").strip()
    cwd = Path.cwd().resolve()
    if not work_root or cwd.parent != Path(work_root).resolve() or not re.fullmatch(r"[a-f0-9]{32}", cwd.name):
        raise RuntimeError("API 成员工作目录无效")

    providers = load_providers(data_root, include_key_status=False)
    spec = providers.get(opts.provider)
    if not spec:
        raise RuntimeError("未找到对应的 API 服务商配置")
    api_key = key_for_request(opts.provider, spec["baseUrl"])

    prompt = sys.stdin.buffer.read().decode("utf-8")
    if not prompt.strip():
        raise RuntimeError("输入内容为空")

    if opts.resume:
        session_id = opts.resume
        hpath = _history_path(cwd, session_id)
        if not hpath.is_file():
            raise RuntimeError("原 API 会话记录不存在，未创建新会话")
        history = _load_history(hpath)
    else:
        session_id = uuid.uuid4().hex
        hpath = _history_path(cwd, session_id)
        history = []

    messages = _trim_history(history + [{"role": "user", "content": prompt}])
    payload = {
        "model": opts.model,
        "messages": messages,
        "stream": False,
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    import httpx2
    proxy_url = resolve_proxy_url(data_root)
    endpoint = chat_endpoint(spec["baseUrl"])
    with httpx2.Client(proxy=proxy_url, timeout=180.0, trust_env=False) as client:
        response = client.post(endpoint, headers=headers, json=payload)

    if response.status_code >= 400:
        raise RuntimeError(_extract_error(response))

    try:
        doc = response.json()
    except ValueError as exc:
        raise RuntimeError("API 返回内容不是合法 JSON") from exc

    choices = doc.get("choices") if isinstance(doc, dict) else None
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("API 未返回有效回答")
    msg = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("API 返回内容为空")

    text = content.strip()
    # Strip optional ```json fences emitted by general chat models.
    fenced = re.fullmatch(r"```(?:json)?\s*\r?\n([\s\S]*?)\r?\n```", text, re.I)
    if fenced and fenced.group(1).strip().startswith("{"):
        text = fenced.group(1).strip()

    observed = doc.get("model") if isinstance(doc, dict) and isinstance(doc.get("model"), str) else opts.model
    usage_raw = doc.get("usage") if isinstance(doc, dict) and isinstance(doc.get("usage"), dict) else {}
    usage = {
        "input_tokens": int(usage_raw.get("prompt_tokens") or 0),
        "output_tokens": int(usage_raw.get("completion_tokens") or 0),
    }

    _save_history(hpath, _trim_history(messages + [{"role": "assistant", "content": text}]))
    # Echo the requested model if provider returns a dated snapshot alias (e.g. gpt-4o-2024-08-06).
    return {
        "type": "result",
        "model": opts.model,
        "observed_snapshot": observed if observed != opts.model else "",
        "session_id": session_id,
        "result": text,
        "usage": usage,
    }


if __name__ == "__main__":
    try:
        print(json.dumps(run(), ensure_ascii=False), flush=True)
    except Exception as exc:
        detail = str(exc).strip().splitlines()[0][:240] if isinstance(exc, RuntimeError) else type(exc).__name__
        print(json.dumps({"type": "error", "error": detail}, ensure_ascii=False), flush=True)
        sys.exit(1)
