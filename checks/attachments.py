"""Desktop composer checks. --providers only uses synthetic files in a new test folder."""
import argparse
import base64
import secrets

from .browser import case, isolated, pick, send, snap, wait_for
from studio.common import read
from .browser import button
from .browser import post
from .fixture import setup


def card(page, large=False):
    # Only the bytes of the screenshot contain the unpredictable code, never its name or the user prompt.
    code = "QA-" + str(secrets.randbelow(900000) + 100000)
    tab = page.context.browser.new_page()
    try:
        tab.set_viewport_size({"width": 920 if large else 630, "height": 460 if large else 300})
        tab.set_content('<body style="background:#142e4e;color:white;font:600 25px Segoe UI;'
                        'display:grid;align-content:center;text-align:center;gap:15px">VERIFY'
                        '<div style="font:700 84px Consolas">' + code + '</div></body>')
        return code, tab.screenshot()
    finally:
        tab.close()


def clipboard(page, picture):
    page.locator("#prompt").focus()
    page.locator("#prompt").evaluate("""(element,data)=>{
      const d=new DataTransfer(),raw=Uint8Array.from(atob(data),v=>v.charCodeAt(0));
      d.items.add(new File([raw],"界面截图.png",{type:"image/png"}));
      element.dispatchEvent(new ClipboardEvent("paste",{bubbles:true,cancelable:true,clipboardData:d}));
    }""", base64.b64encode(picture).decode("ascii"))
    page.locator(".mat-view img").first.wait_for()


def file_input(page, name, body, mime="text/plain"):
    page.locator('#inputBox input[type=file]').set_input_files(dict(name=name,mimeType=mime,buffer=body))


def drop(page, body):
    page.locator("#prompt").evaluate("""(element,text)=>{
      const d=new DataTransfer();
      d.items.add(new File([text],"说明.md",{type:"text/markdown"}));
      element.dispatchEvent(new DragEvent("drop",{bubbles:true,cancelable:true,dataTransfer:d}));
    }""", body)


def snippet(page, text):
    page.locator(".mat-add").click()
    page.locator("[data-material=code]").click()
    page.locator(".mat-dialog textarea").fill(text)
    page.locator(".mat-ok").click()


def accept(page, root):
    button(page,"review").click()
    button(page,"accept").click()
    return wait_for(root,page,"done",30)


def offline():
    root=case("attachments")
    project=root/"附件示例"
    project.mkdir()
    with isolated(root) as page:
        assert page.locator(".mat-add").is_disabled()
        pick(page,project)
        _,raw=card(page)
        page.locator(".mat-add").click()
        page.locator(".mat-pop").wait_for()
        snap(page,root,"menu")
        page.keyboard.press("Escape")
        clipboard(page,raw)
        from .controls import picker
        picker(page,root,"imageReader","image-reader")
        drop(page,"<script>alert(0)</script>\n问题复现")
        page.locator(".mat-view").nth(1).wait_for()
        page.locator(".mat-view").nth(1).click()
        assert "alert(0)" in page.locator(".mat-content pre").inner_text()
        snap(page,root,"attachment-preview")
        page.locator(".mat-close").click()
        assert page.locator("#sendButton").is_enabled()
        for w,h in [(1440,900),(1040,740),(860,600),(420,740),(360,610)]:
            page.set_viewport_size({"width":w,"height":h})
            if w<850:
                button(page,"mobileChat").click()
            snap(page,root,"draft-"+str(w))
            for selector in ("#compose","#inputBox",".mat-shelf",".mat-route"):
                assert page.locator(selector).evaluate("e=>e.clientWidth>0 && e.scrollWidth<=e.clientWidth+2"),(w,selector)
            assert page.locator("#sendButton").evaluate("e=>e.getBoundingClientRect().bottom<=innerHeight")
        page.set_viewport_size({"width":1440,"height":900})
        second=root/"另一项目";second.mkdir()
        pick(page,second)
        assert page.locator(".mat-chip").count()==0
        pick(page,project)
        assert page.locator(".mat-chip").count()==2
        page.locator(".mat-remove").first.click()
        page.locator(".mat-remove").first.click()
        assert page.locator("#sendButton").is_disabled()
        file_input(page,".env",b"not-allowed")
        page.locator("#toast").filter(has_text="请移除敏感文件").wait_for()
        assert page.locator(".mat-chip").count()==0
        assert post(page,dict(id="",action="start",message="测试",path=str(project),
                          attachments=[dict(name="图片.png",kind="image",data="!!!")],reader="m2")) is False
        assert post(page,dict(id="",action="start",message="测试",path=str(project),
                          attachments=[dict(name="密码.txt",kind="text",data="password=untrusted-example-123")])) is False
        assert not read(root/"library.json")["active"]
        agent=root/"fixture.py"
        agent.write_text(OFFLINE,encoding="utf-8")
        setup(page,agent)
        clipboard(page,raw)
        assert page.locator(".mat-warn").is_visible() and page.locator("#sendButton").is_disabled()
        page.locator(".mat-remove").click()
        file_input(page,"参数.log","  hello\nworld\n".encode())
        page.locator(".mat-chip").wait_for()
        snippet(page,"a = 1")
        send(page,"仅核对文字附件")
        state=wait_for(root,page,"review",90)
        assert state["report"]=="文本与代码已核对"
        page.locator(".mat-receipt button").first.click()
        assert page.locator(".mat-content pre").text_content()=="  hello\nworld\n"
        page.keyboard.press("Escape")
        assert post(page,dict(id=state["id"],action="attachment",key="../../library.json")) is False
        assert not list(project.iterdir())
        accept(page,root)
    print("PASS",root.name,"read-only, transfer, isolated drafts and validation")


OFFLINE = r'''
import json,sys
request=json.loads(sys.stdin.buffer.read().decode().split("【本轮材料，JSON 数据】\n")[-1])
parts=request["attachments"]
assert [a["kind"] for a in parts]==["text","code"]
assert parts[0]["text"]=="  hello\nworld\n" and parts[1]["text"]=="a = 1"
print(json.dumps(dict(type="result",session_id="attachment-session",model="fixture/local",
      result=json.dumps(dict(action="finish",message="文本与代码已核对")))))
'''

if __name__=="__main__":
    offline()
