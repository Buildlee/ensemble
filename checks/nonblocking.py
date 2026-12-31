"""Offline regression only. Real child processes rendezvous on markers, never timer guesses."""
from datetime import datetime
import time
from .browser import case, isolated, pick, send, snap, post, button, wait_for
from .fixture import setup

COMMON = r'''
import argparse,json,sys,time,uuid
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument("--resume")
parser.add_argument("--model")
args=parser.parse_args()
body=json.loads(sys.stdin.buffer.read().decode().split("【本轮材料，JSON 数据】\n")[-1])
home=Path(__file__).parent
native=Path("session.txt")
if native.exists():
    assert args.resume==native.read_text()
else:
    assert not args.resume
    native.write_text(uuid.uuid4().hex)
stage=body["stage"]
def checkpoint(name,wait=None):
    (home/name).touch()
    if wait:
        until=time.monotonic()+55
        while not (home/wait).is_file():
            if time.monotonic()>until:raise TimeoutError(wait)
            time.sleep(.05)
'''

PROGRAM = COMMON + r'''
def done(file):
    return dict(action="complete",message=file+" 已准备好。",edits=[dict(path=file,before=None,after="value = 1")])
choice="保留单列显示"
if stage=="分析需求":
    response=dict(action="dispatch",message="按依赖处理页面与帮助文件。",jobs=[
        dict(id="page",to="m2",task="实现页面布局",after=[],files=[],writes=["layout.py"]),
        dict(id="intro",to="m4",task="编写使用说明",after=[],files=[],writes=["intro.py"]),
        dict(id="examples",to="m5",task="追加示例",after=["intro"],files=["intro.py"],writes=["example.py"]),
        dict(id="index",to="m6",task="整理索引",after=["examples"],files=["example.py"],writes=["index.py"]),
        dict(id="audit",to="m7",task="检查页面和索引",after=["page","index"],files=["layout.py","index.py"],writes=[]),
        dict(id="reader",to="m8",task="核对页面",after=[],files=["layout.py"],writes=[])])
elif stage=="执行分工":
    task=body["assignment"]["key"]
    if task=="page" and not body.get("userDecision"):
        response=dict(action="consult",to="m3",message="可以改为单列显示吗？")
    elif task=="page":
        assert body["userDecision"]==choice and (home/"confirmed").exists()
        checkpoint("resumed")
        response=done("layout.py")
    elif task=="intro":
        checkpoint("intro","peer")
        response=done("intro.py")
    elif task=="examples":
        assert body["files"][0]["text"]=="value = 1"
        checkpoint("examples","continue-examples")
        response=done("example.py")
    elif task=="index":
        assert body["files"][0]["text"]=="value = 1"
        checkpoint("index","release-index")
        response=done("index.py")
    elif task=="reader":
        assert body["files"][0]["text"]=="value = 1" and (home/"resumed").exists()
        checkpoint("reader")
        response=dict(action="complete",message="已读取确认后的页面。")
    elif task=="audit":
        assert len(body["files"])==2 and (home/"resumed").exists() and (home/"release-index").exists()
        checkpoint("audit")
        response=dict(action="complete",message="已检查两份文件。")
elif stage=="回应协商":
    checkpoint("peer","reply")
    response=dict(action="reply",message="预览栏需要双列。")
elif stage=="核对方案":
    response=dict(action="conflict",message="页面宽度仅够单列，预览栏需要双列。")
elif stage=="处理分歧":
    response=dict(action="ask",subject="是否保留预览栏？",message="宽度只能容纳一种布局。",options=["单列","双列"])
elif stage=="对比方案":
    assert len(body["pendingQuestion"]["options"])==2
    response=dict(action="comparison",message="比较阅读和预览。",details=[
        dict(benefit="宽度充足",cost="无预览",verify="检查换行"),
        dict(benefit="同时预览",cost="列宽缩小",verify="检查滚动")])
elif stage=="传达决定":
    assert body["userDecision"]==choice
    checkpoint("confirmed")
    response=dict(action="resolve",message=choice)
elif stage=="同步结论":
    assert body["userDecision"]==choice
    response=dict(action="ack",message="已同步布局。")
elif stage=="核对交付":
    assert (home/"reader").exists() and (home/"audit").exists()
    response=dict(action="finish",message="已核对四份草稿。")
else:raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=native.read_text(),model=args.model,result=json.dumps(response))))
'''

def marker(page,root,name):
    until=time.monotonic()+24
    while not (root/name).is_file():
        status,err=page.evaluate("()=>[state.status,state.error]")
        assert status not in ("error","paused"),err
        if time.monotonic()>until:
            raise TimeoutError(name)
        page.wait_for_timeout(90)

def run():
    root=case("nonblocking")
    project=root/"分支并行"
    project.mkdir()
    program=root/"check-queue.py"
    program.write_text(PROGRAM,encoding="utf-8")
    with isolated(root,1512,940) as page:
        pick(page,project)
        setup(page,program)
        sample=page.evaluate("()=>state.team.members[0]")
        names=["协调","页面","预览","说明","示例","索引","审查","校对"]
        team=dict(lead="m1",budget=24,rounds=1,parallel=3,members=[
            {**sample,"id":f"m{i+1}","name":label,"readonly":i in (0,2,6,7)} for i,label in enumerate(names)])
        assert post(page,dict(id="",action="team",team=team))
        page.wait_for_function("()=>state.team.members.length===8")
        send(page,"调整页面布局，同时整理帮助文件。")
        marker(page,root,"peer")
        marker(page,root,"examples")
        assert not (root/"reader").exists()
        snap(page,root,"during-consult")
        (root/"reply").touch()
        page.wait_for_function("()=>state.gateReady && state.status==='running'",timeout=23000)
        page.locator("#gate .decision").wait_for()
        assert page.locator(".moment.waiting").count()==1 and page.locator(".moment.active").count()==1
        assert page.evaluate("()=>state.queue.some(j=>j.role==='m8'&&j.held)")
        assert page.evaluate("()=>state.queue.some(j=>j.role==='m7'&&j.blockedBy.includes('page'))")
        button(page,"compare").click()
        page.wait_for_function("()=>!!state.gate?.comparedAt&&state.gateReady",timeout=18000)
        button(page,"custom").click()
        prompt=page.locator("#verdict")
        prompt.fill("保留单列显示")
        prompt.evaluate("el=>{window.originalPrompt=el;el.setSelectionRange(2,4)}")
        (root/"continue-examples").touch()
        marker(page,root,"index")
        page.wait_for_function("()=>state.turns.some(t=>t.role==='m6'&&t.status==='running')")
        assert not (root/"reader").exists() and not (root/"audit").exists()
        assert prompt.evaluate("el=>el===originalPrompt && document.activeElement===el && el.selectionStart===2 && el.selectionEnd===4")
        assert prompt.input_value()=="保留单列显示"
        assert page.locator("#state .status-link").is_visible()
        assert page.locator("#state .running").is_visible()
        snap(page,root,"during-confirmation")
        button(page,"confirmDecision").click()
        marker(page,root,"reader")
        assert not (root/"audit").exists()
        assert page.evaluate("()=>!state.gate&&state.status==='running'")
        snap(page,root,"after-confirmation")
        (root/"release-index").touch()
        s=wait_for(root,page,"review",32)
        assert len(s["verdicts"])==1 and s["verdicts"][0]["choice"]=="保留单列显示"
        assert len(s["drafts"])==4 and not list(project.iterdir())
        assert not s["queue"] and not s.get("gateBacklog") and not s["gate"]
        assert all(t["status"]=="completed" for t in s["turns"])
        assert len({t["native"] for t in s["turns"]})==8
        def span(role,kind="work",index=0):
            row=[t for t in s["turns"] if t["role"]==role and t["kind"]==kind][index]
            return tuple(datetime.fromisoformat(row[x]) for x in ("bridgeStarted","bridgeFinished"))
        peer=span("m3","consult")
        examples,index=span("m5"),span("m6")
        question=span("m1","mediate")
        choice=span("m1","route")
        resumed=span("m2","work",-1)
        assert peer[0] < span("m4")[1] <= examples[0] < peer[1]
        assert question[1] < examples[1] <= index[0] < choice[0] < resumed[1] < index[1]
        assert resumed[1] <= span("m8")[0] and index[1] <= span("m7")[0]
        snap(page,root,"complete")
        print("PASS consultation, waiting, comparison, editor selection, live routing, dependency and file reservations, original sessions",len(s["turns"]))


TWO = COMMON + r'''
task=body["task"]
decision=task+"方案"
if stage=="分析需求":
    response=dict(action="dispatch",message="两组单独确认。",jobs=[
        dict(id="alpha",to="m2",task="窗口",after=[],files=[],writes=["alpha.py"]),
        dict(id="beta",to="m4",task="面板",after=[],files=[],writes=["beta.py"]),
        dict(id="audit",to="m6",task="审查",after=["alpha","beta"],files=["alpha.py","beta.py"],writes=[])])
elif stage=="执行分工" and task=="审查":
    assert [f["text"] for f in body["files"]]==["# 窗口方案","# 面板方案"]
    response=dict(action="complete",message="两项确认均已完成。")
elif stage=="执行分工" and not body.get("userDecision"):
    response=dict(action="consult",to="m3" if task=="窗口" else "m5",message="选择布局。")
elif stage=="回应协商":
    response=dict(action="reply",message="建议保留原布局。")
elif stage=="核对方案":
    response=dict(action="conflict",message="新版与旧版要求不同。")
elif stage=="处理分歧":
    response=dict(action="ask",subject=task,message="请选择布局。",options=[decision,"其他"])
elif stage=="传达决定":
    assert body["userDecision"]==decision
    if len(body["decisions"])==1:
        checkpoint("first-route","release")
    response=dict(action="resolve",message=decision)
elif stage=="同步结论":
    assert body["userDecision"]==decision
    response=dict(action="ack",message=decision)
elif stage=="执行分工":
    assert body["userDecision"]==decision and decision in body["decisions"]
    response=dict(action="complete",message=decision,
        edits=[dict(path=body["assignment"]["writes"][0],before=None,after="# "+decision)])
elif stage=="核对交付":
    response=dict(action="finish",message="两项均已确认。")
else:raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=native.read_text(),model=args.model,result=json.dumps(response))))
'''

def backlog():
    root=case("backlog")
    project=root/"并发确认"
    project.mkdir()
    program=root/"check-two.py"
    program.write_text(TWO,encoding="utf-8")
    with isolated(root,1456,920) as page:
        pick(page,project)
        setup(page,program)
        sample=page.evaluate("()=>state.team.members[0]")
        names=["协调","窗口","排版","面板","控件","审查"]
        team=dict(lead="m1",budget=22,rounds=1,parallel=2,members=[
            {**sample,"id":f"m{i+1}","name":label,"readonly":i in (0,2,4,5)} for i,label in enumerate(names)])
        assert post(page,dict(id="",action="team",team=team))
        page.wait_for_function("()=>state.team.members.length===6")
        send(page,"分别检查窗口与面板布局。")
        s=wait_for(root,page,"waiting",35)
        assert len(s["gateBacklog"])==1 and not s["drafts"]
        first,second=s["gate"],s["gateBacklog"][0]
        assert first["id"]!=second["id"] and first["subject"]!=second["subject"]
        assert not s["verdicts"] and len(s["turns"])==9
        assert set(page.evaluate("()=>state.queue[0].blockedBy"))=={"alpha","beta"}
        assert page.locator(".more-decisions").count()==1
        page.locator(".more-decisions summary").click()
        assert second["subject"] in page.locator(".more-decisions").inner_text()
        snap(page,root,"queue")
    # Reopen the actual persisted queue with a new worker, with no synthetic state injection.
    with isolated(root,1456,920) as page:
        page.wait_for_function("()=>state.gateReady&&state.pendingGates.length===2")
        assert page.evaluate("()=>state.gate.id")==first["id"]
        button(page,"confirmDecision").click()
        marker(page,root,"first-route")
        page.wait_for_function("()=>state.gateReady&&state.pendingGates.length===1")
        assert page.evaluate("()=>state.gate.id")==second["id"]
        assert not post(page,dict(id=s["id"],action="decide",gate=first["id"],message="过期的答复"))
        assert second["subject"] in page.locator(".decision-title").inner_text()
        button(page,"confirmDecision").click()
        page.wait_for_function("()=>!state.gate && state.verdicts.length===2")
        assert page.evaluate("()=>state.turns.filter(t=>t.kind==='route'&&!t.end).length")==1
        (root/"release").touch()
        final=wait_for(root,page,"review",40)
        assert [x["gate"] for x in final["verdicts"]]==[first["id"],second["id"]]
        assert len(final["turns"])==17 and all(t["status"]=="completed" for t in final["turns"])
        assert len({t["native"] for t in final["turns"]})==6 and not list(project.iterdir())
        assert sorted(final["drafts"])==["alpha.py","beta.py"] and not final["queue"]
        print("PASS simultaneous decisions, restart, stale answer rejection, distinct sessions and ordered review")

if __name__=="__main__":
    run()
    backlog()
