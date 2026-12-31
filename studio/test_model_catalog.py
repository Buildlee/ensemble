"""Offline model choice tests. Fixtures never contain account data."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .engines import validate_team
from .model_catalog import directory, valid_id
from .provider_probe import chat_model, live_ids


class LocalModels(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)

    def put(self, name, payload):
        path = self.home/name
        path.parent.mkdir(exist_ok=True, parents=True)
        content = payload if isinstance(payload, str) else json.dumps(payload)
        path.write_text(content, encoding="utf-8-sig")

    def directory(self, key, presets=(), probe=None, **kwargs):
        return directory(key, presets, probe, home=self.home, hermes=self.home, **kwargs)

    def test_routes_keep_provider_and_nested_model_separate(self):
        self.put("config.yaml", """model:
  provider: gateway
  default: direct/one
providers:
  gateway:
    api_key: never-display
    models: [direct/one, direct/two]
  direct:
    models: [direct/one, two]
  inactive:
    enabled: false
    models: [disabled]
custom_providers:
  - {name: local, model: alpha}
fallback_providers:
  - {provider: backup, model: beta}
""")
        self.put("provider_models_cache.json", {
            "direct": {"models":["one", "three", {}, "bad model", "https://host/path"]},
            "custom:https://private.example#id":{"models":["hidden"]},
            "inactive":{"models":["disabled"]}, "archive":{"fallback":True,"models":["old"]},
        })
        self.assertEqual(self.directory("hermes", ["direct/one"])["models"], [])
        live = {"models":["gateway/direct/one","gateway/direct/two","direct/one","direct/two",
                          "direct/three","local/alpha","inactive/disabled","backup/beta","spam/fake"]}
        info = self.directory("hermes", ["direct/one"], live)
        self.assertEqual(info["currentModel"], "gateway/direct/one")
        self.assertEqual(info["models"],["gateway/direct/one","gateway/direct/two","direct/one","direct/two","local/alpha"])
        self.assertEqual(info["modelProviders"],["gateway","gateway","direct","direct","local"])
        self.assertNotIn("never-display", json.dumps(info))
        self.assertNotIn("private.example", json.dumps(info))

    def test_broken_sources_fail_closed_without_executing_yaml(self):
        self.put("config.yaml", "!!python/tuple [unsafe, fixture]")
        self.put("provider_models_cache.json", {"p":{"models":["ok","--bad",17]}})
        self.assertEqual(self.directory("hermes")["models"], [])
        self.put("config.yaml", "model: [")
        self.put("provider_models_cache.json", "{")
        info = self.directory("hermes", ["safe/local"])
        self.assertEqual(info["models"], [])
        self.assertEqual(info["modelProviders"], [])
        self.put(".codex/models_cache.json", {"models": [None, "string", {"slug":12}]})
        self.assertEqual(self.directory("codex")["models"], [])
        self.assertFalse(any(map(valid_id, ["sk-"+"0"*26, None, "-a", "a b", "x://local"])))

    def test_only_chat_metadata_is_eligible(self):
        self.assertEqual(chat_model({"id":"a","type":"chat"}),"a")
        for row in [{"type":"embedding"},{"type":"decision"},{"status":"deprecated"},
                    {"enabled":False},{"output_modalities":["audio"]},{"available":False},
                    {"id":"local/rerank-v1"},{"id":"https://host/path"},{"id":"-unsafe"}]:
            self.assertFalse(chat_model({"id":"a",**row}))
        with patch("studio.provider_probe.request.build_opener") as opener:
            for url in ("http://other.example/v1","https://x@y.invalid/v1","file:///not-allowed","https://x.invalid/?p=1"):
                self.assertEqual(live_ids(url,"credential","test"),([], "unverified"))
            opener.assert_not_called()
            reply=opener.return_value.open.return_value.__enter__.return_value
            reply.read.return_value=b'{"data":[{"id":"alpha"},{"id":"alpha"},{"id":"beta","type":"decision"}]}'
            self.assertEqual(live_ids("https://service.invalid/v1","credential","test"),(["alpha"],"ok"))
            self.assertEqual(opener.return_value.open.call_args.args[0].full_url,"https://service.invalid/v1/models")
            self.assertIsNone(opener.call_args.args[0].redirect_request(None))

    def test_hermes_duplicate_slugs_disabled_and_auth_routes(self):
        self.put("config.yaml", """model:
  provider: gateway
  default: vendor/one
providers:
  gateway: {models: [vendor/one]}
  disabled: {enabled: false}
  manual: {discover_models: false}
""")
        self.put("auth.json", {"credential_pool":{"vendor":[{"label":"not displayed"}],"empty":[]}})
        live = dict(models=["gateway/vendor/one","gateway/other","vendor/one","vendor/one","disabled/a",
                            "manual/a","empty/a","unknown/a","--bad",{}],
                    issues={"vendor":"secret","x/y":"offline","https://private":"manual","gateway":"offline"})
        v=self.directory("hermes",probe=live)
        self.assertEqual(v["models"],["gateway/vendor/one","vendor/one"])
        self.assertEqual(v["modelProviders"],["gateway","vendor"])
        self.assertEqual(v["modelIssues"],{"gateway":"offline"})
        self.assertNotIn("not displayed",json.dumps(v))

    def test_codex_lists_effort_per_visible_model_only(self):
        self.put(".codex/models_cache.json", {"models":[{"slug":"b","visibility":"list"},
                  {"slug":"internal","visibility":"hidden"}]})
        self.put(".codex/config.toml", 'model="a"\n[model_providers.other]\nname="other"')
        self.assertEqual(self.directory("codex")["models"], [])
        live={"models":["a","b"],"current":"a","authenticated":True,"provider":"openai",
              "modelEfforts":{"a":["high","xhigh","high","bad val"],"b":["low"]}}
        e=self.directory("codex",probe=live)
        self.assertEqual(e["models"],["a"])
        self.assertEqual(e["modelProviders"],["openai"])
        self.assertEqual(e["modelEfforts"],{"a":["high","xhigh"]})
        self.assertEqual(e["efforts"],["high","xhigh"])
        for extra in ({"current":"b"},{"authenticated":False},{"models":["b"]}):
            self.assertEqual(self.directory("codex",probe={**live,**extra})["models"],[])
        raw=dict(members=[dict(id="m1",name="Name",engine="codex",model="a",effort="xhigh")],
                 lead="m1",budget=32,parallel=3,rounds=2)
        engines={"codex":dict(e,kind="codex",ready=True)}
        self.assertEqual(validate_team(raw,engines)["members"][0]["effort"],"xhigh")
        raw["members"][0]["model"]="b"
        with self.assertRaisesRegex(ValueError,"推理强度"):
            validate_team(raw,engines)

    def test_opencode_only_configured_providers_and_current_probe(self):
        self.put(".config/opencode/opencode.json", {"model":"local/a","provider":{
            "local":{"models":{"z":{}}},"disabled":{}}})
        self.put(".config/opencode/opencode.jsonc", """{ // do not lose json settings
           "url":"http://not-a-comment", "disabled_providers":["disabled",],
           "provider":{"local":{"blacklist":["d"]}}, /* keep */
        }""")
        self.put(".cache/opencode/models.json", {
            "local":{"models":{"a":{},"b":{},"c":{"status":"deprecated"},"d":{}}},
            "disabled":{"models":{"q":{}}},"not-linked":{"models":{"q":{}}}})
        self.assertEqual(self.directory("opencode")["models"],[])
        now={"current":"local/b","models":["local/b","local/b","local/q","-bad","local/d",
                                         "disabled/a","not-linked/a"],"checkedAt":123}
        live=self.directory("opencode",["stale/other"],now)
        self.assertEqual(live["models"],["local/b","local/q"])
        self.assertEqual(live["modelProviders"],["local","local"])
        self.assertEqual(live["modelCheckedAt"],123)
        self.put(".config/opencode/opencode.jsonc", '{"enabled_providers":["local"],"provider":{"local":{"whitelist":["q"]}}}')
        self.assertEqual(self.directory("opencode",probe=now)["models"],["local/q"])

    def test_empty_or_absent_probe_never_reuses_a_saved_list(self):
        for key in ("antigravity","opencode","hermes","codex"):
            for probe in ({},{"models":[],"checkedAt":10,"current":"vendor/stale"}):
                entry=self.directory(key,["vendor/preset"],probe)
                self.assertEqual(entry["models"],[])
                self.assertEqual(entry["efforts"],[])
        live=self.directory("antigravity",[],{"models":["gemini-x","gemini-x"],"current":"other"})
        self.assertEqual(live["modelProviders"],["google"])
        self.assertEqual(live["currentModel"],"")

    def test_custom_engine_and_malformed_local_cache(self):
        info=self.directory("p",["b","c"],{"models":["a","b"],"efforts":["low","bad key"]},builtin=False)
        self.assertEqual(info["models"],["a","b"])
        self.assertEqual(info["modelProviders"],["local","local"])
        self.assertEqual(self.directory("p",["b","c"],builtin=False)["models"],["b","c"])
        self.assertEqual(info["efforts"],["low"])
        self.assertEqual(len(self.directory("a",[],{"models":[str(i) for i in range(800)]},builtin=False)["models"]),500)

    def test_codex_selection_reaches_command_and_resume_without_prompt(self):
        from .bridge import ReadOnlyCodex, builtin_config
        from agent_bridge.config import EnvConfig
        from agent_bridge.models import Session
        agent=builtin_config("codex",self.home)
        adapter=ReadOnlyCodex(agent,self.home,EnvConfig())
        from . import bridge
        for resume in ("", "mock-id"):
            for level in ("low","high","max","xhigh","ultra","persistent"):
                session=Session(session_id="isolated",agent="codex",cwd=str(self.home),
                                model="demo",effort=level)
                task=SimpleNamespace(model=None,effort=None,cwd=None)
                if resume:
                    session.native_session_id=resume
                with patch.object(bridge,"visual_input",return_value=None), \
                     patch("agent_bridge.adapters.codex.resolve_codex_command",return_value=["codex"]):
                    args=adapter._build_cmd(session,task)
                self.assertEqual([a for a in args if a.startswith("model_reasoning_effort=")],
                                 [f'model_reasoning_effort="{level}"'])
                self.assertEqual(args[args.index("--sandbox")+1],"read-only")
                self.assertNotIn("--approve-for-me",args)
                self.assertEqual(args[-1],"-")
                if resume:
                    self.assertLess(args.index(f'model_reasoning_effort="{level}"'),args.index("resume"))
                    self.assertEqual(args[-2],resume)
