r"""Repeatable Windows measurements of the private resident set (USS).
Run using runtime\bridge\Scripts\python.exe -m checks.metrics 3
No foreground input. No prompts, path names or process arguments are logged.
"""
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
import uuid

import psutil
from studio.common import HERE,ROOT


def sample(proc, native=True):
    totals = dict(window=0, webview=0, worker=0, child=0)
    missed = 0
    try:
        children=proc.children(recursive=True)
    except psutil.NoSuchProcess:
        return None
    all_processes=[proc,*children]
    for p in all_processes:
        try:
            name=p.name().lower()
            group=("window" if native and p.pid==proc.pid else "webview" if native and name=="msedgewebview2.exe"
                   else "worker" if name in ("python.exe","pythonw.exe") else "child")
            totals[group]+=p.memory_full_info().uss
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            missed+=1
    return dict(**totals,total=sum(totals.values()),missed=missed)


def mib(n):
    return round(n/1048576,1)


def collect():
    check=uuid.uuid4().hex
    out=ROOT/"work/workbench-checks"/check
    phase=out/"phase.txt"
    t0=time.perf_counter()
    proc=subprocess.Popen([HERE/"Ensemble.exe","--measure",check],cwd=HERE,creationflags=subprocess.CREATE_NO_WINDOW)
    task=psutil.Process(proc.pid)
    data={}
    started=None
    while proc.poll() is None:
        t=time.perf_counter()-t0
        if t>50: raise TimeoutError("native application")
        try:
            step=phase.read_text("utf-8").strip()
        except (PermissionError, FileNotFoundError):
            step=""
        if step and started is None:started=t
        if step in ("idle","minimized","restored"):
            record=sample(task)
            if record:data.setdefault(step,[]).append(record)
        time.sleep(.10 if started else .025)
    if proc.wait()!=0:
        raise RuntimeError((out/"error.txt").read_text("utf-8")[:240])
    assert started is not None
    results={"ready_ms":round(started*1000)}
    for step in ("idle","minimized","restored"):
        rows=data[step]
        assert len(rows)>=3,step
        for key in ("total","window","webview","worker","child"):
            results[step+"_"+key]=mib(statistics.median(r[key] for r in rows))
        results[step+"_unreadable"]=max(r["missed"] for r in rows)
    (out/"metrics.json").write_text(json.dumps(dict(summary=results,samples=data)),"utf-8")
    return check,results


def main():
    count=int(sys.argv[1]) if len(sys.argv)>1 else 3
    assert 1<=count<=7
    runs={}
    for i in range(count):
        check,results=collect()
        runs[check]=results
        print("sample",check,results["ready_ms"],results["idle_total"],results["minimized_total"],flush=True)
    report={key:statistics.median(r[key] for r in runs.values()) for key in results}
    print(json.dumps(report))


if __name__=="__main__":
    main()
