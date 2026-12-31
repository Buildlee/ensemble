"""Opt-in offline browser + Bridge validation. Two real local CLI processes must meet."""
from datetime import datetime
from .browser import case, isolated, snap, pick, send, button, wait_for, appearance
from .fixture import setup
from .continuity import await_marker

PROGRAM = r'''
import argparse,json,sys,time,uuid
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument("--resume")
parser.add_argument("--model")
args=parser.parse_args()
r=json.loads(sys.stdin.buffer.read().decode().split("【本轮材料，JSON 数据】\n")[-1])
team={p["name"]:p["id"] for p in r["members"]}
k=next(p["name"] for p in r["members"] if p["id"]==r["you"])
here=Path(__file__).parent
identity=Path("session.txt")
if identity.exists():
    assert args.resume==identity.read_text()
else:
    assert not args.resume
    identity.write_text(uuid.uuid4().hex)
if r["stage"]=="分析需求":
    assert r["parallelLimit"]==2
    response=dict(action="dispatch",message="先同时处理接口与页面，完成后独立检查。",jobs=[
        dict(id="service",to=team["接口"],task="实现查询逻辑",files=[],after=[],writes=["service.py"]),
        dict(id="page",to=team["页面"],task="编写搜索页面",files=[],after=[],writes=["page.html"]),
        dict(id="test",to=team["审查"],task="检查联调结果",after=["service","page"],files=["service.py","page.html"],writes=[])])
elif r["stage"]=="执行分工":
    key=r["assignment"]["key"]
    if k=="审查":
        assert r["assignment"]["writes"]==[]
        assert {f["path"]:f["text"] for f in r["files"]}=={"page.html":"<p>搜索</p>","service.py":"hits = 6"}
        response=dict(action="complete",message="两份草稿均可读。")
    else:
        (here/(key+".start")).write_text(str(Path.cwd()),encoding="utf-8")
        stop=time.monotonic()+50
        while not (here/(key+".go")).exists():
            if time.monotonic()>stop:raise TimeoutError("no rendezvous")
            time.sleep(.05)
        assert (here/"page.start").exists() and (here/"service.start").exists()
        path=r["assignment"]["writes"][0]
        response=dict(action="complete",message="已完成"+k,edits=[dict(path=path,before=None,after="hits = 6" if k=="接口" else "<p>搜索</p>")])
else:
    assert r["stage"]=="核对交付" and len(r["results"])==3
    response=dict(action="finish",message="前后端已提交并完成审查。")
print(json.dumps(dict(type="result",session_id=identity.read_text(),model=args.model,result=json.dumps(response))))
'''

def run():
    root=case("parallel")
    project=root/"并行样例"
    project.mkdir()
    script=root/"parallel.py"
    script.write_text(PROGRAM,encoding="utf-8")
    with isolated(root,width=1450,height=900) as page:
        pick(page,project)
        setup(page,script)
        button(page,"team").click()
        page.locator("#memberName").fill("负责人")
        page.locator("#parallel").fill("2")
        for name in ["接口","页面","审查"]:
            button(page,"addMember").click()
            page.locator("#memberEngine").select_option(label="离线协议验证")
            page.locator("#memberName").fill(name)
            page.locator("#memberRO").set_checked(name=="审查")
        assert page.locator("#parallel").input_value()=="2"
        snap(page,root,"members")
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        send(page,"完成搜索页面与接口，两项工作完成后独立检查。")
        await_marker(page,root,"service")
        await_marker(page,root,"page")
        assert (root/"page.start").read_text("utf-8")!=(root/"service.start").read_text("utf-8")
        page.wait_for_function("()=>document.querySelector('#state').innerText.includes('2 人并行')")
        assert page.locator(".concurrent-call").count()==page.locator("#messages .typing").count()==2
        assert "接口、页面" in page.locator(".needs").first.inner_text()
        assert page.evaluate("()=>activeTime([{start:10,end:50},{start:20,end:45},{start:40,end:55},{start:70}],80)")==55
        assert page.evaluate("()=>state.queue[2].blockedBy")==["service","page"]
        snap(page,root,"working")
        appearance(page,"lang","en")
        assert "2 running together" in page.locator("#state").inner_text()
        snap(page,root,"working-en")
        appearance(page,"lang","zh-CN")
        button(page,"viewGraph").click()
        assert page.locator(".node [data-start]").count()==2
        snap(page,root,"graph")
        button(page,"viewPath").click()
        button(page,"waitPause").click()
        page.get_by_text("立即暂停",exact=True).wait_for()
        (root/"page.go").touch()
        page.wait_for_function("()=>state.turns.filter(t=>!t.end).length===1&&state.checks.length===1")
        assert page.evaluate("()=>state.queue[1].blockedBy")==["service"]
        assert page.locator("#messages .typing").count()==1
        assert "接口" in page.locator(".moment.active").inner_text()
        (root/"service.go").touch()
        paused=wait_for(root,page,"paused",12)
        assert len(paused["turns"])==3 and len(paused["drafts"])==2
        assert [j["role"] for j in paused["queue"]]==[paused["team"]["members"][-1]["id"],paused["lead"]]
        assert not list(project.iterdir())
        assert page.locator("details.timing").count()==1
    with isolated(root,width=1450,height=900) as page:
        wait_for(root,page,"paused",10)
        button(page,"pathResume").click()
        page.wait_for_function("()=>state.status!=='paused'")
        final=wait_for(root,page,"review",35)
        assert len(final["turns"])==5 and not list(project.iterdir())
        assert len(set(final["workdirs"].values()))==4
        assert final["turns"][-1]["verified"] is True
        lead,a,b,review,report=final["turns"]
        begin=lambda t:datetime.fromisoformat(t["bridgeStarted"])
        end=lambda t:datetime.fromisoformat(t["bridgeFinished"])
        assert end(lead)<=min(begin(a),begin(b)) and max(begin(a),begin(b))<min(end(a),end(b))
        assert max(end(a),end(b))<=begin(review)<end(review)<=begin(report)
        page.locator("details.timing > summary").click()
        assert page.locator(".timing-row").count()==5
        assert page.locator(".lane-track").count()==4
        assert page.locator(".call-bar").count()==5
        assert page.locator(".overlap-band").count()==4
        page.locator(".lane").filter(has_text="接口").locator(".call-bar").click()
        assert "接口" in page.locator(".call-info").inner_text()
        assert "实现查询逻辑" in page.locator(".call-info").inner_text()
        button(page,"dismiss").click()
        page.locator(".all-calls summary").click()
        assert page.locator(".timing-row:visible").count()==5
        page.locator(".call-detail").last.click()
        assert "原会话已继续" in page.locator(".call-info").inner_text()
        button(page,"dismiss").click()
        page.locator(".all-calls summary").click()
        snap(page,root,"proof")
        for w in (1300,950,650,410):
            page.set_viewport_size({"width":w,"height":855})
            page.wait_for_timeout(180)
            assert page.evaluate("()=>['body','#timeline','.timing>div'].every(s=>{const e=document.querySelector(s);return !e.clientWidth||e.scrollWidth<=e.clientWidth+2})"),w
        snap(page,root,"compact")
    print("PASS parallel rendezvous, reservations, UI counters, safe pause, restart, timing evidence and review",flush=True)

if __name__=="__main__":
    run()
