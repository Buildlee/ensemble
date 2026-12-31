"""Build the offline user guide from unmodified captures of isolated local checks."""
import argparse
from base64 import b64encode
from html import escape
import json
import re
from statistics import median

from studio.common import ROOT, HERE, read

CASES = ROOT / "work/workbench-checks"


def evidence(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Invalid test run identifier")
    root = CASES / key
    if root.resolve() != root or not root.is_dir():
        raise ValueError("Missing or redirected test directory")
    return root


def report(runs):
    return [read(evidence(run) / "metrics.json")["summary"] for run in runs]


def capture(where, name):
    path = where / (name + ".png")
    raw = path.read_bytes()
    if path.resolve() != path or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected a verification screenshot")
    return "data:image/png;base64," + b64encode(raw).decode("ascii")


def build(args):
    first, real = evidence(args.home), evidence(args.flow)
    assert read(first / "result.json")["online"] == "yes"
    assert read(real / "result.json")["status"] == "done"
    run = read(real / "state/library.json")["active"]
    assert re.fullmatch("[a-f0-9]{32}",run)
    task = read(real / "state/runs" / (run + ".json"))
    assert task["status"] == "done" and len(task["turns"]) == 12
    assert len({t["native"] for t in task["turns"]}) == 3
    active = read(real / "runtime.json")["summary"]
    base, final = report(args.baseline), report(args.optimized)
    assert len(base) == len(final) == 3
    assert not any(r["idle_unreadable"] or r["minimized_unreadable"] for r in base+final)
    picker = evidence(args.picker) / "state" if args.picker else first
    scenes = [
        ("打开项目", "从本地文件夹开始", first, "home",
         "双击「Ensemble.exe」，选择项目文件夹，也可直接输入绝对路径。左上角的侧栏可以切换项目和历史会话。首次打开不会自动发送需求。"),
        ("引擎", "确认本机有哪些工具", first, "engines",
         "点右上角齿轮，进入「引擎与模型」。负责人所在的引擎排在首位。「已找到」仅表示本机存在程序，账号和模型以实际调用回执为准。可点「接入引擎」配置受信任的 ACP 程序或支持会话恢复的 CLI。"),
        ("团队与模型", "给成员选择模型", picker, "hermes" if args.picker else "leader",
         "在「团队」中选成员，展开模型框并选择服务商。输入名称筛选，方向键选择，Enter 确认，Esc 取消。也可手填完整 ID。Hermes 要包含提供方。需要更换负责人时，选中成员，点「设为负责人」并保存。"),
        ("任务流", "只在需要决定时介入", real / "state", "compare",
         "在对话中写清目标和验收条件。左侧按时间展示分工、协商与下一步。遇到「待确认」，可先查看协商原文、请求对比，再选方案或输入自己的决定。仅发送补充说明不会替你确认。"),
        ("关系图", "查看谁在和谁协商", real / "state", "graph",
         "切换到关系图，选择成员查看任务、会话和交接记录。双击已参与的成员可以在原会话追问。滚轮缩放画布，按住 Ctrl 滚动缩放整个页面。"),
        ("验收", "检查差异后再写入", real, "restored",
         "点「变更」逐文件检查。可选中一行或按 Shift 连选多行，添加修改意见。确认「验收并写入」后才会应用草稿并备份被改文件。若项目已在外部更改，工作台会阻止覆盖。图中是重启后恢复的已验收任务。"),
        ("显示", "切换语言、主题和页面大小", first, "general",
         "齿轮 → 通用。可选简体中文或英文，切换浅色、深色或跟随系统，整页缩放范围为 75% 到 200%。语言切换只影响界面，不改写消息、代码、成员名称或项目名。"),
    ]
    tabs, panels = [], []
    for i,(label,title,where,name,caption) in enumerate(scenes):
        tabs.append(f'<button id="tab{i}" role="tab" aria-selected="{str(i==0).lower()}" tabindex="{0 if i==0 else -1}" aria-controls="scene{i}">{escape(label)}</button>')
        source = capture(where,name)
        panel = f'''<section class="scene" id="scene{i}" role="tabpanel" aria-labelledby="tab{i}"{"" if i==0 else " hidden"}>
          <div class="desc"><h2>{escape(title)}</h2><p>{escape(caption)}</p></div>
          <button class="photo" aria-label="放大查看{escape(title)}"><img src="{source}" alt="{escape(title)}实测画面" /></button>
          </section>'''
        panels.append(panel)
    metrics = []
    for key,label,unit in [("ready_ms","新配置启动","毫秒"),("idle_total","首次空闲","MiB"),
                           ("minimized_total","最小化","MiB"),("idle_worker","其中的空闲调度进程","MiB")]:
        a,b = [median(row[key] for row in items) for items in (base,final)]
        metrics.append(f'<tr><th scope="row">{label}</th><td>{a:g} {unit}</td><td>{b:g} {unit}</td><td>{(b/a-1)*100:+.0f}%</td></tr>')
    mark = "data:image/svg+xml;base64," + b64encode((HERE / "ui/ensemble.svg").read_bytes()).decode("ascii")
    replacements = {"MARK":mark,"TABS":"".join(tabs),"PANELS":"".join(panels),"METRICS":"".join(metrics),
                    "WORKER":str(active["worker_peak"]),"RUNTIME":str(active["combined_peak"])}
    html = TEMPLATE
    for key,value in replacements.items():
        html = html.replace("{{"+key+"}}",value)
    target=HERE/"使用说明.html"
    if target.exists() and '<meta name="generator" content="collab-guide">' not in target.read_text("utf-8"):
        raise ValueError("Another document already exists")
    if target.is_symlink() or target.resolve()!=target:
        raise ValueError("Invalid guide destination")
    target.write_text(html,"utf-8")
    print("Guide",len(scenes),"screens,",target.stat().st_size,"bytes")


TEMPLATE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="generator" content="collab-guide">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<link rel="icon" type="image/svg+xml" href="{{MARK}}">
<title>Ensemble · 使用说明与实测</title>
<style>
:root{color-scheme:light dark;--bg:#f6f8fb;--card:#fff;--ink:#172132;--sub:#506073;--line:#d9e1ea;--blue:#2259b6;--soft:#e8f0ff;--green:#137353;--bar:#f0f4f8}
@media(prefers-color-scheme:dark){:root{--bg:#0f1217;--card:#151a21;--ink:#e8edf7;--sub:#aab7c8;--line:#2a333f;--blue:#96b9ff;--soft:#202f4a;--green:#65d8b0;--bar:#1b222d}}
*{box-sizing:border-box}html{scroll-padding-top:16px}body{margin:0;color:var(--ink);background:var(--bg);font:16px/1.7 "Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI",sans-serif;-webkit-font-smoothing:auto}
[hidden]{display:none!important}header,main,footer{width:min(1100px,92%);margin:auto}header{display:flex;align-items:center;gap:12px;padding:22px 0;border-bottom:1px solid var(--line)}header b{font-size:19px}header img{flex:none}
nav{margin-left:auto;display:flex;gap:23px;font-size:14px}a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
h1,h2,h3,p{margin:0}h1{font-size:clamp(23px,2.8vw,32px);line-height:1.4;letter-spacing:-.02em}h2{font-size:21px;line-height:1.45}h3{font-size:16px}
p{color:var(--sub);margin-top:7px;overflow-wrap:anywhere}button{font:inherit;font-weight:530;border:0;color:var(--sub);background:none;cursor:pointer}button:focus-visible,a:focus-visible{outline:3px solid var(--blue);outline-offset:3px}
button:hover{color:var(--blue)}.heading{margin:34px 0 23px}.heading p{font-size:15px}.frame{border:1px solid var(--line);border-radius:14px;background:var(--card);overflow:hidden}
.bar,.tabs,.navButtons,.actions{display:flex;align-items:center;flex-wrap:wrap}.bar{padding:8px 15px;border-bottom:1px solid var(--line);gap:8px;justify-content:space-between}.tabs{gap:4px}
.tabs button,.navButtons button,.actions button{padding:6px 13px;font-size:14px;border-radius:7px}.tabs [aria-selected=true]{background:var(--soft);color:var(--blue);font-weight:650}
.navButtons{gap:6px;font-variant-numeric:tabular-nums}.navButtons small{color:var(--sub)}.navButtons button,.actions button{border:1px solid var(--line);line-height:1.5}.desc{margin:21px 24px 17px;min-height:92px}.desc p{font-size:15px}
.photo{display:block;width:calc(100% - 48px);margin:0 24px 22px;cursor:zoom-in;padding:0;border-radius:9px;overflow:hidden;background:#11141a}.photo img{width:100%;height:auto;display:block}
.hint{font-size:13px;text-align:center;margin:9px 0 40px}.section{margin:35px 0;border-top:1px solid var(--line);padding-top:25px}.section>p{font-size:15px;margin-top:12px}
.shortcuts{display:grid;grid-template-columns:1fr 1fr;gap:4px 42px;margin-top:15px}
.shortcuts>div{display:flex;justify-content:space-between;gap:14px;align-items:center;padding:9px 0;border-bottom:1px solid var(--line);font-size:15px}
kbd{font:13px/1.6 "Cascadia Mono",monospace;white-space:nowrap;background:var(--card);padding:2px 7px;border:1px solid var(--line);border-radius:5px}
table{border-collapse:collapse;width:100%;font-size:15px;margin:20px 0 10px;font-variant-numeric:tabular-nums}td,th{padding:10px;text-align:right;border-bottom:1px solid var(--line)}th:first-child{text-align:left}th{font-weight:540}thead{background:var(--bar)}td:last-child{color:var(--green)}
footer{font-size:14px;color:var(--sub);padding:21px 0 40px;border-top:1px solid var(--line);display:flex;justify-content:space-between}
dialog{max-width:98vw;max-height:98dvh;border:1px solid var(--line);border-radius:12px;padding:0;color:var(--ink);background:var(--card);overflow:hidden}dialog::backdrop{background:#01030bd6}
.actions{padding:10px 14px;gap:10px}.actions b{margin-right:auto}.zoomPane{max-width:96vw;max-height:calc(96dvh - 83px);overflow:auto}.zoomPane img{display:block;max-height:calc(96dvh - 88px);max-width:96vw;cursor:zoom-in}.zoomPane.full img{max-height:none;max-width:none;cursor:zoom-out}
@media(max-width:740px){header{padding:14px 0;gap:8px}nav{gap:14px}.heading{margin-top:22px}.bar{padding:9px;align-items:start}.tabs{gap:2px}.tabs button{padding:6px 9px}.navButtons{margin-left:auto}.desc{margin:16px;min-height:0}.desc h2,h2{font-size:18px}.photo{width:calc(100% - 20px);margin:0 10px 10px}.shortcuts{grid-template-columns:1fr}table{font-size:13px}td,th{padding:8px 4px}.actions{font-size:14px}.actions b{width:100%}.zoomPane{max-height:calc(96dvh - 115px)}.zoomPane img{max-height:calc(96dvh - 118px)}}
</style></head>
<body><header id="top"><img src="{{MARK}}" width="28" height="28" alt=""><b>Ensemble</b><nav><a href="#use">使用</a><a href="#keys">快捷键</a><a href="#results">实测</a></nav></header>
<main>
<div class="heading" id="use"><h1>从提出需求到验收变更</h1><p>直接启动「Ensemble.exe」。项目、团队、会话都在同一个窗口管理。</p></div>
<div class="frame">
  <div class="bar">
    <div class="tabs" role="tablist" aria-label="操作步骤">{{TABS}}</div>
    <div class="navButtons"><button id="prev" aria-label="上一步">←</button><small id="progress" aria-live="polite">1 / 7</small><button id="next" aria-label="下一步">→</button></div>
  </div>
  {{PANELS}}
</div>
<p class="hint">单击图片可放大。分工、协商与验收画面来自隔离的日程示例。</p>
<section class="section" id="keys"><h2>常用操作</h2>
<div class="shortcuts">
  <div>打开设置<kbd>Ctrl + ,</kbd></div><div>收起或展开侧栏<kbd>Ctrl + B</kbd></div>
  <div>放大或缩小整页<kbd>Ctrl + 滚轮</kbd></div><div>恢复页面大小<kbd>Ctrl + 0</kbd></div>
  <div>发送消息<kbd>Enter</kbd></div><div>输入框换行<kbd>Shift + Enter</kbd></div>
  <div>粘贴截图<kbd>Ctrl + V</kbd></div><div>关闭面板<kbd>Esc</kbd></div>
</div>
<p><strong>带上资料。</strong>用输入框的加号添加图片、文本、代码或日志，也可以直接拖入。每条消息最多 4 个附件，其中图片最多 2 张。图片需要指定支持识图的成员。发送前可预览处理后的内容。</p>
<p><strong>模型来源</strong>　首次展开时查询已配置的服务商和对应引擎。仅列出当前目录核对通过的模型，未列出原因可单独查看。切换账号后点「刷新列表」。查询不发送项目内容。模型 ID 随团队保存，重启后重新读取列表。实际权限和额度以调用回执为准。</p>
<p><strong>并行开发</strong>　「团队」里的并行上限默认为 3 人，可设为 1 至 8 人。负责人安排分工后，独立任务同时执行。同一会话、文件范围冲突或写入范围未知时，工作台会依次安排。相关文件准备好后即可开始审查。成员职责可留空，由负责人自主安排。</p>
<p><strong>等待确认</strong>　协商期间和等待你选择方案时，其他独立任务会继续。任务流会同时显示待确认事项和正在执行的任务。点「待确认」可查看方案，多项问题按收到的顺序处理。确认后，相关成员在原会话继续，依赖结果的任务等对应工作完成后启动。</p>
<p><strong>查看进度</strong>　任务流列出正在执行的成员与等待关系。在「并行记录」里，每行对应一名成员，色条标出实际调用时段。选择色条可看答复和模型信息。只有至少两次已结束的调用确实重叠，才会显示这张图。</p>
<p><strong>暂停与继续</strong>　常规暂停会等所有正在执行的调用结束。立即暂停会请求取消这些调用。已完成步骤和剩余队列会保留。原会话无法核实时，工作台会暂停并说明问题。窗口最小化后任务仍继续。</p>
<p><strong>项目与权限</strong>　只选可信目录和工具。模型服务可能收到需求、项目文件清单、选定的代码或附件，并产生费用。外部工具以本机用户权限运行。工作台先保存草稿，验收后写入，第三方程序本身也可能访问本地文件或网络。</p>
</section>
<section class="section" id="results"><h2>本机测试结果</h2>
<p>下表保留此前的性能测试数据，本轮主要复核界面与交互。Windows 150% 显示缩放。分别用 3 个全新临时配置启动优化前、后的程序，取中位数。启动时间从创建进程算到本地界面与调度进程完成连接。内存统计整个程序进程树的独占驻留内存（USS），不含已在运行的其他应用。</p>
<table aria-label="启动及内存对比"><thead><tr><th>项目</th><th>优化前</th><th>优化后</th><th>变化</th></tr></thead><tbody>{{METRICS}}</tbody></table>
<p>最小化测试在首次空闲之后进行。第一次实际执行才会启动 Agent Bridge，加载成本会移到这一步。运行过任务后内存可能高于刚启动时。</p>
<p>以下为改版前的离线测试。三个测试成员通过真实的 Agent Bridge 执行了 12 次调用。覆盖成员协商、暂停、重启、原会话恢复、方案确认与两个文件的验收写入。调度进程峰值约 {{WORKER}} MiB，调度与测试 CLI 合计峰值约 {{RUNTIME}} MiB。此项单独采样，不含窗口和 WebView2。真实模型工具的占用、账号登录与远端延迟另计。</p>
<p>在无头 Edge 里模拟 360 条记录，反复刷新相同内容，7 次同步渲染及布局的中位数从 79 毫秒降至 4.1 毫秒。旧消息分批展开。测试已核对全部记录可查、文字选择和滚动位置不丢失。</p>
</section>
<section class="section"><h2>为什么采用这套结构</h2>
<p>Windows 窗口由 C# 管理，单个 WebView2 负责呈现本地页面。任务调度使用 Python，通过 Agent Bridge 连接本机工具。窗口与调度进程走本地管道，无需另开网站或启动 Agetor。</p>
<p>初测中 C# 窗口约占 8.5 MiB，WebView2 约占 99 MiB。优先减少历史记录渲染、按需加载运行库、最小化时降低内存目标。若将来大仓库检索或差异计算成为瓶颈，可单独评估 Rust 实现。</p>
<p>成员有独立会话。可并行的任务会同时推进，有依赖的任务等待上游完成。团队、配置、历史与旧版分开保存，未自动迁移。工作台不自动提交 Git。保留程序所在目录与附带的运行组件，单独移动 exe 会使程序无法加载。</p>
</section>
</main>
<footer><span>Ensemble · Windows 本机版</span><a href="#top">回到顶部 ↑</a></footer>
<dialog id="viewer" aria-labelledby="viewTitle"><div class="actions"><b id="viewTitle"></b><button id="zoom">原始大小</button><button id="dismiss" autofocus>关闭</button></div><div class="zoomPane" tabindex="0"><img alt="放大画面"></div></dialog>
<script>
const pages=[...document.querySelectorAll(".scene")],tabs=[...document.querySelectorAll(".tabs button")],viewer=document.getElementById("viewer");
let current=0;
function selectPage(i,focus=false){
 current=(i+pages.length)%pages.length;
 pages.forEach((panel,j)=>{panel.hidden=j!==current;tabs[j].setAttribute("aria-selected",j===current);tabs[j].tabIndex=j===current?0:-1});
 document.querySelector("#progress").textContent=(current+1)+" / "+pages.length;
 if(focus)tabs[current].focus({preventScroll:true});
}
tabs.forEach((b,i)=>b.onclick=()=>selectPage(i));
document.querySelector(".tabs").onkeydown=e=>{
 if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
 e.preventDefault();selectPage(e.key==="Home"?0:e.key==="End"?pages.length-1:current+(e.key==="ArrowLeft"?-1:1),true);
};
document.querySelector("#prev").onclick=()=>selectPage(current-1);
document.querySelector("#next").onclick=()=>selectPage(current+1);
const img=viewer.querySelector("img"),wrap=viewer.querySelector(".zoomPane"),zoom=document.querySelector("#zoom");
function scale(full){
 wrap.classList.toggle("full",full);zoom.textContent=full?"适应窗口":"原始大小";wrap.scrollTo(0,0);
}
img.onclick=zoom.onclick=()=>scale(!wrap.classList.contains("full"));
pages.forEach(panel=>panel.querySelector(".photo").onclick=()=>{
 const source=panel.querySelector("img");img.src=source.src;img.alt=source.alt;
 document.querySelector("#viewTitle").textContent=panel.querySelector("h2").textContent;
 scale(false);viewer.showModal();
});
document.querySelector("#dismiss").onclick=()=>viewer.close();
</script>
</body></html>'''


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--home",required=True)
    parser.add_argument("--flow",required=True)
    parser.add_argument("--picker")
    for kind in ("--baseline","--optimized"):
        parser.add_argument(kind,required=True,nargs=3)
    build(parser.parse_args())
