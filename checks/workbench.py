"""Exercise project choice, confirmation, attachments, and file review in an isolated desktop."""
from .browser import case, isolated, pick, snap, wait_for
from studio.common import read
from .browser import button
from .browser import post
from .attachments import file_input
from .fixture import setup

CLI = r'''
import argparse, json, sys, uuid
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument("--model")
parser.add_argument("--resume")
args = parser.parse_args()
request = json.loads(sys.stdin.buffer.read().decode().split("【本轮材料，JSON 数据】\n")[-1])
actor = request["you"]
cache = Path("sid-" + actor + ".txt")
if cache.is_file():
    assert args.resume == cache.read_text()
else:
    assert not args.resume
    cache.write_text(uuid.uuid4().hex)
stage = request["stage"]
if stage == "分析需求":
    result = dict(action="clarify", message="导出的时间使用哪个时区？选定后会统一文件和预览的时间。",
                  options=["本地时区", "协调世界时 (UTC)"], impacts=["便于查看本地日程", "跨时区导入不会改变含义"])
elif stage == "确认需求":
    assert request["userDecision"] == "协调世界时 (UTC)"
    assert request["supplements"] == ["导出记录保留日期。"]
    assert request["attachments"][0]["text"] == "keep date"
    dest = next(p for p in request["members"] if p["name"] == "导出模块")["id"]
    result = dict(action="dispatch", message="根据确认结果生成导出模块。",
                  jobs=[dict(to=dest, task="实现 UTC 导出", files=["export.py"])])
elif stage == "执行分工":
    assert actor != request["lead"]
    content = request["files"][0]["text"]
    if "to_utc" in content:
        assert "标记返回类型" in request["task"] and "差异视图" in request["task"]
        edit = dict(path="export.py", before="def to_utc(d):", after="def to_utc(d) -> str:")
    else:
        assert "placeholder" in content
        edit = dict(path="export.py", before="# placeholder",
                    after="from datetime import timezone\n\ndef to_utc(d):\n    return d.astimezone(timezone.utc).isoformat()")
    result = dict(action="complete", message="导出时间使用 UTC 并保留日期。", edits=[edit])
elif stage == "核对交付":
    result = dict(action="finish", message="已核对导出内容。项目测试尚未运行。")
else:
    raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=cache.read_text(),model=args.model,result=json.dumps(result))))
'''


def fit(page, selectors):
    for sel in selectors:
        width = page.locator(sel).evaluate("el=>[el.clientWidth,el.scrollWidth]")
        assert width[0] > 0 and width[1] <= width[0]+2, (sel, width)


def run():
    root = case("workbench")
    project = root / "时区导出"
    project.mkdir()
    source = project / "export.py"
    original = "# placeholder\n"
    source.write_bytes(original.encode())
    (project/"example.js").write_text("// Runner choice fixture\n",encoding="utf8")
    harness = root / "fixture.py"
    harness.write_text(CLI, encoding="utf-8")
    with isolated(root) as page:
        pick(page, project)
        setup(page, harness)
        button(page,"team").click()
        page.locator("#memberName").fill("需求分析")
        button(page,"addMember").click()
        page.locator("#memberEngine").select_option(label="离线协议验证")
        page.locator("#memberName").fill("导出模块")
        page.locator("#memberRO").uncheck()
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert page.locator("html").get_attribute("data-mode") == "dark"
        msg = page.locator("#prompt")
        msg.fill("增加日程导出功能。")
        msg.press("End")
        msg.press("Shift+Enter")
        assert msg.input_value().endswith("\n")
        msg.evaluate("""el=>el.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true,isComposing:true}))""")
        assert not read(root/"library.json")["active"]
        msg.press("Enter")
        waiting = wait_for(root,page,"waiting",40)
        assert waiting["gate"]["kind"]=="clarify" and not waiting["verdicts"]
        snap(page,root,"question")
        button(page,"mention").click()
        assert msg.input_value()=="@导出模块 "
        msg.fill("导出记录保留日期。")
        file_input(page, "格式说明.txt", b"keep date")
        page.locator(".mat-chip").wait_for()
        button(page, "viewGraph").click()
        page.locator(".node:not(.chief)").click()
        assert msg.input_value()=="导出记录保留日期。" and page.locator(".mat-chip").count()==1
        button(page, "viewPath").click()
        page.locator('[data-filter="all"]').click()
        page.locator('[data-act="choice"]').nth(1).click()
        assert "采用方案 B" in button(page,"confirmDecision").inner_text()
        assert msg.input_value()=="导出记录保留日期。"
        msg.press("Enter")
        page.locator(".mat-receipt button").wait_for()
        assert msg.input_value()=="" and "采用方案 B" in button(page,"confirmDecision").inner_text()
        assert read(root/"runs"/(waiting["id"]+".json"))["status"]=="waiting"
        button(page,"custom").click()
        verdict=page.locator("#verdict")
        verdict.fill("尚未提交")
        page.set_viewport_size({"width":390,"height":720})
        button(page,"mobileMap").click()
        page.locator('[data-act="choosePath"]').nth(1).click()
        assert "采用方案 B" in button(page,"confirmDecision").inner_text()
        button(page,"custom").click()
        assert verdict.input_value()=="尚未提交"
        page.locator('[data-act="choice"]').nth(1).click()
        fit(page,["main","header",".chat-head","#stream","#inputBox",".decision"])
        snap(page,root,"phone")
        button(page,"confirmDecision").click()
        first=wait_for(root,page,"review",60)
        assert len(first["verdicts"])==1 and first["verdicts"][-1]["choice"]=="协调世界时 (UTC)"
        assert first["turns"][-1]["verified"] and source.read_text("utf-8")==original
        page.set_viewport_size({"width":1366,"height":820})
        snap(page,root,"review")
        button(page,"changes").click()
        from .controls import picker
        button(page,"prepareTests").click()
        picker(page,root,"testRunner","test-runner")
        assert page.locator("#testRunner option").count()==2
        assert button(page,"runTests").is_disabled()
        page.locator("#trusted").check()
        assert not button(page,"runTests").is_disabled()
        page.locator("#trusted").uncheck()
        assert button(page,"runTests").is_disabled()
        button(page,"backDiff").click()
        assert source.read_text("utf-8")==original
        page.locator(".code-line").nth(4).click()
        page.locator(".code-line").nth(6).click(modifiers=["Shift"])
        assert page.locator(".code-line[aria-pressed=true]").count()==3
        snap(page,root,"selected")
        button(page,"revision").click()
        assert button(page,"submitRevision").is_disabled()
        page.locator("#revision").fill("标记返回类型")
        snap(page,root,"revise")
        data={"id":first["id"],"action":"revise","message":"过期意见","path":"export.py","key":"expired","start":1,"end":2}
        assert post(page,data) is False
        assert post(page,{**data,"key":first["reviewKey"],"end":8000}) is False
        button(page,"submitRevision").click()
        page.locator("#drawer").wait_for(state="hidden")
        page.locator('#gate [data-act="review"]').wait_for(state="hidden")
        revised=wait_for(root,page,"review",60)
        assert first["reviewKey"]!=revised["reviewKey"]
        assert "-> str:" in revised["drafts"]["export.py"]["after"]
        assert post(page,{"id":first["id"],"action":"accept","path":str(project),"key":first["reviewKey"]}) is False
        assert source.read_text("utf-8")==original
        assert revised["feed"][-3]["kind"]=="revise"
        assert revised["turns"][-2]["role"]==first["drafts"]["export.py"]["actor"]
        assert all(t["verified"] for t in revised["turns"][-2:])
        snap(page,root,"revised")
        button(page,"review").click()
        seq=page.evaluate("()=>nextCommand")
        button(page,"diffMode").click()
        assert page.locator("#codeBlock").get_attribute("aria-label")=="完整文件"
        assert page.evaluate("()=>nextCommand")==seq
        page.locator(".code-line").filter(has_text="def to_utc(d) -> str:").first.wait_for()
        button(page,"accept").click()
        final=wait_for(root,page,"done",30)
        assert source.read_bytes()==final["drafts"]["export.py"]["after"].encode()
        assert len(final["turns"])==6 and not any(t["status"]!="completed" for t in final["turns"])
        assert len(final["verdicts"])==1
        snap(page,root,"done")
    print("PASS",root.name,"selection B, composer separation, attachment, revision routing, stale checks, approval")


if __name__ == "__main__":
    run()
