"""Mount the compiled Ekko plugin against one offline message. No installed profile is changed."""
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright
from .browser import case, snap
from studio.app import App
from studio.common import HERE
from studio.test_availability import example


def run():
    root = case("plugin-diagnostics")
    sample = example(root)
    view = App(root,None,notify=lambda ev: None).view()
    dist = HERE/"ekko-plugin"/"dist"/"client.mjs"
    failures = []

    def serve(req):
        dest = urlparse(req.request.url)
        if dest.netloc == "plugin.example" and dest.path == "/":
            req.fulfill(body='<html><head><meta charset="utf-8"></head><body><main id="root"></main></body></html>',
                        content_type="text/html")
        elif dest.netloc == "plugin.example" and dest.path == "/client.mjs":
            req.fulfill(path=str(dist),content_type="text/javascript")
        else:
            req.abort()

    with sync_playwright() as api:
        browser=api.chromium.launch(channel="msedge", headless=True)
        page=browser.new_page(viewport=dict(width=1280,height=820),reduced_motion="reduce")
        page.set_default_timeout(8500)
        page.route("**/*",serve)
        page.on("pageerror",lambda exc:failures.append(str(exc)))
        try:
            page.goto("https://plugin.example/")
            page.evaluate("""async view=>{
                const {mount}=await import('/client.mjs');
                window.rpcLog=[];const off=[];
                const ctx={view:'workbench',locale:'zh-CN',identity:{userId:'offline',profile:'test'},
                  lifecycle:{add:f=>off.push(f)},rpc:{call:async(method,params)=>{
                    rpcLog.push(method);
                    if(method!=="updates")throw Error('Unexpected write');
                    return params.cursor?{count:0,cursor:'one'}:
                      {count:1,cursor:'one',data:JSON.stringify({state:view})};
                  }}};
                window.unmount=()=>off.forEach(f=>f());
                mount(document.querySelector('main'),ctx);
            }""",view)
            page.locator("#gate [data-act=showFailure]").click()
            drawer=page.locator('#drawer[data-mode=diagnostic]')
            drawer.wait_for()
            assert 'FAILED_PRECONDITION' in drawer.inner_text()
            assert sample['turns'][0]['task'] in drawer.inner_text()
            snap(page,root,"plugin")
            page.keyboard.press("Escape")
            page.locator("#pathLog").click()
            page.locator("#record-errors").click()
            page.locator(".error-entry").click()
            drawer.wait_for()
            assert page.locator("#drawerBody").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
            assert set(page.evaluate("rpcLog"))=={"updates"}
            page.evaluate("unmount()")
            assert not failures, failures
        finally:
            browser.close()
    print("PASS compiled plugin, receipts and history, polling only, no live host or agents")


if __name__=="__main__":
    run()
