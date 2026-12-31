"""Offline end-to-end test. Local CLI transcripts exercise the real Agent Bridge transport."""
import json
import time
from pathlib import Path

from .browser import case, decide, isolated, pick, send, snap, wait_for
from studio.common import read
from .browser import button, post, appearance
from .fixture import setup

# Hold a reply until the browser has sent a supplement and requested a safe pause.
# The second hold simulates a user message arriving as the lead prepares a report.
PROGRAM = r'''
import argparse, json, sys, time, uuid
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("--resume")
parser.add_argument("--model")
args = parser.parse_args()
request = json.loads(sys.stdin.buffer.read().decode().split("【本轮材料，JSON 数据】\n")[-1])
me = request["you"]
cache = Path("actor-" + me + ".txt")
if cache.exists():
    assert args.resume == cache.read_text()
else:
    assert not args.resume
    cache.write_text(uuid.uuid4().hex)
assert args.model == "fixture/local"
stage = request["stage"]
team = {p["name"]: p["id"] for p in request["members"]}
def hold(tag):
    root = Path(__file__).parent
    (root / (tag + ".start")).touch()
    until = time.monotonic() + 35
    while not (root / (tag + ".go")).is_file():
        if time.monotonic() >= until:
            raise TimeoutError(tag)
        time.sleep(.1)

if stage == "分析需求":
    response = dict(action="dispatch", message="将时间格式和日程预览分别交给两名成员。", jobs=[
        dict(to=team["日期格式"], task="确定日期格式并生成 date_format.py"),
        dict(to=team["日程预览"], task="按确认结果生成 preview.py")])
elif stage == "执行分工":
    if me == team["日期格式"] and not request.get("userDecision"):
        response = dict(action="consult",to=team["日程预览"],message="日期采用 YYYY-MM-DD，可以直接显示吗？")
    else:
        assert "保留年份" in request["supplements"]
        assert "统一采用 YYYY-MM-DD" in request["decisions"]
        path = "date_format.py" if me == team["日期格式"] else "preview.py"
        body = ("def iso(day):\n    return day.isoformat()\n" if path == "date_format.py" else
                "from date_format import iso\n\ndef show(day):\n    return iso(day)\n")
        response = dict(action="complete", message="已使用含年份的日期格式。",edits=[dict(path=path,before=None,after=body)])
elif stage == "回应协商":
    hold("peer")
    response = dict(action="reply",message="日程预览要用斜线日期，与当前要求冲突。")
elif stage == "核对方案":
    assert "保留年份" in request["supplements"]
    response = dict(action="conflict",message="日程显示使用斜线，数据规范要求短横线，需要统一。")
elif stage == "处理分歧":
    response = dict(action="ask",message="日期统一使用哪种分隔符？",options=["YYYY-MM-DD","YYYY/MM/DD"])
elif stage == "对比方案":
    assert request["pendingQuestion"]["options"] == ["YYYY-MM-DD", "YYYY/MM/DD"]
    assert "保留两位月份" in request["supplements"]
    response = dict(action="comparison",message="短横线符合现有数据规范，斜线与当前显示习惯一致。", details=[
        dict(benefit="可直接读写原数据", cost="要改日程预览", verify="用已有导出样本核对页面"),
        dict(benefit="保留预览格式", cost="需要更新数据规范", verify="检查导入和导出能否往返")])
elif stage == "传达决定":
    assert request["userDecision"] == "统一采用 YYYY-MM-DD"
    response = dict(action="resolve",message="日期与日程均使用短横线。")
elif stage == "同步结论":
    response = dict(action="ack",message="已收到决定，按短横线显示。")
elif stage == "核对交付":
    hold("report")
    response = dict(action="finish",message="两个文件已提交，等待验收。")
elif stage == "处理补充":
    assert "核对两处格式" in request["supplements"]
    response = dict(action="finish",message="已核对两处格式，均保留年份并采用短横线。")
else:
    raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=cache.read_text(),model=args.model,result=json.dumps(response))))
'''


def await_marker(page, root, key):
    until = time.monotonic() + 65
    marker = root/(key+".start")
    while not marker.is_file():
        if time.monotonic() > until:
            raise TimeoutError(key)
        page.wait_for_timeout(150)


def run(desktop=True):
    root = case("continuity")
    project = root / "日程示例"
    project.mkdir()
    harness = root / "agent.py"
    harness.write_text(PROGRAM, encoding="utf-8")
    with isolated(root,desktop=desktop) as page:
        pick(page, project)
        setup(page, harness)
        button(page, "team").click()
        page.locator("#memberName").fill("任务协调")
        for name in ("日期格式", "日程预览"):
            button(page, "addMember").click()
            page.locator("#memberEngine").select_option(label="离线协议验证")
            page.locator("#memberName").fill(name)
            page.locator("#memberRO").uncheck()
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        send(page, "统一日期格式与日程预览，两边直接协商。")
        await_marker(page,root,"peer")
        send(page,"保留年份")
        button(page,"waitPause").click()
        page.get_by_text("立即暂停",exact=True).wait_for()
        button(page,"waitPause").click()
        page.get_by_text("立即暂停",exact=True).wait_for(state="hidden")
        button(page,"waitPause").click()
        page.get_by_text("立即暂停",exact=True).wait_for()
        (root/"peer.go").touch()
        paused = wait_for(root,page,"paused",40)
        assert [j["kind"] for j in paused["queue"]] == ["debate","work","summary"]
        assert paused["notes"] == ["保留年份"] and not list(project.iterdir())
        assert paused["turns"][-1]["action"]=="reply"
        snap(page,root,"pause")
    with isolated(root,desktop=desktop) as page:
        wait_for(root,page,"paused",15)
        button(page,"pathResume").click()
        page.wait_for_timeout(1800)
        waiting = wait_for(root,page,"waiting",75)
        assert [j["kind"] for j in waiting["queue"]] == ["work","summary"]
        assert waiting["gate"]["kind"]=="ask"
        assert not list(project.iterdir())
        page.locator('#timeline .moment.waiting').wait_for()
        button(page,"dialogueLog").click()
        conversation=page.locator("#drawerBody").inner_text()
        assert "YYYY-MM-DD" in conversation and "斜线日期" in conversation and "需要统一" in conversation
        page.keyboard.press("Escape")
        button(page,"viewGraph").click()
        page.locator(".wire-tag").wait_for()
        snap(page,root,"graph")
        button(page,"viewPath").click()
        appearance(page,"theme","light")
        snap(page,root,"waiting-light")
        appearance(page,"theme","dark")
        for width,height in [(1440,900),(1100,760),(860,740),(710,760),(420,780)]:
            page.set_viewport_size({"width":width,"height":height})
            if width<=850:
                button(page,"mobileMap").click()
            snap(page,root,"waiting-"+str(width))
            for sel in ("main","#timeline",".map-head",".route-wrap","#bottom"):
                size=page.locator("html "+sel).evaluate("e=>[e.clientWidth,e.scrollWidth]")
                assert size[0]>0 and size[1]<=size[0]+2, (width,sel,size)
            area=page.locator("#timeline").bounding_box()
            current=page.locator("#timeline .moment.waiting").bounding_box()
            assert area["y"]<=current["y"] and area["y"]+area["height"]>=current["y"]+current["height"], (width,area,current)
        button(page,"gateFocus").click()
        page.locator("#gate [data-act=choice]").first.wait_for()
        page.set_viewport_size({"width":1440,"height":900})
        assert post(page,{"id":waiting["id"],"action":"decide","gate":"stale","message":"不生效"}) is False
        choice="统一采用 YYYY-MM-DD"
        gate=waiting["gate"]["id"]
        key=waiting["id"]
        assert post(page,{"id":key,"action":"supplement","gate":"过期","message":"无效补充"}) is False
        send(page,"保留两位月份")
        added=read(root/"runs"/(key+".json"))
        assert added["status"]=="waiting" and not added["verdicts"] and added["gate"]["id"]==gate
        assert added["notes"]==["保留年份","保留两位月份"] and added["queue"]==waiting["queue"]
        button(page,"compare").click()
        page.locator(".comparison").wait_for(timeout=35000)
        compared=wait_for(root,page,"waiting",20)
        assert compared["queue"]==waiting["queue"] and compared["gate"]["id"]==gate
        assert "短横线" in compared["gate"]["comparison"] and not compared["verdicts"]
        assert "需要更新数据规范" in page.locator(".comparison").inner_text()
        snap(page,root,"compare")
        if desktop:
            choices=page.locator("#gate [data-option]")
            choice_text=choices.all_inner_texts()
            assert len(choice_text)==len(compared["gate"]["options"])+1 and choice_text[-1]=="自定义"
            selection=choices.evaluate_all("els=>els.map(b=>[b.dataset.option,b.getAttribute('aria-pressed')])")
            decision=page.locator("#gate .comparison p").inner_text()
            draft=page.locator("#prompt")
            draft.fill("返回")
            appearance(page,"lang","en")
            assert draft.input_value()=="返回"
            assert choices.all_inner_texts()==choice_text[:-1]+["Custom"]
            assert choices.evaluate_all("els=>els.map(b=>[b.dataset.option,b.getAttribute('aria-pressed')])")==selection
            assert page.locator(".impact>div>span:first-child").evaluate_all(
                "els=>els.length===6&&els.every(n=>n.scrollWidth<=n.clientWidth+1&&n.clientHeight<=n.parentElement.clientHeight)")
            assert page.locator("#gate .comparison p").inner_text()==decision
            assert "Decision needed" in page.locator("#state").inner_text()
            snap(page,root,"compare-en")
            appearance(page,"lang","zh-CN")
            assert draft.input_value()=="返回"
            assert choices.all_inner_texts()==choice_text
            draft.fill("")
            after=read(root/"runs"/(compared["id"]+".json"))
            assert compared["gate"]==after["gate"] and compared["queue"]==after["queue"]
            assert len(compared["turns"])==len(after["turns"])
        blocks=page.locator(".comparison .impact")
        assert blocks.count()==2
        assert blocks.nth(0).bounding_box()["x"] < blocks.nth(1).bounding_box()["x"]
        assert page.locator(".comparison").evaluate("el=>el.scrollHeight<=el.clientHeight+2")
        button(page,"exchangeLog").click()
        assert "用已有导出样本核对页面" in page.locator("#drawerBody").inner_text()
        page.keyboard.press("Escape")
        page.set_viewport_size({"width":390,"height":704})
        button(page,"mobileChat").click()
        snap(page,root,"compare-phone")
        assert blocks.nth(0).bounding_box()["y"] < blocks.nth(1).bounding_box()["y"]
        for sel in ("#stream",".comparison",".decision","#inputBox"):
            assert page.locator(sel).evaluate("el=>el.scrollWidth<=el.clientWidth+2"),sel
        page.set_viewport_size({"width":1440,"height":900})
        decide(page,choice)
        assert post(page,{"id":waiting["id"],"action":"decide","gate":waiting["gate"]["id"],"message":choice}) is False
        await_marker(page,root,"report")
        send(page,"核对两处格式")
        (root/"report.go").touch()
        done=wait_for(root,page,"review",60)
        assert done["turns"][-2]["action"]=="interim"
        assert done["report"].startswith("已核对两处格式")
        assert len(done["verdicts"])==1 and not done["queue"]
        assert set(done["drafts"])=={"date_format.py","preview.py"} and not list(project.iterdir())
        for p in done["team"]["members"]:
            rows=[r for r in done["turns"] if r["role"]==p["id"]]
            assert len(rows)>=2 and len({(r["session"],r["native"]) for r in rows})==1
            assert all(r.get("verified") for r in rows[1:])
        assert post(page,{"id":done["id"],"action":"accept","key":"old","path":str(project)}) is False
        assert not list(project.iterdir())
        if desktop:
            appearance(page,"lang","en")
            snap(page,root,"review-en")
            appearance(page,"lang","zh-CN")
        button(page,"pathReview").click()
        button(page,"accept").click()
        final=wait_for(root,page,"done",30)
        snap(page,root,"accepted")
        assert post(page,{"id":done["id"],"action":"accept","key":done["reviewKey"],"path":str(project)}) is False
        assert all((project/n).read_text("utf-8")==e["after"] for n,e in final["drafts"].items())
        assert all(t["status"]=="completed" for t in final["turns"])
    saved=read(root/"runs"/(final["id"]+".json"))
    assert saved==final and len({t["task"] for t in final["turns"]})==len(final["turns"])
    assert read(root/"library.json")["history"][0]["status"]=="done"
    print("PASS collaboration",root.parent.name,len(final["turns"]),"calls, native session resume, negotiation, pause, restart, decisions and acceptance")


if __name__=="__main__":
    run()
