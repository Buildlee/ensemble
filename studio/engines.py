"""Lightweight local discovery and team validation. Never start a harness here."""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
from urllib.parse import urlparse

from .scheduling import DEFAULT_PARALLEL, MAX_PARALLEL
from . import api_providers, efficiency, resources
from .common import HERMES, local_path, text, linked
from .model_catalog import MODEL, ROUTE, directory, valid_id, valid_effort


def _candidate_paths(key):
    home = Path.home()
    local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData/Local"))
    roaming = Path(os.environ.get("APPDATA") or (home / "AppData/Roaming"))
    scoop = Path(os.environ.get("SCOOP") or (home / "scoop")) / "apps"
    env_dirs = [scoop]
    out = []
    if key == "hermes":
        if HERMES is not None:
            out.append(HERMES / "bin/hermes.exe")
        w = shutil.which("hermes")
        if w:
            out.append(Path(w))
    elif key == "codex":
        for name in ("codex", "codex.exe", "codex.cmd"):
            w = shutil.which(name)
            if w and Path(w).suffix.lower() == ".exe":
                out.append(Path(w))
        for sd in env_dirs:
            out.append(sd / "codex/current/bin/codex.exe")
            out.append(sd / "codex/current/codex.exe")
        out.extend([local / "Programs/codex/codex.exe", roaming / "npm/codex.exe", home / ".local/bin/codex.exe"])
    elif key == "antigravity":
        w = shutil.which("antigravity-cli")
        if w and Path(w).suffix.lower() == ".exe":
            out.append(Path(w))
        for sd in env_dirs:
            out.append(sd / "antigravity-cli/current/antigravity-cli.exe")
        out.extend([local / "Programs/antigravity-cli/antigravity-cli.exe", home / ".local/bin/antigravity-cli.exe"])
    elif key == "opencode":
        w = shutil.which("opencode")
        if w and Path(w).suffix.lower() == ".exe":
            out.append(Path(w))
        for sd in env_dirs:
            out.append(sd / "opencode/current/opencode.exe")
        out.extend([
            local / "Programs/OpenCode/opencode.exe",
            home / ".opencode/bin/opencode.exe",
        ])
    return out


def discover_builtin_path(key):
    for p in _candidate_paths(key):
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


BUILTIN = {
    "hermes": ("Hermes", "cli"),
    "codex": ("Codex", "codex"),
    "antigravity": ("Antigravity", "acp"),
    "opencode": ("OpenCode", "acp"),
}
EFFORT = re.compile(r"^[A-Za-z0-9._:/@][A-Za-z0-9._:/@-]{0,99}$")
UNSAFE = re.compile(r"(?i)danger|bypass|yolo|unsafe|skip.permissions|--force|--auto|--full.auto|"
                    r"--no.sandbox|--allow.all|--api.key|--token|secret|password|--exec|--eval|--shell")
ARG = re.compile(r"^[\w.:=@/+,-]{1,130}$")
DENY_BIN = set("cmd powershell pwsh rundll32 wscript cscript mshta reg regedit ssh curl bash sh wsl "
               "node bun deno python pythonw py java npm npx msiexec git sc taskkill".split())


def catalog(extra, models, api_list=None):
    out = {}
    for key, (label, kind) in BUILTIN.items():
        found = discover_builtin_path(key)
        out[key] = dict(id=key, label=label, kind=kind, path=str(found) if found else "",
                        ready=bool(found), builtin=True, source="builtin",
                        **directory(key, [], models.get(key)))
    notice = models.get("antigravity", {}).get("regionNotice")
    if notice:
        out["antigravity"]["regionNotice"] = notice
    for key, spec in (api_list or {}).items():
        is_local = (urlparse(spec["baseUrl"]).hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
        ready = bool(spec.get("hasKey") or is_local) and bool(spec.get("models") or spec.get("defaultModel"))
        probe = models.get(key) or {}
        merged_models = list(dict.fromkeys([*(spec.get("models") or []), *(probe.get("models") or [])]))
        current = spec.get("defaultModel") or (merged_models[0] if merged_models else "")
        out[key] = dict(
            id=key, label=spec["label"], kind="cli", path=spec["baseUrl"],
            ready=ready, builtin=False, source="api", apiProvider=True,
            baseUrl=spec["baseUrl"], hasKey=bool(spec.get("hasKey")),
            models=merged_models, modelProviders=["api" for _ in merged_models],
            modelIssues=probe.get("issues", {}), currentModel=current,
            configuredModel=current, modelCheckedAt=probe.get("checkedAt"),
            efforts=[], modelEfforts={}, modelFlag="--model", resumeFlag="--resume",
            parser="jsonl", jsonMode=bool(spec.get("jsonMode", False)),
            image=bool(spec.get("supportsImage", False)),
        )
    for key, spec in extra.items():
        out[key] = dict(id=key, label=spec["label"], kind=spec["kind"], path=spec["path"],
                        ready=Path(spec["path"]).is_file(), builtin=False, source="custom",
                        digest=spec["digest"],
                        **directory(key, spec["models"], models.get(key), builtin=False),
                        args=spec["args"],
                        parser=spec.get("parser"), modelFlag=spec.get("modelFlag"),
                        resumeFlag=spec.get("resumeFlag"))
    for key, info in out.items():
        if info.get("source") == "api":
            continue
        info["image"] = (True if info["kind"] == "codex" else
                         models.get(key, {}).get("image") if info["kind"] == "acp" else False)
    return out


def starter_team(engines, preferred=None):
    available = [item for item in engines.values() if item["ready"]]
    if not available:
        return {"members": [], "lead": "", "rounds": 2, "budget": 32, "parallel": DEFAULT_PARALLEL}
    chosen = engines.get(preferred) if preferred and engines.get(preferred, {}).get("ready") else None
    if chosen and chosen.get("source") == "api":
        pool = [chosen]
    elif chosen:
        pool = [chosen] + [e for e in available if e["id"] != chosen["id"]]
    else:
        api_ready = [e for e in available if e.get("source") == "api"]
        pool = api_ready if api_ready else available
    roles = [
        ("负责人", "需求分析、任务拆解、协调与最终验收核对", False),
        ("实现", "按分工完成代码编写、修改草稿与问题修复", False),
        ("审查", "独立审查方案与草稿缺陷，提出修改意见，不直接改写文件", True),
    ]
    people = []
    for idx, (rname, skill, ro) in enumerate(roles):
        e = pool[idx % len(pool)]
        fixed = e["kind"] == "cli" and e.get("source") == "custom" and not e.get("modelFlag")
        model = "" if e["id"] == "codex" or fixed else (e.get("currentModel") or next(iter(e["models"]), ""))
        people.append(dict(id=f"m{idx+1}", name=rname, engine=e["id"], model=model,
                           effort="", skill=skill, readonly=ro))
    return {"members": people, "lead": "m1", "rounds": 2, "budget": 32, "parallel": DEFAULT_PARALLEL}


def default_team(engines):
    available = [item for item in engines.values() if item["ready"]]
    if len(available) == 1:
        return starter_team(engines, available[0]["id"])
    # This is only a first-launch suggestion. No runtime role is tied to a tool.
    people = []
    for e in available[:3]:
        fixed = e["kind"] == "cli" and e.get("source") == "custom" and not e.get("modelFlag")
        model = "" if e["id"] == "codex" or fixed else e.get("currentModel", "")
        if not e.get("builtin") and not fixed:
            model = e.get("currentModel") or next(iter(e["models"]), "")
        people.append(dict(id="m"+str(len(people)+1), name=e["label"], engine=e["id"], model=model,
                           effort="",
                           skill={"hermes":"需求分析、架构与验收标准", "codex":"代码实现、调试和测试",
                                  "opencode":"独立审查与测试", "antigravity":"界面与交互设计、实现"}.get(e["id"], ""),
                           readonly=False))
    return {"members": people, "lead": people[0]["id"] if people else "", "rounds": 2, "budget": 32, "parallel": DEFAULT_PARALLEL}


def validate_team(raw, engines):
    if not isinstance(raw, dict) or not isinstance(raw.get("members"), list) or not 1 <= len(raw["members"]) <= 16:
        raise ValueError("团队需有 1 到 16 位成员")
    names, members, ids = set(), [], set()
    for person in raw["members"]:
        if not isinstance(person, dict):
            raise ValueError("团队配置不完整")
        key = person.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"m[a-z0-9]{1,20}", key) or key in ids:
            raise ValueError("成员编号无效或重复")
        eid = person.get("engine")
        e = engines.get(eid)
        if not e or not e["ready"]:
            raise ValueError("有成员的引擎不可用，请在团队中更换")
        name = text(person.get("name"), "成员名称", 32)
        if name.casefold() in names or "\n" in name:
            raise ValueError("成员名称需唯一且为单行")
        model = text(person.get("model", ""), "模型", 100, empty=True)
        effort = text(person.get("effort", ""), "推理强度", 32, empty=True)
        if model and not valid_id(model):
            raise ValueError("模型请填引擎原始 ID，不含空格或参数")
        if eid == "hermes" and not ROUTE.fullmatch(model):
            raise ValueError("请先为 Hermes 选择服务商和模型")
        if api_providers.is_api_engine(eid) and not model:
            model = e.get("currentModel") or next(iter(e.get("models") or []), "")
            if not model:
                raise ValueError("请先为 API 引擎选择或填写模型 ID")
        if eid not in BUILTIN and not api_providers.is_api_engine(eid) and e["kind"] == "cli" and model and not e.get("modelFlag"):
            raise ValueError("此 CLI 未配置模型选项，请留空使用默认值")
        if effort and e["kind"] == "cli":
            raise ValueError("此 CLI 未开放推理强度")
        if effort and eid == "codex":
            capabilities = e.get("modelEfforts", {})
            levels = capabilities.get(model) if model else e.get("efforts")
            if (not valid_effort(effort) or (levels and effort not in levels)
                    or (model and capabilities and model not in capabilities)):
                raise ValueError("当前模型不支持此推理强度，请重新选择")
        if effort and not EFFORT.fullmatch(effort):
            raise ValueError("推理强度请填引擎原始 ID")
        members.append(dict(id=key, name=name, engine=eid, model=model, effort=effort,
                            skill=text(person.get("skill", ""), "职责", 560, empty=True),
                            readonly=bool(person.get("readonly"))))
        bindings = resources.validate(person.get("resources", []))
        if bindings:
            members[-1]["resources"] = bindings
        names.add(name.casefold())
        ids.add(key)
    if raw.get("lead") not in ids:
        raise ValueError("请选择负责人")
    rounds, budget = raw.get("rounds", 2), raw.get("budget", 32)
    if type(rounds) is not int or not 1 <= rounds <= 5 or type(budget) is not int or not 4 <= budget <= 120:
        raise ValueError("协商上限可设 1–5 轮，每次运行可设 4–120 次调用")
    parallel = raw.get("parallel", DEFAULT_PARALLEL)
    if type(parallel) is not int or not 1 <= parallel <= MAX_PARALLEL:
        raise ValueError(f"同时执行的成员数请设为 1–{MAX_PARALLEL}")
    result = {"members": members, "lead": raw["lead"], "rounds": rounds, "budget": budget, "parallel": parallel}
    if "lookups" in raw:
        result["lookups"] = efficiency.limit(raw)
    return result


def fingerprint(path):
    if not path.is_file() or linked(path):
        raise ValueError("找不到本机程序源文件")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extension(raw):
    path = local_path(raw.get("path"))
    if path.suffix.lower() not in (".exe", ".py", ".js", ".mjs", ".cjs") or path.stem.casefold() in DENY_BIN:
        raise ValueError("支持本机 Agent 的 .exe、.py、.js、.mjs、.cjs 入口，不能选择命令解释器")
    path = path.resolve(strict=True)
    args = raw.get("args", [])
    if not isinstance(args, list) or len(args) > 20 or any(
            not isinstance(a, str) or not ARG.fullmatch(a) or UNSAFE.search(a) or a.startswith(("/", ".."))
            or "://" in a or ".." in a or a in ("-e", "-c", "-y") for a in args):
        raise ValueError("仅允许固定的本机子命令和普通参数，每行一项。不要填密钥或绕过审批的参数")
    kind = raw.get("kind")
    if kind not in ("acp", "cli"):
        raise ValueError("请选择 ACP 或 CLI")
    choices = raw.get("models", [])
    if not isinstance(choices, list) or len(choices) > 200 or any(not valid_id(v) for v in choices):
        raise ValueError("模型列表请填写有效 ID")
    info = dict(label=text(raw.get("label"), "引擎名称", 32), path=str(path), digest=fingerprint(path),
                args=args, kind=kind, models=choices)
    if kind == "cli":
        parser = raw.get("parser", "jsonl")
        if parser not in ("jsonl", "claude", "opencode", "cursor"):
            raise ValueError("未知的流格式")
        info["parser"] = parser
        for prop, fallback in (("modelFlag", "--model"), ("resumeFlag", "--resume")):
            flag = raw.get(prop, fallback)
            if (prop == "resumeFlag" and not flag) or (flag and (
                    not re.fullmatch(r"-{1,2}[\w-]{1,40}", flag) or UNSAFE.search(flag) or flag in ("-c", "-e"))):
                raise ValueError("CLI 参数请填单个选项，必须支持显式恢复会话")
            info[prop] = flag
    return info


def codex_receipt(native, start):
    if not re.fullmatch(r"[a-f0-9-]{36}", native):
        return None
    day = datetime.fromtimestamp(start/1000)
    for offset in (0, -1, 1):
        folder = Path.home()/".codex/sessions"/(day + timedelta(days=offset)).strftime("%Y/%m/%d")
        try:
            files = list(folder.glob("rollout-*-" + native + ".jsonl"))
            if len(files) != 1 or linked(files[0]):
                continue
            name = None
            with files[0].open(encoding="utf-8") as stream:
                for line in stream:
                    if '"turn_context"' in line[:120]:
                        item = json.loads(line)
                        if item.get("type") == "turn_context":
                            name = item.get("payload", {}).get("model")
            if name and MODEL.fullmatch(name):
                return name
        except (OSError, ValueError, TypeError):
            continue
    return None
