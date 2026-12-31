"""Short, prompt-free model discovery at the engine boundary."""
import asyncio
import json
import os
import re
import subprocess
from contextlib import suppress
from pathlib import Path

from .common import HERE, HERMES, linked
from .model_catalog import _json, _mapping, _values, valid_id, valid_effort

ENV = {"SYSTEMROOT","USERPROFILE","APPDATA","LOCALAPPDATA","PROGRAMDATA","HOMEDRIVE","HOMEPATH",
       "TEMP","TMP","PATH","COMSPEC","HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY","SYSTEMDRIVE"}


def environment():
    return {k:v for k,v in os.environ.items() if k.upper() in ENV}


def hermes_catalog(home=HERMES):
    if home is None:
        raise ValueError("未找到当前 Hermes 运行时")
    root = home/".hermes-web-ui/desktop-runtime"
    version = _json(root/"active-version.json").get("hermesRuntimeVersion")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][a-zA-Z0-9.-]+)?", version):
        raise ValueError("未找到当前 Hermes 运行时")
    runtime = root/"hermes"/version/"win-x64/python"
    python = runtime/"venv/Scripts/python.exe"
    if (not python.is_file() or linked(python) or python.resolve() != python
            or not (runtime/"hermes_cli/models.py").is_file()):
        raise ValueError("未找到当前 Hermes 运行时")
    job = subprocess.run([str(python), "-I", str(HERE/"studio/provider_probe.py")],
                         env={**environment(), "HERMES_HOME":str(home)}, cwd=runtime,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=27)
    if not job.returncode and len(job.stdout) < 512 * 1024:
        for line in reversed(job.stdout.splitlines()):
            if line.startswith(b"STUDIO_MODELS "):
                result = json.loads(line.partition(b" ")[2])
                return dict(models=_values(result.get("models")), issues=_mapping(result.get("issues")))
    raise ValueError("Hermes 未返回可核对的模型目录")


async def codex_catalog(path, folder):
    """Only the effective configured model may pass. model/list adds capabilities, never IDs."""
    folder.mkdir(exist_ok=True, parents=True)
    proc = await asyncio.create_subprocess_exec(
        str(path), "app-server", "--listen", "stdio://", cwd=folder, env=environment(),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), limit=4 << 20)

    async def rpc(index, method, params):
        proc.stdin.write((json.dumps(dict(id=index,method=method,params=params)) + "\n").encode())
        await proc.stdin.drain()
        while line := await proc.stdout.readline():
            answer = json.loads(line)
            if answer.get("id") == index:
                if "error" in answer:
                    break
                return _mapping(answer.get("result"))
        raise ValueError("Codex 未返回可核对的模型目录")

    try:
        async with asyncio.timeout(20):
            await rpc(1,"initialize",{"clientInfo":{"name":"studio_metadata","version":"1.0.0"}})
            proc.stdin.write(b'{"method":"initialized"}\n')
            auth = await rpc(2,"account/read",{"refreshToken":False})
            effective = await rpc(3,"config/read",{"includeLayers":False})
            conf = _mapping(effective.get("config"))
            model = conf.get("model")
            provider = conf.get("model_provider") or "openai"
            if not valid_id(provider) or not valid_id(model):
                return {"models":[], "issues":{"codex":"unverified"}}
            if provider != "openai":
                # A login for OpenAI proves nothing about another configured gateway.
                return {"models":[], "issues":{provider:"unverified"}}
            if not auth.get("account"):
                return {"models":[], "issues":{provider:"auth"}}
            cursor = None
            for index in range(4, 12):
                resp = await rpc(index, "model/list", {"includeHidden":False, "cursor":cursor})
                for item in _values(resp.get("data")):
                    if not isinstance(item,dict) or item.get("hidden") or item.get("model") != model:
                        continue
                    levels = [_mapping(v).get("reasoningEffort") for v in _values(item.get("supportedReasoningEfforts"))]
                    return {"provider":provider, "models":[model], "current":model, "authenticated":True,
                            "configured":True, "modelEfforts":{model:[v for v in levels if valid_effort(v)]}}
                cursor = resp.get("nextCursor")
                if not cursor:
                    break
            return {"models":[], "issues":{provider:"empty"}}
    finally:
        proc.stdin.close()
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(proc.wait(), 2)
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
