"""Read the two native Ekko Studio catalogs. Store only project-scoped references."""
import json
import re
from pathlib import Path

from .common import HERMES, SECRET, linked, now

PROFILE = "default"
MAX_BINDINGS = 6
NAME = re.compile(r"[\w@][\w.@+-]{0,99}")
ORIGINS = ("ekko", "hermes")


def validate(refs):
    if not isinstance(refs, list) or len(refs) > MAX_BINDINGS:
        raise ValueError("每位成员最多分配 6 项资源")
    result = []
    for item in refs:
        parts = item.split(":") if isinstance(item, str) else []
        if (len(parts) != 3 or parts[0] not in ORIGINS or parts[1] not in ("skill", "mcp")
                or not NAME.fullmatch(parts[2]) or SECRET.search(item) or item in result):
            raise ValueError("资源引用无效或重复，请重新选择")
        result.append(item)
    return result


def independent(team):
    """Bindings never cross into templates or the next unrelated project."""
    return dict(team, members=[{k:v for k,v in person.items() if k != "resources"} for person in team["members"]])


def _real(path, base):
    path.relative_to(base)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("资源路径不可用")
    if any(linked(p) for p in (path, *path.parents) if p == base or base in p.parents):
        raise ValueError("无法使用指向其他位置的资源")
    return path


def _text(path, base, size):
    path = _real(path, base)
    if not path.is_file() or path.stat().st_size > size:
        raise ValueError("资源文件不可用或过大")
    with path.open("rb") as src:
        raw = src.read(size+1)
    if len(raw) > size:
        raise ValueError("资源文件过大")
    return raw.decode("utf-8-sig").replace("\r\n", "\n")


def _source(origin, home):
    """Reduce config immediately. Never persist commands, URLs, env or auth."""
    if origin == "hermes":
        import yaml
        config = yaml.safe_load(_text(home/"config.yaml", home, 4_000_000)) or {}
        settings = config.get("skills") or {}
        root = home/"skills"
        servers = config.get("mcp_servers") or {}
        outside = settings.get("external_dirs", [])
    else:
        base = home/".hermes-web-ui"/".ekko"
        config = json.loads(_text(base/"config"/"config.json", home, 4_000_000))
        native = config.get("skills", {})
        settings = native.get("profiles", {}).get(PROFILE, {})
        root = base/"skills"/PROFILE if native.get("enabled", True) is True else None
        outside = settings.get("externalDirectories", [])
        mcp = config.get("mcp", {})
        servers = mcp.get("profiles", {}).get(PROFILE, {}).get("servers", {}) if mcp.get("enabled", True) is True else {}
    disabled = settings.get("disabled", [])
    if not isinstance(disabled, list) or not isinstance(servers, dict):
        raise ValueError("原生配置格式已变化")
    from .native_mcp import operation
    available = {}
    for name, cfg in servers.items():
        if (isinstance(name, str) and NAME.fullmatch(name) and not SECRET.search(name)
                and isinstance(cfg, dict) and cfg.get("enabled", True) is True and not cfg.get("disabled")):
            available[name] = operation(name, cfg)
    return root, set(disabled), available, bool(outside)


def _skills(root, home, disabled):
    if not root or not root.exists():
        return {}
    _real(root, home)
    found, pending, visited = {}, [(root, 0)], 0
    while pending:
        here, depth = pending.pop()
        visited += 1
        if visited > 3000:
            raise ValueError("技能目录超出本机显示范围")
        for entry in here.iterdir():
            if (entry.name.startswith(".") or entry.name in ("node_modules", "__pycache__", "venv")
                    or linked(entry) or not entry.is_dir()):
                continue
            path = entry/"SKILL.md"
            if path.is_file() and not linked(path):
                if (entry.name not in disabled and NAME.fullmatch(entry.name)
                        and not SECRET.search(entry.name)):
                    # An ambiguous name must never resolve to an arbitrary copy.
                    found[entry.name] = None if entry.name in found else path
            elif depth < 6:
                pending.append((entry, depth+1))
    return {k:v for k,v in found.items() if v is not None}


def _items(origin, home):
    root, disabled, servers, external = _source(origin, home)
    skills = _skills(root, home, disabled)
    return ({**{f"{origin}:skill:{k}": v for k,v in skills.items()},
             **{f"{origin}:mcp:{k}": v for k,v in servers.items()}}, external)


def available_origins(home=HERMES):
    if home is None:
        return []
    origins = []
    if (home / "config.yaml").is_file():
        origins.append("hermes")
    if (home / ".hermes-web-ui" / ".ekko" / "config" / "config.json").is_file():
        origins.append("ekko")
    return origins


def catalog(home=HERMES):
    origins = available_origins(home)
    result = dict(profile=PROFILE, items=[], unavailable=[], external=[], origins=origins, available=bool(origins))
    if not origins:
        return result
    for origin in origins:
        try:
            items, external = _items(origin, home)
        except Exception:
            # Errors from a YAML parser may include the actual secret line.
            result["unavailable"].append(origin)
            continue
        if external:
            result["external"].append(origin)
        for ref, source in sorted(items.items(), key=lambda i:i[0].casefold()):
            origin, kind, name = ref.split(":")
            op = "read" if kind == "skill" else source or "native"
            result["items"].append(dict(ref=ref, origin=origin, kind=kind, name=name, op=op))
    return result


def check(team, home=HERMES):
    refs = {r for person in team["members"] for r in validate(person.get("resources", []))}
    if refs:
        available = {i["ref"] for i in catalog(home)["items"] if i["op"] != "native"}
        if refs - available:
            raise ValueError("部分资源已停用、移除或仅限原生会话。请在团队设置中重新选择。")


def describe(ref):
    _, kind, name = ref.split(":")
    op = ("按需读取技能说明" if kind == "skill" else
          "检查 Ekko 连接（只读 GET /health）" if name == "ekko-studio-api" else
          "仅查看该服务实际提供的工具名称，不执行这些工具")
    return {"ref": ref, "usage": op}


def fetch(ref, assigned, home=HERMES):
    """Revalidate native state at the point of use. Only sanitized receipts survive."""
    if ref not in validate(assigned):
        raise ValueError("资源未分配给此成员")
    origin, kind, name = ref.split(":")
    receipt = dict(ref=ref, at=now(), ok=False, op="read" if kind == "skill" else "native")
    try:
        items, _ = _items(origin, home)
        source = items.get(ref)
        if not source:
            raise ValueError()
        if kind == "skill":
            body = _text(source, home, 256_000)
            if not body.strip() or SECRET.search(body) or "\x00" in body:
                raise ValueError()
            content = body[:6500]
            data = dict(text=content, truncated=len(body)>len(content))
            receipt.update(characters=len(content), truncated=data["truncated"])
        else:
            from .native_mcp import probe
            receipt["op"] = source
            data = probe(name, source)
            if source == "health":
                receipt.update(tool="ekko_studio_api_request", http=data["http"])
            else:
                receipt["count"] = len(data["tools"])
        receipt["ok"] = True
        data.update(ref=ref, ok=True)
    except Exception:
        data = dict(ref=ref, ok=False, notice="原生资源当前不可用或未通过只读校验。请说明限制并继续可独立完成的工作。")
    receipt["elapsed"] = max(0, now()-receipt["at"])
    return data, receipt
