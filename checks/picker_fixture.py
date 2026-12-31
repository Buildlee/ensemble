"""Deterministic picker interactions. Real engine coverage is in checks.providers."""


def fixture_picker(page):
    # Keep routine layout tests fully offline. Intercept only the read-only
    # discovery command, never the team save, worker or other interactions.
    page.evaluate("""()=>{
      const original=command;
      command=async (action,args)=>{
        if(action!=='probe')return original(action,args);
        const id=args.engine,e=state.engines[id];
        const models=id==='hermes'?['opencode-go/deepseek-v4.1-flash','opencode-go/other','deepseek/demo']:['demo'];
        Object.assign(e,{models,modelProviders:id==='hermes'?['opencode-go','opencode-go','deepseek']:['openai'],
          currentModel:models[0],modelCheckedAt:Date.now(),modelIssues:{test:'offline'},
          modelEfforts:id==='codex'?{demo:['low','medium','high']}:{}});
        return {engine:id,count:models.length};
      };
    }""")


def load_fixture(page):
    page.evaluate("""async()=>{
      await command("probe",{engine:"hermes"});
      const p=state.team.members.find(p=>p.engine==="hermes");
      if(p)p.model=state.engines.hermes.models[0];
    }""")
