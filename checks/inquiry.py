"""Local harness, genuine Bridge sessions. Preserve gates, project identity and future teams."""
from .browser import case, isolated, pick, send, snap, wait_for
from studio.common import read
from .browser import button
from .continuity import await_marker, post
from .fixture import setup
from .workbench import CLI, fit

PROGRAM = CLI.split('if stage == "分析需求":')[0] + r'''
if stage == "分析需求":
    result = dict(action="clarify", subject="导出使用哪个时区？", message="时区会影响日历中的日期。",
                  options=["本地时区", "UTC"])
elif stage == "回答追问":
    if "日期" in request["task"]:
        assert request["pendingQuestion"]["options"] == ["本地时区", "UTC"]
    result = dict(action="response", message="时区不同可能使同一事件跨过午夜。")
elif stage == "确认需求":
    import time
    root = Path(__file__).parent
    assert request["userDecision"] == "UTC"
    (root/"reply.start").touch()
    until = time.monotonic()+40
    while not (root/"reply.go").is_file():
        if time.monotonic()>=until:
            raise TimeoutError("missing control")
        time.sleep(.1)
    result = dict(action="finish", message="采用 UTC，跨日时按 UTC 显示。只提供分析。")
else:
    raise AssertionError(stage)
print(json.dumps(dict(type="result",session_id=cache.read_text(),model=args.model,result=json.dumps(result))))
'''


def followup(page, message):
    button(page,"inquire").click()
    assert button(page,"askNow").is_disabled()
    page.locator("#followup").fill(message)
    page.locator("#followup").press("Control+Enter")
    page.locator("#drawer").wait_for(state="hidden")


def run():
    root = case("inquiry")
    project = root/"跨日提醒"
    project.mkdir()
    harness = root/"fixture.py"
    harness.write_text(PROGRAM,encoding="utf-8")
    with isolated(root) as page:
        pick(page,project)
        setup(page,harness)
        button(page,"team").click()
        button(page,"templateForm").click()
        page.locator("#templateName").fill("日程分析")
        button(page,"saveTemplate").click()
        page.locator("#template").wait_for()
        assert page.locator("#template option").count()==2
        button(page,"blankTeam").click()
        assert page.locator("#memberName").input_value()==""
        page.locator("#template").select_option(label="日程分析")
        assert page.locator("#memberName").input_value()=="单人团队"
        fit(page,["#drawerBody",".team-tools"])
        snap(page,root,"templates")
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        send(page,"讨论日程导出方案，无需修改文件。")
        first=wait_for(root,page,"waiting",45)
        button(page,"team").click()
        page.locator("#memberName").fill("新需求负责人")
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert "下轮" in page.locator("#configTeam").text_content()
        assert page.locator("#address").inner_text()=="单人团队"
        assert read(root/"library.json")["profiles"][str(project)]["members"][0]["name"]=="新需求负责人"
        page.locator('[data-act="choice"]').nth(1).click()
        page.locator("#prompt").fill("用户未发送的草稿")
        button(page,"roster").click()
        button(page,"participant").click()
        button(page,"inquire").click()
        assert button(page,"askNow").is_disabled()
        page.locator("#followup").fill("日期会有何差异？")
        snap(page,root,"question")
        button(page,"askNow").click()
        page.locator("#drawer").wait_for(state="hidden")
        page.locator('.chat[data-kind="response"]').wait_for()
        held=wait_for(root,page,"waiting",30)
        assert held["team"]==first["team"] and held["gate"]==first["gate"]
        assert held["queue"]==first["queue"] and not held["verdicts"] and not held["drafts"]
        assert held["turns"][-1]["verified"]
        assert "采用方案 B" in button(page,"confirmDecision").inner_text()
        assert page.locator("#prompt").input_value()=="用户未发送的草稿"
        snap(page,root,"answer")
        button(page,"exchangeLog").click()
        page.locator("#drawerBody").get_by_text("日期会有何差异？",exact=True).wait_for()
        assert "跨过午夜" in page.locator("#drawerBody").inner_text()
        page.keyboard.press("Escape")
        stale={"action":"inquire","id":held["id"],"role":held["lead"],"stage":"waiting",
               "generation":held["generation"],"gate":"old","message":"拒绝过期追问"}
        assert post(page,stale) is False
        button(page,"confirmDecision").click()
        await_marker(page,root,"reply")
        button(page,"team").click()
        button(page,"participant").click()
        followup(page,"说明跨日场景。")
        assert read(root/"runs"/(held["id"]+".json"))["pendingQuestion"]["role"]==held["lead"]
        (root/"reply.go").touch()
        page.locator('.chat[data-kind="response"]').nth(1).wait_for()
        review=wait_for(root,page,"review",35)
        assert len(review["verdicts"])==1 and review["verdicts"][0]["choice"]=="UTC"
        assert not review["queue"] and len(review["turns"])==4
        button(page,"viewGraph").click()
        page.locator(".node").dblclick()
        page.locator("#followup").fill("还有哪些风险？")
        button(page,"askNow").click()
        page.locator('.chat[data-kind="response"]').nth(2).wait_for()
        restored=wait_for(root,page,"review",25)
        assert restored["reviewKey"]==review["reviewKey"] and restored["report"]==review["report"]
        assert all(t["verified"] for t in restored["turns"][1:])
        assert len({(t["native"],t["session"]) for t in restored["turns"]})==1
        button(page,"review").click()
        button(page,"accept").click()
        done=wait_for(root,page,"done",20)
        assert not any(project.iterdir())
        send(page,"另一个需求，只分析时区。")
        second=wait_for(root,page,"waiting",35)
        assert second["id"]!=done["id"] and second["team"]["members"][0]["name"]=="新需求负责人"
        assert second["turns"][0]["native"]!=done["turns"][0]["native"]
        assert read(root/"runs"/(done["id"]+".json"))["status"]=="done"
    with isolated(root) as page:
        wait_for(root,page,"waiting",15)
        button(page,"team").click()
        assert page.locator("#template option").count()==2
        page.locator("#template").select_option(label="日程分析")
        assert page.locator("#memberName").input_value()=="单人团队"
    print("PASS",root.name,"waiting, running, review, stale follow-up, original sessions, new team and template after restart")


if __name__=="__main__":
    run()
