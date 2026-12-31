"""Headless client for the same UI and private worker used in the desktop exe.
The only emulation is WebView2's message channel, picker and zoom endpoint.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import queue
import re
import subprocess
import threading
import time
import uuid
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright
from studio.common import HERE, ROOT, PYTHON, read

TESTS=ROOT/"work/workbench-checks"


def case(tag):
    base=TESTS/uuid.uuid4().hex
    data=base/"state"
    data.mkdir(exist_ok=False,parents=True)
    print("test",tag,base.name,flush=True)
    return data


@contextmanager
def isolated(root,width=1312,height=826,scale=1,desktop=True):
    assert root.parent.parent==TESTS and re.fullmatch("[0-9a-f]{32}",root.parent.name)
    child=subprocess.Popen([PYTHON,"-I","-X","utf8","-u","worker.py","--verify",root.parent.name],
        cwd=HERE,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW)
    messages=queue.SimpleQueue()
    errors=[]
    def collect():
        for line in child.stdout:
            if line.startswith(b"AGFLOW "):
                msg=json.loads(line[7:])
                if "fatal" in msg:errors.append(msg["fatal"])
                messages.put(msg)
    def handle(value):
        if value.startswith("cmd:"):
            child.stdin.write(value[4:].encode()+b"\n")
            child.stdin.flush()
        if value=="choose":messages.put({"picker":True,"path":None})
        if value.startswith("scale:"):
            pct=int(value.split(":")[1])
            messages.put({"scale":pct,"requested":pct})
    def drain():
        data=[]
        while not messages.empty() and len(data)<10:data.append(messages.get())
        return data
    def route(req):
        target=urlparse(req.request.url)
        path=target.path.lstrip("/")
        if target.netloc=="workspace.example" and (path=="ensemble.svg" or re.fullmatch(r"[a-z-]+\.(html|js|css)",path)):
            req.fulfill(path=str(HERE/"ui"/path))
        else:req.abort()
    reader=threading.Thread(target=collect,daemon=True)
    reader.start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            page=browser.new_page(viewport=dict(width=width,height=height),device_scale_factor=scale,
                                  color_scheme="dark",reduced_motion="reduce")
            page.route("**/*",route)
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.set_default_timeout(8500)
            page.expose_function("_push",handle)
            page.expose_function("_poll",drain)
            page.add_init_script("""()=>{
              const holder=window.chrome||(window.chrome={});
              let polling=false;
              const handlers=[];
              Object.defineProperty(holder,"webview",{value:{
                postMessage:msg=>window._push(msg),
                addEventListener:(key,fn)=>{if(key==="message")handlers.push(fn)}
              }});
              setInterval(async()=>{
                if(polling||!handlers.length)return;
                polling=true;
                try {for(const data of await window._poll())for(const fn of handlers)fn({data})}
                finally {polling=false}
              },40);
            }""".replace("()=>{","(()=>{",1)+")()")
            try:
                page.goto("https://workspace.example/index.html")
                page.locator('html[data-connected="yes"]').wait_for(timeout=17000)
                yield page
                assert not errors,errors
            except Exception:
                if not page.is_closed():
                    snap(page,root,"failure")
                    print("page errors",errors[:4],"alert",page.locator("#alert").inner_text()[:115],
                          "dialog error",page.locator("#dialogError").inner_text()[:120],
                          "toast",page.locator("#toast").inner_text()[:120],flush=True)
                raise
            finally:browser.close()
    finally:
        child.stdin.close()
        code=child.wait(timeout=18)
        reader.join(3)
        stderr=child.stderr.read()
        child.stderr.close()
        child.stdout.close()
        if code: print("worker exit",code,stderr[-200:].decode("utf-8","replace"))
        assert code==0


def button(page,key):
    # A participant also appears on the timeline behind the open dialog.
    top = page.locator('dialog[open] [data-act="'+key+'"]:visible')
    return top.first if top.count() else page.locator('[data-act="'+key+'"]:visible').first


def snap(page,root,label):
    page.wait_for_timeout(175)
    page.screenshot(path=str(root/(label+".png")),animations="disabled")


def pick(page,project):
    page.locator("#project").click()
    page.locator("#folderInput").fill(str(project))
    button(page,"usePath").click()
    page.locator("#drawer").wait_for(state="hidden")
    assert page.locator("#project b").text_content()==project.name
    page.wait_for_timeout(230)
    assert not page.locator("#alert").text_content()
    assert not page.locator("#toast").text_content()
    assert any(p["path"]==str(project) for p in page.evaluate("()=>state.recent"))


def send(page,message):
    page.locator("#prompt").fill(message)
    page.locator("#sendButton").click()
    page.wait_for_function("()=>!document.querySelector('#prompt').value")


def decide(page,message):
    button(page,"custom").click()
    page.locator("#verdict").fill(message)
    button(page,"confirmDecision").click()
    page.locator("#verdict").wait_for(state="detached")


def post(page,body):
    return page.evaluate("""body=>new Promise(resolve=>{
      const seq=++nextCommand;
      requests.set(seq,{resolve:()=>resolve(true),reject:()=>resolve(false)});
      post('cmd:'+JSON.stringify({...body,seq}));
    })""",body)


def wait_for(root,page,target,limit=85):
    until=time.monotonic()+limit
    prev=None
    while time.monotonic()<until:
        meta=page.evaluate("""()=>({id:state.id,status:state.status,turns:state.turns.length,
          workbench:!!document.querySelector('main[data-workbench=flow] #stream'),error:state.error})""")
        cur=meta["status"],meta["turns"]
        if cur!=prev: print("view",cur,flush=True);prev=cur
        if meta["id"]:
            data=read(root/"runs"/(meta["id"]+".json"))
            if data["status"] in ("error","paused") and data["status"]!=target:
                raise RuntimeError(data["error"])
            if cur[0]==target and data["status"]==target:
                assert meta["workbench"] and len(data["turns"])==cur[1]
                return data
        page.wait_for_timeout(260)
    raise TimeoutError(target)


def appearance(page,attr,value):
    page.locator("#settings").click()
    page.locator("[data-pane=general]").click()
    page.locator('[data-'+attr+'="'+value+'"]').click()
    page.keyboard.press("Escape")
    page.locator("#drawer").wait_for(state="hidden")
    page.wait_for_timeout(120)
    if attr=="lang":
        assert page.locator('html').get_attribute("lang")==value
        assert page.locator('#settings').get_attribute('aria-label')==("Settings" if value=="en" else "设置")
    else:assert page.locator('html').get_attribute('data-mode')==value
