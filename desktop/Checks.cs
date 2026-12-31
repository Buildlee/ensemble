using System;
using System.IO;
using System.Threading.Tasks;
using Microsoft.Web.WebView2.Core;

namespace Collab {
    internal sealed partial class Workspace {
        // Only --verify runs this sequence. The normal profile and datasets
        // are never used and no prompt is ever submitted.
        async Task WaitFor(string expression) {
            for(int i=0;i<100;i++) {
                var value=await view.CoreWebView2.ExecuteScriptAsync("Boolean("+expression+")");
                if(value=="true")return;
                await Task.Delay(130);
            }
            throw new TimeoutException("Check failed "+expression);
        }
        async Task ClickControl(string selector) {
            await WaitFor("document.querySelector('"+selector+"')");
            await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('"+selector+"').click()");
            await Task.Delay(220);
        }
        async Task CaptureWindow(string name) {
            using(var file=File.Create(Path.Combine(Program.Data,name+".png")))
                await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,file);
        }
        async Task Measure() {
            // The probe never edits production state or starts an agent.
            string file=Path.Combine(Program.Data,"phase.txt");
            File.WriteAllText(file,"ready",Program.Utf8);
            await Task.Delay(1400);
            File.WriteAllText(file,"idle",Program.Utf8);
            await Task.Delay(3000);
            WindowState=System.Windows.Forms.FormWindowState.Minimized;
            File.WriteAllText(file,"minimizing",Program.Utf8);
            await Task.Delay(2200);
            File.WriteAllText(file,"minimized",Program.Utf8);
            await Task.Delay(2400);
            WindowState=System.Windows.Forms.FormWindowState.Normal;
            await WaitFor("document.documentElement.dataset.connected==='yes'");
            await ClickControl("#settings");
            await WaitFor("document.querySelector('[data-engine=hermes]')");
            File.WriteAllText(file,"restored",Program.Utf8);
            await Task.Delay(950);
            ExitNow();
        }
        async Task Inspect() {
            await WaitFor("document.documentElement.dataset.connected==='yes' && document.querySelector('#leadButton')");
            if(Program.Measuring) { await Measure(); return; }
            await Task.Delay(440);
            if(!connected)throw new Exception("The window did not receive the connected state.");
            await CheckBrand();
            if(await view.CoreWebView2.ExecuteScriptAsync("!!document.querySelector('main.has-run')")=="true"){
                await WaitFor("document.querySelector('#timeline .moment') && document.querySelector('#messages article')");
                await ClickControl("#toggleSidebar");
                await CaptureWindow("restored");
                await ClickControl("#closeSidebar");
                if(await view.CoreWebView2.ExecuteScriptAsync("!!document.querySelector('#timeline .timing')")=="true"){
                    await ClickControl("#timeline .timing summary");
                    await WaitFor("document.querySelector('#timeline .timing[open] .timing-row')");
                    await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('#timeline .timing').scrollIntoView({block:'start'})");
                    await Task.Delay(180);
                    await CaptureWindow("timing-window");
                }
                await SaveInspection();
                return;
            }
            if(await view.CoreWebView2.ExecuteScriptAsync("!!document.querySelector('#drawer[open] .ob-steps')")=="true"){
                await CaptureWindow("onboarding");
                await ClickControl("#drawer [data-act=obSkip]");
                await WaitFor("!document.querySelector('#drawer[open]')");
            }
            await CaptureWindow("home");
            await ClickControl("[data-act=pick]");
            await WaitFor("!busy && !folderCallback");
            await ClickControl("#project");
            await WaitFor("document.querySelector('#drawer[open] #folderInput')");
            await ClickControl("#drawer [data-act=dismiss]");
            await ClickControl("#settings");
            await ClickControl("[data-pane=engines]");
            await WaitFor("document.querySelector('#catalogRows article[data-engine]') && document.querySelector('[data-engine=codex]')");
            await CaptureWindow("engines");
            await ClickControl("[data-pane=general]");
            await ClickControl("[data-act=pageLarger]");
            await WaitFor("document.querySelector('#pageScale').textContent.trim()==='110%'");
            if(Math.Abs(view.ZoomFactor-1.1)>0.001)throw new Exception("Window zoom failed.");
            await ClickControl("[data-act=pageReset]");
            await WaitFor("document.querySelector('#pageScale').textContent.trim()==='100%'");
            await CaptureWindow("general");
            await ClickControl("[data-theme=dark]");
            await WaitFor("document.documentElement.dataset.mode==='dark'");
            if(Icon!=nightMark || BackColor!=Night)throw new Exception("Dark window icon mismatch.");
            await ClickControl("[data-theme=light]");
            await WaitFor("document.documentElement.dataset.mode==='light'");
            if(Icon!=dayMark || BackColor!=Day)throw new Exception("Light window icon mismatch.");
            await ClickControl("[data-theme=auto]");
            await ClickControl("[data-lang=en]");
            await WaitFor("document.documentElement.lang==='en' && document.querySelector('#drawerTitle').textContent.includes('Settings')");
            await CheckBrand();
            await CaptureWindow("english");
            await ClickControl("[data-lang=zh-CN]");
            await WaitFor("document.documentElement.lang==='zh-CN'");
            await CheckBrand();
            await ClickControl("#drawer [data-act=dismiss]");
            await ClickControl("#leadButton");
            await WaitFor("document.querySelector('#drawer[open]')");
            await CaptureWindow("leader");
            await ClickControl("#drawer [data-act=dismiss]");
            await ClickControl("#toggleSidebar");
            await Task.Delay(300);
            await ClickControl("#closeSidebar");
            await SaveInspection();
        }
        async Task CheckBrand() {
            await WaitFor("document.title==='Ensemble' && document.querySelector('link[rel=icon]').getAttribute('href')==='ensemble.svg'");
            if(Icon==null || Text!="Ensemble" || Text!=view.CoreWebView2.DocumentTitle)
                throw new Exception("Desktop title, document title or application icon mismatch.");
        }
        async Task SaveInspection() {
            await WaitFor("document.documentElement.scrollWidth<=innerWidth+1 && document.documentElement.dataset.connected==='yes'");
            string result=await view.CoreWebView2.ExecuteScriptAsync(
                "({lang:document.documentElement.lang,online:document.documentElement.dataset.connected,status:document.querySelector('main').dataset.status,dpiScale:devicePixelRatio,width:innerWidth,height:innerHeight,nodes:document.querySelectorAll('.node').length,overflow:document.documentElement.scrollWidth>innerWidth+1})");
            File.WriteAllText(Path.Combine(Program.Data,"result.json"),result,Program.Utf8);
            ExitNow();
        }
    }
}
