"""Observe the isolated training project during a real three-member workflow.
The browser is a headless test harness, so its memory is intentionally excluded.
"""
import json
import re
import shutil
import subprocess
import time

import psutil

from .metrics import mib
from studio.common import HERE, ROOT


def main():
    exe=shutil.which("python")
    assert exe, "Python with Playwright is required on PATH"
    task=subprocess.Popen([exe,"-u","-m","checks.continuity"],cwd=HERE,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    first=task.stdout.readline().decode("utf-8","replace").strip()
    print(first,flush=True)
    key=first.split(" ")[-1]
    assert re.fullmatch("[a-f0-9]{32}",key),first
    host=psutil.Process(task.pid)
    out=ROOT/"work/workbench-checks"/key
    data=[]
    while task.poll() is None:
        try:
            direct=host.children()
        except psutil.NoSuchProcess:break
        for p in direct:
            try:
                if p.name().lower()!="python.exe":continue
                args=p.cmdline()
                if not ("worker.py" in args and args[-2:]==["--verify",key]):continue
                runtime,agents=0,0
                for part in [p,*p.children(recursive=True)]:
                    try:
                        worker="worker.py" in part.cmdline()
                        usage=part.memory_full_info().uss
                        if worker:runtime+=usage
                        else:agents+=usage
                    except psutil.NoSuchProcess:continue
                if runtime:data.append((runtime,agents))
            except psutil.NoSuchProcess:continue
        time.sleep(.12)
    text=task.stdout.read().decode("utf-8","replace")
    print(text[-1000:],flush=True)
    assert task.wait()==0 and "PASS" in text,text[-200:]
    assert len(data)>15 and any(a>0 for _,a in data)
    res=dict(worker_peak=mib(max(r for r,_ in data)),agent_peak=mib(max(a for _,a in data)),
             combined_peak=mib(max(r+a for r,a in data)),samples=len(data))
    (out/"runtime.json").write_text(json.dumps({"summary":res,"samples":data}),encoding="utf-8")
    print(json.dumps(res))


if __name__=="__main__":
    main()
