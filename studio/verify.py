"""Optional trusted-code checks. Human-confirmed static runners only. A copy is not a sandbox."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

from .common import PYTHON, HERE, SECRET, now, sha, uid, linked
from .project import inspect_file, filename

RUNNERS = {
    "python": "Python · unittest（自动发现）",
    "node": "Node.js · node --test",
}


def stage(root, project, state):
    project.preflight(state["drafts"])
    names = list(dict.fromkeys([*project.files.values(), *state["drafts"]]))
    if len(names) > 6000:
        raise ValueError("超过 6,000 个源文件，请改选子项目。此限制仅适用于生成测试副本。")
    files, size, excluded = {}, 0, 0
    for rel in names:
        try:
            code = state["drafts"][rel]["after"] if rel in state["drafts"] else inspect_file(project.path(rel))
        except (OSError, ValueError):
            excluded += 1
            continue
        files[rel] = code.encode()
        size += len(files[rel])
        if size > 64*1024*1024:
            raise ValueError("超出 64 MiB 的验收副本上限，请缩小项目范围")
    folder = root/"checks"/uid()/"source"
    folder.mkdir(exist_ok=False,parents=True)
    for rel, data in files.items():
        path = folder/filename(rel)
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as target:
            target.write(data)
    available = {}
    if any(p.lower().endswith(".py") for p in files):
        available["python"] = RUNNERS["python"]
    if shutil.which("node") and any(p.lower().endswith((".js",".mjs",".cjs")) for p in files):
        available["node"] = RUNNERS["node"]
    return {"id": state["id"],"key":state["reviewKey"],"nonce":uid(),"path":str(folder),
            "count":len(files),"omitted":excluded,"bytes":size,"available":available,
            "hashes":{p:sha(data) for p,data in files.items()},"created":now()}


def run(plan, kind):
    if kind not in plan["available"] or kind not in RUNNERS:
        raise ValueError("无法运行这个检查项")
    folder=Path(plan["path"])
    if linked(folder) or folder.resolve()!=folder:
        raise ValueError("副本路径发生变化")
    hashes={}
    for file in folder.rglob("*"):
        if linked(file):
            raise ValueError("副本中出现链接，请重新生成")
        if file.is_file():
            name=file.relative_to(folder).as_posix()
            if name not in plan["hashes"] or file.stat().st_nlink!=1 or file.stat().st_size>640*1024:
                raise ValueError("副本文件变化，请重新生成副本")
            hashes[name]=sha(file.read_bytes())
    if hashes!=plan["hashes"]:
        raise ValueError("副本已被改动，请重新核对")
    if kind=="python":
        argv=[str(PYTHON),"-I","-S","-B","-X","utf8",str(HERE/"studio/check_unittest.py")]
    else:
        node=shutil.which("node")
        if not node:
            raise ValueError("本机未找到 Node")
        argv=[node,"--test"]
    # No API keys, proxies, agent tokens, project-defined options or shell expansion.
    env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","COMSPEC","OS","PATHEXT"}}
    scratch=folder.parent/"tmp"
    scratch.mkdir(exist_ok=False)
    env.update(TEMP=str(scratch),TMP=str(scratch),HOME=str(scratch),USERPROFILE=str(scratch),
               PATH=os.pathsep.join([str(Path(argv[0]).parent),os.path.join(env.get("SystemRoot",r"C:\Windows"),"System32")]))
    started=time.monotonic()
    process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                             env=env,cwd=folder,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    buffer=bytearray()
    def drain():
        with process.stdout as stream:
            while data:=stream.read(4096):
                buffer.extend(data)
                if len(buffer)>30000:
                    del buffer[:-30000]
    worker=threading.Thread(target=drain,daemon=True)
    worker.start()
    timeout=False
    try:
        process.wait(timeout=50)
    except subprocess.TimeoutExpired:
        timeout=True
        try:
            import psutil
            parent=psutil.Process(process.pid)
            for child in parent.children(recursive=True):
                try:
                    child.kill()
                except psutil.Error:
                    pass
        except Exception:
            pass
        process.kill()
        process.wait(timeout=8)
    worker.join(1)
    tail=bytes(buffer).decode("utf-8","replace").replace("\r\n","\n")
    tail=re.sub(r"\x1b\[[0-9;]*[a-zA-Z]","",tail).strip()
    if SECRET.search(tail):
        tail="输出可能包含凭据，已隐藏。"
    count=re.search(r"Ran (\d+) test" if kind=="python" else r"# tests (\d+)",tail)
    amount=int(count.group(1)) if count else None
    ok=not timeout and process.returncode==0 and amount is not None and amount>0
    msg="执行超时" if timeout else "测试通过" if ok else ("未发现测试" if amount==0 else "测试未通过或未识别结果")
    return {"kind":kind,"passed":ok,"code":process.returncode,"count":amount,"at":now(),
            "duration":round(time.monotonic()-started,2),"summary":msg,"output":tail[-5500:],"copy":str(folder)}
