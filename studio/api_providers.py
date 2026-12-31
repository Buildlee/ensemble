"""Manage OpenAI-compatible API providers and proxy settings.

Secrets (API keys) are stored in the OS credential vault via keyring and never
written to JSON files, command lines, logs, or frontend state payloads.
"""
import json
import os
from pathlib import Path
import re
from urllib.parse import urlparse

from .common import LIVE, SECRET, linked, read, save, text, uid
from .model_catalog import valid_id

KEYRING_SERVICE = "Ensemble.API"
PROVIDER_ID = re.compile(r"api_[a-f0-9]{12}")
PROXY_MODES = ("system", "direct", "custom")


def is_api_engine(key):
    return isinstance(key, str) and bool(PROVIDER_ID.fullmatch(key))


def _providers_file(root=None):
    return (Path(root) if root else LIVE) / "api_providers.json"


def _proxy_file(root=None):
    return (Path(root) if root else LIVE) / "proxy.json"


def validate_base_url(raw):
    value = text(raw, "API Base URL", 300).rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("API Base URL 需为有效的 https:// 地址，或本机 http://127.0.0.1 / localhost 地址")
    host = parsed.hostname.lower()
    if parsed.scheme == "http" and host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("远程 API 必须使用 https:// 保护密钥安全")
    if parsed.query or parsed.fragment:
        raise ValueError("API Base URL 不能包含查询参数或片段")
    return value


def validate_proxy_url(raw):
    value = text(raw, "代理地址", 200).rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or not parsed.port:
        raise ValueError("代理地址格式应为 http://主机:端口（例如 http://127.0.0.1:7890）")
    if parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("代理地址不能包含凭据、路径或参数")
    return f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"


def load_proxy(root=None):
    path = _proxy_file(root)
    if linked(path):
        return {"mode": "system", "url": "", "regionCheck": False}
    raw = read(path, {})
    if not isinstance(raw, dict):
        return {"mode": "system", "url": "", "regionCheck": False}
    mode = raw.get("mode") if raw.get("mode") in PROXY_MODES else "system"
    url = ""
    if raw.get("url"):
        try:
            url = validate_proxy_url(raw["url"])
        except ValueError:
            url = ""
            if mode == "custom":
                mode = "system"
    return {"mode": mode, "url": url, "regionCheck": bool(raw.get("regionCheck", False))}


def save_proxy(raw, root=None):
    if not isinstance(raw, dict):
        raise ValueError("代理配置格式无效")
    mode = raw.get("mode")
    if mode not in PROXY_MODES:
        raise ValueError("代理模式无效")
    url = ""
    if mode == "custom":
        url = validate_proxy_url(raw.get("url", ""))
    elif raw.get("url"):
        url = validate_proxy_url(raw["url"])
    record = {"mode": mode, "url": url, "regionCheck": bool(raw.get("regionCheck", False))}
    save(_proxy_file(root), record)
    return record


def resolve_proxy_url(root=None):
    cfg = load_proxy(root)
    if cfg["mode"] == "direct":
        return None
    if cfg["mode"] == "custom":
        return cfg["url"] or None
    # System mode: inspect environment or Windows registry proxies.
    import urllib.request
    proxies = urllib.request.getproxies()
    for key in ("https", "http", "all"):
        val = proxies.get(key)
        if isinstance(val, str) and val.strip():
            candidate = val.strip()
            if "://" not in candidate:
                candidate = "http://" + candidate
            parsed = urlparse(candidate)
            if parsed.scheme in ("http", "https") and parsed.hostname and parsed.port:
                return f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"
    return None


def _vault():
    import keyring
    return keyring


def get_key(provider_id):
    if not is_api_engine(provider_id):
        return ""
    try:
        return _vault().get_password(KEYRING_SERVICE, provider_id) or ""
    except Exception:
        return ""


def set_key(provider_id, secret):
    if not is_api_engine(provider_id):
        raise ValueError("无效的 API 服务商编号")
    if not isinstance(secret, str) or not secret.strip() or len(secret) > 512 or "\x00" in secret:
        raise ValueError("API Key 格式无效")
    try:
        _vault().set_password(KEYRING_SERVICE, provider_id, secret.strip())
    except Exception as exc:
        raise RuntimeError("无法写入系统凭据库，请检查 Windows 凭据管理器服务") from exc


def delete_key(provider_id):
    if not is_api_engine(provider_id):
        return
    try:
        _vault().delete_password(KEYRING_SERVICE, provider_id)
    except Exception:
        pass


def load_providers(root=None, include_key_status=True):
    path = _providers_file(root)
    if linked(path):
        return {}
    raw = read(path, {})
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, spec in raw.items():
        if not is_api_engine(key) or not isinstance(spec, dict):
            continue
        try:
            url = validate_base_url(spec.get("baseUrl", ""))
            label = str(spec.get("label", "")).strip()[:32]
            if not label:
                continue
            models = [m for m in spec.get("models", []) if valid_id(m)][:200]
            default = spec.get("defaultModel", "")
            if default and not valid_id(default):
                default = ""
            item = {
                "id": key,
                "label": label,
                "baseUrl": url,
                "models": models,
                "defaultModel": default or (models[0] if models else ""),
                "jsonMode": bool(spec.get("jsonMode", False)),
                "supportsImage": bool(spec.get("supportsImage", False)),
            }
            if include_key_status:
                item["hasKey"] = bool(get_key(key))
            out[key] = item
        except ValueError:
            continue
    return out


def save_provider(raw, root=None):
    if not isinstance(raw, dict):
        raise ValueError("API 服务商配置格式无效")
    existing = load_providers(root, include_key_status=False)
    key = raw.get("id") or ""
    if key:
        if not is_api_engine(key) or key not in existing:
            raise ValueError("找不到要更新的 API 服务商")
    else:
        key = "api_" + uid()[:12]
    label = text(raw.get("label"), "服务商名称", 32)
    if any(k != key and v["label"].casefold() == label.casefold() for k, v in existing.items()):
        raise ValueError("已有同名 API 服务商，请换一个名称")
    base_url = validate_base_url(raw.get("baseUrl"))
    models_raw = raw.get("models") or []
    if isinstance(models_raw, str):
        models_raw = [x.strip() for x in re.split(r"[\r\n,]+", models_raw) if x.strip()]
    if not isinstance(models_raw, list) or len(models_raw) > 200:
        raise ValueError("模型列表格式无效")
    models = []
    for item in models_raw:
        if not valid_id(item):
            raise ValueError(f"模型 ID 无效：{str(item)[:40]}")
        if item not in models:
            models.append(item)
    default_model = str(raw.get("defaultModel") or "").strip()
    if default_model:
        if not valid_id(default_model):
            raise ValueError("默认模型 ID 无效")
        if default_model not in models:
            models.insert(0, default_model)
    elif models:
        default_model = models[0]

    api_key = raw.get("apiKey")
    is_local = urlparse(base_url).hostname.lower() in ("127.0.0.1", "localhost", "::1")
    if isinstance(api_key, str) and api_key.strip():
        set_key(key, api_key)
    elif key not in existing and not is_local:
        raise ValueError("远程 API 服务商需要填写 API Key")

    existing[key] = {
        "id": key,
        "label": label,
        "baseUrl": base_url,
        "models": models,
        "defaultModel": default_model,
        "jsonMode": bool(raw.get("jsonMode", existing.get(key, {}).get("jsonMode", False))),
        "supportsImage": bool(raw.get("supportsImage", existing.get(key, {}).get("supportsImage", False))),
    }
    save(_providers_file(root), existing)
    return {**existing[key], "hasKey": bool(get_key(key))}


def delete_provider(key, root=None):
    if not is_api_engine(key):
        raise ValueError("无效的 API 服务商编号")
    existing = load_providers(root, include_key_status=False)
    if key not in existing:
        raise ValueError("找不到该 API 服务商")
    del existing[key]
    save(_providers_file(root), existing)
    delete_key(key)


def _models_endpoint(base_url):
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/chat/completions"):
        cleaned = cleaned[:-len("/chat/completions")]
    return cleaned + "/models"


def probe_models(key, root=None, *, base_url=None, api_key=None, timeout=15.0):
    import httpx2
    if key:
        providers = load_providers(root, include_key_status=False)
        spec = providers.get(key)
        if not spec:
            raise ValueError("找不到该 API 服务商")
        url = spec["baseUrl"]
        secret = get_key(key)
    else:
        url = validate_base_url(base_url or "")
        secret = (api_key or "").strip()
    is_local = urlparse(url).hostname.lower() in ("127.0.0.1", "localhost", "::1")
    if not secret and not is_local:
        raise ValueError("尚未保存 API Key，无法读取模型列表")
    headers = {"Accept": "application/json"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    proxy_url = None if is_local else resolve_proxy_url(root)
    with httpx2.Client(proxy=proxy_url, timeout=timeout, trust_env=False) as client:
        resp = client.get(_models_endpoint(url), headers=headers)
    if resp.status_code in (401, 403):
        raise ValueError(f"HTTP {resp.status_code} · 认证失败，请检查 API Key 和权限")
    if resp.status_code >= 400:
        raise ValueError(f"HTTP {resp.status_code} · 服务商未返回模型列表")
    payload = resp.json()
    items = payload.get("data", []) if isinstance(payload, dict) else []
    models = []
    for entry in items:
        mid = entry.get("id") if isinstance(entry, dict) else None
        if isinstance(mid, str) and valid_id(mid) and mid not in models:
            models.append(mid)
            if len(models) >= 200:
                break
    return {"models": models, "current": models[0] if models else ""}


def detect_local_services(timeout=0.5):
    """Best-effort loopback probe for Ollama and LM Studio; never uses proxies."""
    import httpx2
    probes = (
        ("ollama", "Ollama", "http://127.0.0.1:11434/api/tags", "http://127.0.0.1:11434/v1", "models", "name"),
        ("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1/models", "http://127.0.0.1:1234/v1", "data", "id"),
    )
    found = []
    with httpx2.Client(proxy=None, timeout=timeout, trust_env=False) as client:
        for kind, label, probe_url, base_url, list_key, name_key in probes:
            try:
                resp = client.get(probe_url, headers={"Accept": "application/json"})
                if resp.status_code != 200:
                    continue
                payload = resp.json()
                items = payload.get(list_key, []) if isinstance(payload, dict) else []
                models = []
                for entry in items:
                    mid = entry.get(name_key) if isinstance(entry, dict) else None
                    if isinstance(mid, str) and valid_id(mid) and mid not in models:
                        models.append(mid)
                        if len(models) >= 50:
                            break
                found.append({
                    "kind": kind,
                    "label": label,
                    "baseUrl": base_url,
                    "models": models,
                    "defaultModel": models[0] if models else "",
                })
            except Exception:
                continue
    return found


def public_list(root=None):
    return list(load_providers(root, include_key_status=True).values())


def chat_endpoint(base_url):
    cleaned = base_url.rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return cleaned + "/chat/completions"


def key_for_request(provider_id, base_url):
    secret = get_key(provider_id)
    if secret:
        return secret
    if urlparse(base_url).hostname.lower() in ("127.0.0.1", "localhost", "::1"):
        return ""
    raise RuntimeError("API Key 缺失，请在「设置 → 引擎与模型」重新填写")
