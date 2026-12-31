"""Narrow, local Ekko Studio MCP operations. Never execute a configured command."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading

from .common import HERMES, SECRET, linked
from .paths import detect_ekko_install

EKKO_HOME = detect_ekko_install()
NODE = (HERMES/".hermes-web-ui/desktop-runtime/hermes/0.23.6/win-x64/node/node.exe") if HERMES else None
SCRIPT = (EKKO_HOME/"resources/webui/bin/ekko-studio-mcp.mjs") if EKKO_HOME else None
# Known installed release only. A new package requires a local contract review.
PINS = (
    {
        SCRIPT: "c122d0f70adbd779f85254a47a8cd2ed18b1c59e9a0edd0d0517507b292e88f0",
        SCRIPT.with_name("studio-home.mjs"): "75de53d4a26b6132b759ad17fd5c7589b931c319a9b98bb4c5470e8b920303d8",
        NODE: "14319838b3f355e0398c13569a90270bce4fc68f25189f58c59b03dadae0e6d5",
    }
    if SCRIPT and NODE else {}
)
URL = "http://127.0.0.1:8748"
MODES = {"ekko-studio-api": "health", "ekko-studio-browser": "list", "ekko-studio-use": "list"}


def _installed_path(value, target):
    """Ekko sometimes saves Windows path names in lowercase. No aliases."""
    if value == str(target):
        return True
    if os.name != "nt" or not isinstance(value, str) or value.lower() != str(target).lower():
        return False
    try:
        return target.samefile(value) and not linked(target) and target.resolve(strict=True) == target
    except (OSError, RuntimeError, ValueError):
        return False


def operation(name, config):
    """Only installed, enabled first-party transports have a brokered operation."""
    if not NODE or not SCRIPT:
        return None
    mode = MODES.get(name)
    args, env = config.get("args"), config.get("env", {})
    if (not mode or not _installed_path(config.get("command"), NODE) or not isinstance(args, list)
            or len(args) != 2 or not _installed_path(args[0], SCRIPT)
            or args[1] != name.removeprefix("ekko-studio-") or not isinstance(env, dict)
            or env.get("HERMES_WEB_UI_URL") not in (URL, URL.replace("127.0.0.1", "localhost"))
            or env.get("HERMES_WEB_UI_PROFILE", "default") != "default"
            or any("tool" in k.lower() or "policy" in k.lower() for k in config if isinstance(k, str))):
        return None
    return mode


def _check_install():
    if not PINS:
        raise ValueError("当前环境未检测到 Ekko Studio")
    for path, pin in PINS.items():
        if path.resolve(strict=True) != path or linked(path) or not path.is_file():
            raise ValueError("Ekko 安装位置已变化")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != pin:
                raise ValueError("Ekko 版本已变化，需要重新验证")


def _exchange(proc, method, params, number=None):
    payload = dict(jsonrpc="2.0", method=method, params=params)
    if number is not None:
        payload["id"] = number
    proc.stdin.write(json.dumps(payload).encode()+b"\n")
    proc.stdin.flush()
    if number is None:
        return
    for _ in range(12):
        line = proc.stdout.readline(512_000)
        if not line.endswith(b"\n"):
            break
        msg = json.loads(line)
        if msg.get("jsonrpc") != "2.0" or "error" in msg:
            break
        if "id" not in msg:
            continue
        result = msg.get("result")
        if msg["id"] != number or not isinstance(result, dict) or result.get("isError"):
            break
        return result
    raise ValueError("MCP 未返回预期结果")


def _call(proc, mode):
    init = _exchange(proc, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                     clientInfo={"name":"Ensemble","version":"0.4.0"}), 1)
    if "tools" not in init.get("capabilities", {}):
        raise ValueError("服务未声明工具能力")
    _exchange(proc, "notifications/initialized", {})
    doc = _exchange(proc, "tools/list", {}, 2)
    names = [t["name"] for t in doc["tools"] if re.fullmatch(r"ekko_studio_[a-z0-9_]{1,98}", t.get("name", ""))
             and not SECRET.search(t["name"])][:80]
    if not names:
        raise ValueError("服务没有可验证的工具")
    if mode == "list":
        return {"tools": names, "method":"tools/list"}
    tool = "ekko_studio_api_request"
    if mode != "health" or tool not in names:
        raise ValueError("仅支持只读连接检查")
    result = _exchange(proc, "tools/call", {"name": tool, "arguments": {"method":"GET", "path":"/health"}}, 3)
    status = json.loads(result["content"][0]["text"])["status"]
    if status != 200:
        raise ValueError("Ekko 连接不可用")
    return {"tool":tool, "http":status, "method":"GET /health", "service":"Ekko Studio"}


def probe(name, mode):
    if name not in MODES or mode != MODES[name]:
        raise ValueError("操作不在允许范围内")
    _check_install()
    with tempfile.TemporaryDirectory(prefix="ensemble-mcp-") as empty:
        # No inherited environment, project files, cookies, or profile credentials.
        env = {"SystemRoot": os.environ["SystemRoot"], "HERMES_WEB_UI_URL": URL,
               "HERMES_WEB_UI_HOME": empty, "HERMES_MCP_TOOLSET": name.removeprefix("ekko-studio-"),
               "HERMES_MCP_SERVER_NAME": name}
        with subprocess.Popen([str(NODE), str(SCRIPT), env["HERMES_MCP_TOOLSET"]], cwd=empty,
                shell=False, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW) as proc:
            guard = threading.Timer(8, proc.kill)
            guard.start()
            try:
                value = _call(proc, mode)
                proc.stdin.close()
                if proc.wait(timeout=2):
                    raise ValueError("服务异常终止")
                return value
            finally:
                guard.cancel()
                if proc.poll() is None:
                    proc.kill()
                guard.join()
