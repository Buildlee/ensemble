"""Metadata-only GETs, bound to the configured provider. No redirects or static fallback."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
from urllib import error, parse, request

SAFE_PROVIDER = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}")
SAFE_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9._/@:-]{0,98}")
UNAVAILABLE = {"retired", "deprecated", "disabled", "hidden", "unavailable", "offline"}
MAX_BYTES = 4 << 20


def chat_model(item):
    if not isinstance(item, dict) or item.get("enabled") is False or item.get("available") is False:
        return ""
    model = item.get("id")
    if not isinstance(model, str) or not SAFE_NAME.fullmatch(model) or "://" in model:
        return ""
    if model.lower().startswith(("sk-", "ghp_", "github_pat_")):
        return ""
    if str(item.get("status", "")).lower() in UNAVAILABLE:
        return ""
    if str(item.get("type") or "chat").lower() not in ("chat", "llm", "model", "language", "text", "chat.completions"):
        return ""
    modes = item.get("modalities")
    output = item.get("output_modalities") or (modes.get("output") if isinstance(modes, dict) else None)
    if isinstance(output, list) and output and "text" not in output:
        return ""
    if re.search(r"(?:^|[-_./])(?:embed(?:ding)?s?|rerank(?:er)?|tts|whisper|decision|image-gen|moderation)(?:[-_./]|$)", model, re.I):
        return ""
    return model


class SameEndpoint(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def live_ids(base, key, agent, *, mode=None, extra=None, timeout=6):
    """Return (IDs, status). Never forward credentials to a different host or persist HTTP errors."""
    if not isinstance(base, str) or not isinstance(key, str):
        return [], "unverified"
    try:
        target = parse.urlsplit(base)
        local = target.hostname in ("localhost", "127.0.0.1", "::1")
        if (not target.hostname or target.username is not None or target.password is not None or
                target.query or target.fragment or "\\" in base or any(ord(c) < 33 for c in base) or
                not (target.scheme == "https" or (local and target.scheme == "http"))):
            return [], "unverified"
        if not key and not local:
            return [], "auth"
        headers = {"Accept": "application/json", "User-Agent": agent, "Cache-Control": "no-cache"}
        if key:
            if mode == "anthropic_messages":
                headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
            else:
                headers["Authorization"] = "Bearer " + key
        if isinstance(extra, dict):
            for k, v in extra.items():
                if (isinstance(k, str) and re.fullmatch(r"(?i)x-[a-z0-9_-]{1,60}", k)
                        and isinstance(v, str) and "\r" not in v and "\n" not in v):
                    headers[k] = v
        handlers = [SameEndpoint()]
        if local:
            handlers.append(request.ProxyHandler({}))
        req = request.Request(base.rstrip("/") + "/models", headers=headers)
        with request.build_opener(*handlers).open(req, timeout=timeout) as reply:
            data = reply.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return [], "unverified"
        rows = json.loads(data).get("data")
        if not isinstance(rows, list):
            return [], "unverified"
        ids = list(dict.fromkeys(m for row in rows if (m := chat_model(row))))[:500]
        return ids, "ok" if ids else "empty"
    except error.HTTPError as exc:
        exc.close()
        return [], "auth" if exc.code in (401, 403) else "unverified"
    except (error.URLError, TimeoutError, ConnectionError):
        return [], "offline"
    except Exception:
        return [], "unverified"


def is_enabled(row):
    return (isinstance(row, dict) and row.get("enabled") is not False and not row.get("disabled")
            and str(row.get("last_status", "")).lower() not in ("exhausted", "disabled", "expired", "invalid"))


def hermes():
    # The parent starts the installed isolated interpreter in its own verified
    # application directory. Only IDs and a small status vocabulary leave it.
    sys.path.insert(0, str(Path.cwd()))
    from dotenv import load_dotenv
    home = Path(os.environ["HERMES_HOME"])
    load_dotenv(home/".env", override=True, interpolate=False)
    os.environ["HERMES_HOME"] = str(home)
    from hermes_cli.config import load_config
    from hermes_cli.models import _api_key_credentials, _configured_relay_base_url, hermes_user_agent

    config = load_config()
    main = config.get("model") or {}
    specs = dict(config.get("providers") or {})
    for item in config.get("custom_providers") or []:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            specs.setdefault(item["name"], item)
    slug = str(main.get("provider") or "").removeprefix("custom:")
    if slug and slug != "auto":
        specs.setdefault(slug, {})
    auth = home / "auth.json"
    pools = {}
    if auth.is_file() and not auth.is_symlink() and auth.stat().st_size < 2 << 20:
        pools = json.loads(auth.read_text("utf-8-sig")).get("credential_pool", {})
    for ident, rows in pools.items():
        if rows and not ident.startswith("custom:"):
            specs.setdefault(ident, {})

    targets, notes = [], {}
    for name, row in list(specs.items())[:40]:
        if not isinstance(name, str) or not SAFE_PROVIDER.fullmatch(name) or not is_enabled(row):
            continue
        pool = pools.get("custom:" + name) or pools.get(name)
        if isinstance(pool, list) and pool and not any(map(is_enabled, pool)):
            notes[name] = "inactive"
            continue
        if row.get("discover_models") is False:
            notes[name] = "manual"
            continue
        if name in ("copilot", "openai-codex", "nous", "auto"):
            # OAuth-only providers are not OpenAI-compatible key endpoints.
            notes[name] = "unverified"
            continue
        local = dict(row)
        if name == slug:
            local.update({k:main[k] for k in ("base_url","api_key","api_mode","extra_headers") if main.get(k)})
        base = local.get("base_url")
        if base:
            # A key declared for one gateway must never fall through to the vendor.
            key = local.get("api_key") or os.environ.get(str(local.get("api_key_env") or ""), "")
            if not isinstance(key, str) or key.startswith(("\x24", "{")):
                notes[name] = "auth"
                continue
        else:
            key, base = _api_key_credentials(name)
            relay = _configured_relay_base_url(name)
            if not base or not key or (relay and relay.rstrip("/") != base.rstrip("/")):
                notes[name] = "unverified"
                continue
        targets.append((name, base, key, local.get("api_mode"), local.get("extra_headers")))

    def query(target):
        name, base, secret, mode, headers = target
        ids, status = live_ids(base, secret, hermes_user_agent(), mode=mode, extra=headers)
        return name, ids, status

    models = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for name, ids, status in pool.map(query, targets):
            if status != "ok":
                notes[name] = status
            models.extend(name + "/" + m for m in ids)
    return {"models": models[:500], "issues": notes}


if __name__ == "__main__":
    try:
        print("STUDIO_MODELS " + json.dumps(hermes()))
    except Exception:
        sys.exit(1)
