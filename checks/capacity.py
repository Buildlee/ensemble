"""Exercise the configured ceiling with separate local processes. No model requests."""
from datetime import datetime
from .browser import case, isolated, pick, send, snap, post, button, wait_for
from .fixture import setup

PROGRAM = r'''
import argparse,json,sys,time,uuid
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("--resume")
p.add_argument("--model")
args=p.parse_args()
body=json.loads(sys.stdin.buffer.read().decode("utf-8").split("【本轮材料，JSON 数据】\n")[-1])
name=body["you"]
home=Path(__file__).parent
native=Path("current-session.txt")
if native.exists():
    assert args.resume==native.read_text()
else:
    assert not args.resume
    native.write_text(uuid.uuid4().hex)
stage=body["stage"]
sources=[f"part{i}.py" for i in range(8)]
if stage=="分析需求":
    assert body["parallelLimit"]==8
    jobs=[dict(id=f"j{i}",to=f"m{i+2}",task=f"生成第 {i+1} 份文件",files=[],writes=[path],after=[])
          for i,path in enumerate(sources)]
    jobs.append(dict(id="patch",to="m10",task="整合第 1 份文件",files=sources[:1],after=["j0"],writes=sources[:1]))
    jobs.append(dict(id="audit",to="m11",task="核验八份文件",files=sources,writes=[],after=[j["id"] for j in jobs]))
    response=dict(action="dispatch",message="八个成员分别编辑文件，完成后整合并审查。",jobs=jobs)
elif stage=="执行分工":
    task=body["assignment"]["key"]
    if task=="audit":
        assert len(body["files"])==8
        assert [r["text"] for r in body["files"]]==["value = 99"]+[f"value = {i}" for i in range(1,8)]
        response=dict(action="complete",message="已复核八份文件。")
    elif task=="patch":
        assert body["files"][0]["text"]=="value = 0"
        response=dict(action="complete",message="已整合。",
            edits=[dict(path=sources[0],before="value = 0",after="value = 99")])
    else:
        number=int(task[1:])
        (home/(task+".started")).write_text(str(Path.cwd()),encoding="utf-8")
        until=time.monotonic()+45
        while not (home/"release").is_file():
            if time.monotonic()>until:raise TimeoutError("rendezvous")
            time.sleep(.05)
        assert len(list(home.glob("j*.started")))==8
        time.sleep((7-number)*.03)
        response=dict(action="complete",message="已写入草稿。",
            edits=[dict(path=sources[number],before=None,after=f"value = {number}")])
elif stage=="核对交付":
    assert body["results"][-1][0]=="m11"
    response=dict(action="finish",message="八份草稿完成，已核对。")
else:
    raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=native.read_text(),model=args.model,result=json.dumps(response))))
'''

def run():
    root=case("capacity")
    project=root/"多进程测试"
    project.mkdir()
    program=root/"capacity.py"
    program.write_text(PROGRAM,encoding="utf-8")
    with isolated(root,1504,970) as page:
        pick(page,project)
        setup(page,program)
        sample=page.evaluate("()=>state.team.members[0]")
        assert sample["model"]=="fixture/local"
        names=["协调"]+[f"成员 {i}" for i in range(1,9)]+["整合","审查"]
        team=dict(lead="m1",budget=9,rounds=1,parallel=8,members=[
            {**sample,"id":f"m{i+1}","name":label,"readonly":i in (0,10)} for i,label in enumerate(names)])
        assert post(page,dict(id="",action="team",team=team))
        page.wait_for_function("()=>state.team.parallel===8")
        send(page,"分别生成 8 个文件，整合后核对。")
        page.wait_for_function("()=>state.status==='error'||state.turns.filter(t=>t.status==='running').length===8",timeout=25000)
        assert page.evaluate("()=>state.status")== "running"
        for _ in range(100):
            if len(list(root.glob("j*.started")))==8:
                break
            page.wait_for_timeout(100)
        names={f.read_text("utf-8") for f in root.glob("j*.started")}
        assert len(names)==8
        assert page.locator(".concurrent-call").count()==8
        assert page.locator("#messages .typing").count()==8
        assert page.evaluate("()=>state.queue.filter(j=>j.blockedBy?.length).length")==2
        assert page.evaluate("()=>state.turns.length===state.allowance")
        snap(page,root,"capacity")
        (root/"release").touch()
        s=wait_for(root,page,"paused",25)
        assert len(s["drafts"])==8 and len(s["turns"])==9 and s["allowance"]==9
        assert not list(project.iterdir()) and len(s["queue"])==3 and "上限" in s["error"]
        assert all(t["status"]=="completed" for t in s["turns"])
        writes=s["turns"][1:9]
        shared=(min(datetime.fromisoformat(t["bridgeFinished"]) for t in writes)-
                max(datetime.fromisoformat(t["bridgeStarted"]) for t in writes)).total_seconds()
        assert shared>0,shared
        button(page,"pathResume").click()
        page.wait_for_function("()=>state.status!=='paused'")
        done=wait_for(root,page,"review",35)
        assert len(done["turns"])==12 and done["allowance"]==18
        assert len(done["drafts"])==8 and done["drafts"]["part0.py"]["after"]=="value = 99"
        assert len(set(done["workdirs"].values()))==11
        assert len({t["native"] for t in done["turns"]})==11
        assert done["turns"][-1]["verified"] and not list(project.iterdir())
        assert "最多 8 人" in page.locator("details.timing > summary").inner_text()
        print("PASS capacity eight simultaneous local CLI processes, 11 sessions, exact call cap, resumed integration, review; overlap",round(shared,3))

if __name__=="__main__":
    run()
