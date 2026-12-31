"""Stress-test UI rendering in a disposable view (no real agent or user content)."""
import statistics
from .browser import button, case, isolated, pick


def run():
    root=case("history")
    project=root/"时间线"
    project.mkdir()
    with isolated(root,1440,900) as page:
        pick(page,project)
        page.evaluate("""()=>{
          const s=structuredClone(state);
          Object.assign(s,{id:"a".repeat(32),generation:1,requirement:"复查三百六十条记录",
            created:Date.now()-400000,updated:Date.now(),status:"running",feed:[],allowance:120,checks:[]});
          for(let i=0;i<360;i++)s.feed.push({at:s.created+i*1000,generation:1,
            from:i%2?"you":s.lead,to:i%2?s.lead:"you",kind:i%2?"note":"response",
            message:"history-"+String(i).padStart(3,"0")+" · 复查项目流程和任务进度"});
          paint(s);
        }""")
        page.wait_for_timeout(320)
        times=page.evaluate("""async()=>{
          const samples=[];
          for(let i=0;i<7;i++){
            const s=structuredClone(state);
            s.version++;s.updated++;
            const t=performance.now();
            paint(s);
            await Promise.resolve();
            document.querySelector("#stream").getBoundingClientRect();
            samples.push(performance.now()-t);
            await new Promise(resolve=>requestAnimationFrame(resolve));
          }
          return samples;
        }""")
        print("history",page.locator("#messages article").count(),"articles",
              page.locator("#timeline .moment").count(),"timeline rows",
              page.locator("body *").count(),"DOM elements, median",round(statistics.median(times),1),"ms")
        assert page.locator("#messages").get_by_text("history-359",exact=False).count()==1
        assert 0<page.locator("#messages article").count()<=70
        assert 0<page.locator("#timeline .moment").count()<=8
        page.evaluate("""()=>{
          const stream=document.querySelector("#stream");
          stream.scrollTop=250;
          const text=document.querySelectorAll("#messages article .bubble")[4];
          const range=new Range();range.selectNodeContents(text);
          const s=getSelection();s.removeAllRanges();s.addRange(range);
        }""")
        page.wait_for_timeout(120)
        selection=page.evaluate("()=>getSelection().toString()")
        assert "history-" in selection
        y=page.locator("#stream").evaluate("e=>e.scrollTop")
        page.evaluate("""()=>{
          const s=structuredClone(state);s.version++;
          s.feed.push({at:Date.now(),generation:1,from:s.lead,to:"you",kind:"response",message:"消息末尾"});
          paint(s);
        }""")
        assert page.evaluate("()=>getSelection().toString()")==selection
        assert abs(page.locator("#stream").evaluate("e=>e.scrollTop")-y)<2
        page.evaluate("getSelection().removeAllRanges()")
        for _ in range(5):button(page,"olderMessages").click()
        assert page.locator("#messages article").count()==361
        assert page.locator("#messages").get_by_text("history-000",exact=False).count()==1
        page.locator(".earlier>summary").click()
        page.locator(".earlier .moment").first.wait_for()
        assert page.locator("#timeline .moment").count()>=360
        page.locator(".earlier>summary").click()
        page.evaluate("paint(structuredClone(state))")
        assert page.locator("#timeline .moment").count()<=8
        assert not any(project.iterdir())
        print("PASS history UI only, no outbound request")


if __name__=="__main__":
    run()
