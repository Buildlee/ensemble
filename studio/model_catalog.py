"""Filter this process’s live discovery against local configuration. Never load catalog caches."""
import json
from pathlib import Path
import re
import tomllib

from .common import HERMES, SECRET, linked

MODEL = re.compile(r"^[a-zA-Z0-9._@][a-zA-Z0-9._:/@#-]{0,99}$")
ROUTE = re.compile(r"[a-zA-Z0-9_][\w.-]*/[a-zA-Z0-9_][\w./:@-]*")
PROVIDER = re.compile(r"[a-zA-Z0-9_][\w.-]{0,63}")
LIMIT = 500


def valid_id(value):
    return (isinstance(value, str) and bool(MODEL.fullmatch(value)) and "://" not in value
            and not SECRET.search(value) and not value.lower().startswith(("sk-", "ghp_", "github_pat_")))


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _values(value):
    return value if isinstance(value, list) else []


def _source(path, limit=2 << 20):
    try:
        if linked(path) or not path.is_file() or path.stat().st_size > limit:
            return ""
        with path.open("rb") as f:
            data = f.read(limit + 1)
        return data.decode("utf-8-sig") if len(data) <= limit else ""
    except (OSError, UnicodeError):
        return ""


def _json(path, limit=2 << 20):
    raw = _source(path, limit)
    if not raw:
        return {}
    if path.suffix == ".jsonc":
        # Ignore comments and trailing commas outside of quoted strings.
        raw = re.sub(r'"(?:\\.|[^"\\])*"|//[^\r\n]*|/\*[\s\S]*?\*/',
                     lambda m: m[0] if m[0].startswith('"') else " ", raw)
        raw = re.sub(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])',
                     lambda m: m[0] if m[0].startswith('"') else "", raw)
    try:
        return _mapping(json.loads(raw))
    except (ValueError, RecursionError):
        return {}


def _config(path):
    raw = _source(path, 1 << 20)
    if not raw:
        return {}
    try:
        import yaml
    except ImportError:
        return {}
    try:
        return _mapping(yaml.load(raw, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))
    except (yaml.YAMLError, ValueError, OverflowError, RecursionError):
        return {}


def _provider(value):
    return bool(valid_id(value) and PROVIDER.fullmatch(value) and value != "auto")


def _route(provider, model):
    if not (_provider(provider) and valid_id(model)):
        return ""
    value = model if model.startswith(provider + "/") else provider + "/" + model
    return value if valid_id(value) and ROUTE.fullmatch(value) else ""


def _declarations(config):
    declared = dict(_mapping(config.get("providers")))
    for row in _values(config.get("custom_providers")):
        if isinstance(row, dict) and _provider(row.get("name")):
            declared.setdefault(row["name"], row)
    return declared


def _hermes(root, live, add):
    if root is None:
        return ""
    config = _config(root/"config.yaml")
    primary = _mapping(config.get("model"))
    name = str(primary.get("provider") or "").removeprefix("custom:")
    current = _route(name, primary.get("default"))
    declared = _declarations(config)
    pools = _mapping(_json(root/"auth.json").get("credential_pool"))
    for full in live:
        if not valid_id(full) or not ROUTE.fullmatch(full):
            continue
        provider, _, model = full.partition("/")
        if provider not in declared and provider != name and not _values(pools.get(provider)):
            continue
        row = _mapping(declared.get(provider))
        if row.get("enabled") is False or row.get("disabled") or row.get("discover_models") is False:
            continue
        # Explicit model lists restrict discovery. Never expand a gateway
        # alias into a second direct route, or strip its inner provider.
        spec = row.get("models")
        if isinstance(spec, (list, dict)):
            if model not in spec and full not in spec:
                continue
            if isinstance(spec, dict) and _mapping(spec.get(model, spec.get(full))).get("enabled") is False:
                continue
        add(full, provider)
    return current


def _opencode(home, live, add):
    folder = home/".config/opencode"
    config, providers = {}, {}
    for file in ("config.json", "opencode.json", "opencode.jsonc"):
        row = _json(folder/file)
        config.update(row)
        for key, value in _mapping(row.get("provider")).items():
            provider = providers.setdefault(key, {})
            for field, val in _mapping(value).items():
                if isinstance(val, dict):
                    val = {**_mapping(provider.get(field)), **val}
                provider[field] = val
    enabled = _values(config.get("enabled_providers"))
    disabled = _values(config.get("disabled_providers"))
    linked_accounts = _json(home/".local/share/opencode/auth.json")
    current = config.get("model")
    for full in live:
        if not valid_id(full) or not ROUTE.fullmatch(full):
            continue
        name, _, model = full.partition("/")
        if name in disabled or (enabled and name not in enabled):
            continue
        if name not in providers and not _mapping(linked_accounts.get(name)):
            continue
        spec = _mapping(providers.get(name))
        if spec.get("enabled") is False or spec.get("disabled"):
            continue
        allow = spec.get("whitelist")
        if model in _values(spec.get("blacklist")) or (isinstance(allow, list) and model not in allow):
            continue
        entry = _mapping(_mapping(spec.get("models")).get(model))
        if entry.get("status") in ("deprecated","disabled","retired") or entry.get("enabled") is False:
            continue
        add(full, name)
    return current if valid_id(current) else ""


def _codex(home, probe, add):
    try:
        config = tomllib.loads(_source(home/".codex/config.toml"))
    except (ValueError, RecursionError):
        return ""
    profile = config.get("profile")
    if isinstance(profile, str):
        config.update(_mapping(_mapping(config.get("profiles")).get(profile)))
    local = config.get("model")
    provider = config.get("model_provider") or "openai"
    current = probe.get("current") or local
    active = probe.get("provider") or provider
    if (probe.get("authenticated") is True and _provider(active) and valid_id(current)
            and current in _values(probe.get("models"))
            and (current == local or probe.get("configured") is True)):
        add(current, active)
    return current if valid_id(current) else ""


def valid_effort(value):
    return valid_id(value) and bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,31}", value))


def directory(key, declared=(), probe=None, *, home=None, hermes=None, builtin=True):
    """A configured default is metadata, not evidence that a model is currently offered."""
    home, probe = home or Path.home(), _mapping(probe)
    entries, by_model = {}, {}
    live = _values(probe.get("models"))

    def add(model, provider):
        if valid_id(model) and _provider(provider) and len(entries) < LIMIT:
            entries.setdefault(model, provider)

    configured = ""
    if key == "hermes":
        configured = _hermes(hermes or HERMES, live, add)
    elif key == "opencode":
        configured = _opencode(home, live, add)
    elif key == "codex":
        configured = _codex(home, probe, add)
    elif key == "antigravity":
        for model in live:
            if valid_id(model):
                provider = model.partition("/")[0] if "/" in model else (
                    "google" if model.startswith("gemini-") else "antigravity")
                add(model, provider)
    elif not builtin:
        # For a user-defined CLI only its own explicit IDs exist. An ACP
        # handshake replaces (rather than appends to) those declarations.
        for model in live if "models" in probe else declared:
            if valid_id(model):
                add(model, model.partition("/")[0] if "/" in model else "local")

    active = probe.get("current")
    current = active if valid_id(active) and active in entries else configured if configured in entries else ""
    names = list(entries)
    if current:
        names.remove(current)
        names.insert(0, current)
    for model in names:
        raw = _mapping(probe.get("modelEfforts")).get(model)
        levels = list(dict.fromkeys(x for x in _values(raw) if valid_effort(x)))[:32]
        if levels:
            by_model[model] = levels
    efforts = list(dict.fromkeys(x for x in _values(probe.get("efforts")) if valid_effort(x)))[:32]
    if key == "codex":
        efforts = by_model.get(current, [])
    issues = {k:v for k, v in _mapping(probe.get("issues")).items() if _provider(k)
              and v in ("offline", "auth", "empty", "inactive", "manual", "unverified")}
    stamp = probe.get("checkedAt")
    return dict(models=names, modelProviders=[entries[m] for m in names], modelIssues=issues,
                currentModel=current, configuredModel=configured,
                modelCheckedAt=stamp if type(stamp) is int and 0 < stamp < 10**14 else None,
                efforts=efforts if names else [], modelEfforts=by_model)
