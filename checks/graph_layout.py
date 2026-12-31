"""Geometry, keyboard, escaping, history and narrow-screen checks on local UI data."""
from .browser import button, case, isolated, snap
from .relations import check_geometry, hit_wire


def run():
    root=case("link-layout")
    with isolated(root,1520,920,scale=1.25) as page:
        page.evaluate("""()=>{
          window.previewTeam=n=>{
            const m=state.team.members[0];
            const members=Array.from({length:n},(_,i)=>({...m,id:'m'+(i+1),
                name:['角色 A','角色 B','角色 C','角色 D'][i]||('长成员名012345测试'+i)}));
            const id='preview-'+n,roles=Object.fromEntries(members.map(p=>[p.id,p]));
            const feed=[];
            let at=Date.now()-60000;
            function note(from,to,kind,message){
              feed.push({from,to,kind,at:at++,generation:2,message:message||kind});
            }
            feed.push({from:'m1',to:'m2',kind:'consult',at,message:'上一轮不显示',generation:1});
            for(let i=1;i<=n;i++){
              if(i===n)continue;
              note('m'+n,'m'+i,'assign','关联分工 '+i);
              note('m'+i,'m'+n,'complete','已完成 '+i);
            }
            for(let i=1;i<=n-1;i++)for(let j=i+1;j<n;j++){
              note('m'+i,'m'+j,'consult','检查 <img src=x onerror=alert(1)> '+i+' - '+j);
              note('m'+j,'m'+i,'reply','回复 '+i+' - '+j);
            }
            note('m1','project','read','无关记录');
            note('m1','m1','assign','给自己');
            paint({...state,id,team:{...state.team,lead:'m'+n,members},roles,lead:'m'+n,generation:2,
                   turns:[],queue:[],feed,status:'done',version:n,checks:[],pendingGates:[],created:at,
                   requirement:'检查关系布局',report:'完成',allowance:20,gate:null});
            showTaskView(false);paintBottom();chatMode('map');
          };
        }""")
        for width,height in ((1610,1000),(1190,750),(860,720),(440,800)):
            page.set_viewport_size({"width":width,"height":height})
            for count in (1,2,3,4,5,8,11,16):
                page.evaluate("n=>previewTeam(n)",count)
                page.wait_for_timeout(160)
                assert page.locator("#world .node").count()==count
                assert page.evaluate("()=>links.size")==count*(count-1)//2
                check_geometry(page)
                if count==1:
                    assert not page.locator("#world .edge").count()
                    continue
                if count>=4:
                    if count==5:
                        assert page.locator("#world button.link-tag").count()==8
                        assert page.locator("#world button.route-tag").count()==4
                        button(page,"allLinks").click()
                        page.locator('#linkLog [data-pair="m1:m4"]').press("Enter")
                        assert page.locator('#world button[data-pair="m1:m4"]').count()==1
                        check_geometry(page)
                        page.keyboard.press("Escape")
                    key="m1:m2"
                    button(page,"allLinks").click()
                    assert page.locator("#linkLog button").count()==count*(count-1)//2
                    page.locator(f'#linkLog [data-pair="{key}"]').press("Enter")
                    log=page.locator("#linkLog")
                    assert "回复 1 - 2" in log.inner_text() and "<img" in log.inner_text()
                    assert "上一轮" not in log.inner_text() and "无关记录" not in log.inner_text()
                    assert not log.locator('img').count()
                    assert page.locator(f'button.link-tag[data-pair="{key}"]').get_attribute('aria-pressed')=='true'
                    check_geometry(page)
                    if count in (5,16) and width in (440,1610):
                        snap(page,root,f"team-{width}-{count}")
                    page.keyboard.press("Escape")
                elif width>600:
                    hit_wire(page,f"m1:m{count}")
                    button(page,"closeLink").click()
                assert page.locator("#linkDetails").is_hidden()
        page.set_viewport_size({"width":1490,"height":900})
        page.evaluate("()=>previewTeam(4)")
        page.wait_for_timeout(250)
        hit_wire(page,"m1:m2")
        page.evaluate("""()=>{
          function emit(k){
            const feed=state.feed.concat({generation:2,kind:'feedback',at:Date.now(),from:'m1',to:'m2',
              message:'反馈 '+k+' '+'正文'.repeat(250)});
            paint({...state,version:state.version+1,feed});
          }
          for(let i=0;i<4;i++)emit(i);
          window.emitLink=emit;
        }""")
        assert page.locator('#linkLog .link-row').first.inner_text().find('反馈 3')>=0
        page.locator('#linkLog').evaluate("el=>el.scrollTop=el.scrollHeight")
        old=page.locator('#linkLog .link-row').last.bounding_box()
        page.evaluate("()=>emitLink(4)")
        new=page.locator('#linkLog .link-row').last.bounding_box()
        assert abs(old["y"]-new["y"])<2
        page.evaluate("()=>paint({...state,generation:3,feed:[...state.feed],version:state.version+1})")
        assert page.locator('#linkDetails').is_hidden()
        assert page.evaluate("()=>!links.size")
        page.evaluate("""()=>{
          const m={at:Date.now(),generation:3,threadId:'choice'};
          const feed=[
            {...m,from:'m1',to:'m2',kind:'consult',message:'支持两种尺寸吗？'},
            {...m,from:'m2',to:'m1',kind:'reply',message:'只能保留一种。'},
            {...m,from:'m1',to:'m4',kind:'conflict',message:'尺寸有分歧'},
            {...m,from:'m4',to:'you',kind:'ask',message:'选哪一种？'},
            {...m,from:'you',to:'m4',kind:'decision',message:'使用标准尺寸'},
            {...m,from:'m4',to:'m1',kind:'resolve',cc:'m2',message:'已确认标准尺寸'}
          ];
          paint({...state,feed,version:state.version+1});
        }""")
        page.wait_for_timeout(120)
        hit_wire(page,"m1:m2")
        assert page.locator("#linkLog .link-row").count()==2
        page.locator("#linkContext").click()
        assert "使用标准尺寸" in page.locator("#drawerBody").inner_text()
        page.keyboard.press("Escape")
        assert page.locator("#linkDetails").is_visible()
        print("PASS 32 graph layouts, different leads, pair isolation, message escaping, scroll and generation reset")


if __name__=="__main__":
    run()
