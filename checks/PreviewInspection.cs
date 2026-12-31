// Standalone smoke test. No automation endpoint is compiled in the shipping viewer.
using System;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

namespace EnsemblePreview {
    internal static class Inspection {
        static int code=1;
        static async Task Inspect(Viewer form, bool deck) {
            try {
                var web=form.Browser.CoreWebView2;
                await Task.Delay(400);
                if(web.Settings.IsWebMessageEnabled || web.Settings.AreHostObjectsAllowed)throw new Exception("native access");
                var ok=await web.ExecuteScriptAsync("!!(document.body && document.querySelector('script[src]') && document.styleSheets.length)");
                if(ok!="true")throw new Exception("assets missing");
                if(deck){
                    for(int i=1;i<=22;i++){
                        await Task.Delay(110);
                        string n=await web.ExecuteScriptAsync("Number(document.querySelector('#pageInput').value)");
                        var has=await web.ExecuteScriptAsync("document.querySelector('#slideBody').textContent.trim().length>0");
                        if(n!=i.ToString() || has!="true")throw new Exception("incorrect slide "+n+" expected "+i+" content "+has);
                        if(i==1||i==22){
                            await Task.Delay(400);
                            using(var ms=new MemoryStream()){
                                await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, ms);
                                Console.WriteLine("PNG "+i+" "+Convert.ToBase64String(ms.ToArray()));
                            }
                        }
                        if(i<22)await web.ExecuteScriptAsync("document.querySelector('#nextBtn').click()");
                    }
                    await web.ExecuteScriptAsync("document.querySelector('#prevBtn').click()");
                    await Task.Delay(125);
                    if(await web.ExecuteScriptAsync("Number(document.querySelector('#pageInput').value)")!="21")
                        throw new Exception("reverse failed");
                } else {
                    if(await web.ExecuteScriptAsync("window.loaded===42 && window.blocked===true && getComputedStyle(document.body).color==='rgb(1, 2, 3)'")!="true")
                        throw new Exception("local CSS/JS or isolation check failed");
                    string before=web.Source;
                    await web.ExecuteScriptAsync("window.open('https://outside.invalid'); location.href='https://outside.invalid/'");
                    await Task.Delay(280);
                    if(before!=web.Source)throw new Exception("navigation leaked");
                }
                code=0;
                Console.WriteLine("VERIFIED");
            } catch(Exception e){Console.Error.WriteLine(e.GetType().Name+" "+e.Message);}
            finally {form.Close();}
        }
        [STAThread] public static int Main(string[] args) {
            var data=new Bundle(Console.OpenStandardInput());
            string here=AppDomain.CurrentDomain.BaseDirectory;
            CoreWebView2Environment.SetLoaderDllFolderPath(here);
            string dir=Path.GetFullPath(Path.Combine(here,@"..\..\..\..\work\ensemble-preview-verification"));
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using(var viewer=new Viewer(data)){
                viewer.ShowInTaskbar=false;
                viewer.StartPosition=FormStartPosition.Manual;
                viewer.Location=new Point(-24000,-24000);
                viewer.ClientSize=new Size(1366,820);
                viewer.Started+=async ok=>{if(ok)await Inspect(viewer,args.Length==1 && args[0]=="deck");};
                viewer.Shown+=async (s,e)=>await viewer.Start(dir);
                Application.Run(viewer);
            }
            return code;
        }
    }
}
