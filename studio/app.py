"""Command processing and durable state for the local workspace."""
import asyncio
from contextlib import suppress
from importlib import import_module
import json
import re
import sys
import threading

from .common import BACKUPS, LIVE, dump_json, error, now, read, save, save_bytes, text, uid
from .engines import catalog, default_team, extension, starter_team, validate_team
from .project import Project, create_playground, diff
from .scheduling import can_decide, held_jobs, pending_dependencies, questions, waits_on_decision
from .protocol import TITLES, initial, job, people, say
from .runner import Runner, on_decision, route_inquiry, session_for
from . import activity, api_providers, evidence as validation, materials, paths, resources, verify
from . import availability, agy_proxy, diagnostics, google_region


def emit(obj):
    sys.stdout.buffer.write(b"AGFLOW " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    sys.stdout.buffer.flush()


class App:
    def __init__(self, root, reg, notify=emit, backups=None):
        self.root, self.reg, self.notify = root, reg, notify
        self.backups = backups or (BACKUPS if root == LIVE else root/"backups")
        self.library = root/"library.json"
        self.config = read(self.library, {"active": "", "engines": {}, "models": {}, "recent": [],
                                          "profiles": {}, "history": [], "project": None})
        self.project = self.task = self.trust = self.preview = None
        self.wake = asyncio.Event()
        self.validation_token = self.validation_data = self.validation_stamp = None
        self.validation_lock = asyncio.Lock()
        self._write_lock = threading.Lock()
        self._gen_lock = threading.Lock()
        self._save_gens = {}
        self._flush_task = None
        self._flush_dirty = False
        self.st = self.load(self.config["active"])
        self.seq = 0
        self._full_state_token = None
        # A saved handshake is not a current list. Restore image support
        # independently, and drop historical model choices on the next save.
        self.config["models"] = {k:{"image":v["image"]} for k,v in self.config.get("models", {}).items()
                                 if isinstance(v, dict) and type(v.get("image")) is bool}
        self.discovery = dict(self.config["models"])
        self.api_list = api_providers.load_providers(self.root)
        self.engines = catalog(self.config["engines"], self.discovery, self.api_list)

    def load(self, identifier):
        if not identifier:
            return {}
        if not re.fullmatch("[a-f0-9]{32}", identifier):
            raise ValueError("无效会话")
        st = read(self.root/"runs"/(identifier+".json"))
        if not st or st["id"] != identifier:
            raise ValueError("找不到所选开发会话")
        if st["status"] == "running":
            st.update(status="paused", error="上次运行中断，请检查后继续。已完成的任务会保留。")
        if st["status"] == "applying":
            st.update(status="interrupted", error="写入中断。请检查本地变更和备份清单，不能自动重复写入。")
        availability.recover_legacy(self.root, st)
        return st

    def profile(self, path):
        return self.config["profiles"].get(path, self.config.get("lastTeam") or default_team(self.engines))

    def view(self):
        st, conf = self.st, self.config
        meta = st.get("project") or conf.get("project")
        team = st.get("team") or self.profile(meta["path"] if meta else "")
        held = held_jobs(st)
        view = {k: st[k] for k in ("requirement", "checks", "lead", "verdicts", "feed", "reviewKey",
                                   "report", "error", "created", "updated", "backup", "allowance", "generation",
                                   "conflicts", "verification", "revision", "pauseRequested")
                if k in st}
        view.update(id=st.get("id", ""), status=st.get("status", "idle"), version=self.seq,
                    project=meta, team=team, lead=team["lead"], folder=meta["path"] if meta else "",
                    engines=self.engines, roles={p["id"]:p for p in team["members"]},
                    recent=conf["recent"][:12], history=conf["history"][:80],
                    turns=[diagnostics.public_turn(t) for t in st.get("turns", [])],
                    launchFailures=st.get("launchFailures", []) if st.get("status") == "error" else [],
                    gate={k:v for k,v in (st.get("gate") or {}).items() if k!="context"} or None,
                    gateReady=can_decide(st), pendingGates=[
                        dict(id=g["id"], subject=g.get("subject") or g["message"][:70],
                             key=g.get("context",{}).get("schedule",{}).get("key"),
                             participants=[g["context"][k] for k in ("requester","peer")
                                           if k in g.get("context",{})])
                        for g in questions(st)],
                    queue=[dict(id=j["id"], role=j["role"], kind=j["kind"], title=TITLES[j["kind"]], task=j["task"],
                                source=j["source"], schedule=j.get("schedule"),
                                blockedBy=pending_dependencies(st["queue"], j, held),
                                held=waits_on_decision(j, held)) for j in st.get("queue", [])[:30]])
        next_team = conf["profiles"].get(meta["path"]) if meta else None
        view["nextTeam"] = next_team if st and next_team != team else None
        view["templates"] = conf.get("templates", [])
        view["providerIssue"] = availability.issue(st)
        view["paths"] = paths.paths_summary(self.root)
        view["proxy"] = api_providers.load_proxy(self.root)
        view["apiProviders"] = list(self.api_list.values())
        view["hasResources"] = bool(resources.available_origins())
        view["needsOnboarding"] = (not conf.get("onboardingDone") and not conf.get("history"))
        gen = st.get("generation", 1)
        in_tok = out_tok = 0
        for row in st.get("turns", []):
            if (row.get("generation", 1) == gen) and isinstance(row.get("usage"), dict):
                in_tok += int(row["usage"].get("input_tokens") or 0)
                out_tok += int(row["usage"].get("output_tokens") or 0)
        if in_tok or out_tok:
            view["usage"] = {"input_tokens": in_tok, "output_tokens": out_tok, "total_tokens": in_tok + out_tok}
        if hasattr(getattr(self, "reg", None), "runtime"):
            view["runtime"] = {t["role"]: entry for t in st.get("turns", []) if t.get("session")
                               and (entry := self.reg.runtime(t["session"]))}
        pending = st.get("pendingQuestion") or next((j for j in st.get("queue", []) if j["kind"] == "inquiry"), None)
        view["inquiry"] = pending["role"] if pending else None
        if view["gate"]:
            ctx = st["gate"].get("context", {})
            view["gate"]["threadId"] = ctx.get("threadId")
            view["gate"]["participants"] = list(dict.fromkeys(
                ctx[k] for k in ("requester", "peer") if ctx.get(k) in view["roles"]))
        if st:
            evidence = activity.details(self.root, st)
            if evidence:
                view["activity"] = evidence
            if (getattr(self, "validation_data", None)
                    and self.validation_token == (validation.identity(st), st.get("status"))):
                view["validation"] = self.validation_data
        return view

    def _ensure_save_state(self):
        if "_write_lock" not in self.__dict__:
            self._write_lock = threading.Lock()
            self._gen_lock = threading.Lock()
            self._save_gens = {}

    def _reserve_gen(self, path):
        self._ensure_save_state()
        key = str(path)
        with self._gen_lock:
            gen = self._save_gens.get(key, 0) + 1
            self._save_gens[key] = gen
            return gen

    def _write_bytes_ordered(self, path, raw, gen=None):
        self._ensure_save_state()
        key = str(path)
        with self._write_lock:
            with self._gen_lock:
                if gen is None:
                    gen = self._save_gens.get(key, 0) + 1
                    self._save_gens[key] = gen
                elif gen < self._save_gens.get(key, 0):
                    return False
            save_bytes(path, raw)
            return True

    def _write_snapshot_sync(self, run_path, run_bytes, run_gen, lib_path, lib_bytes, lib_gen):
        wrote = False
        if run_path is not None and run_bytes is not None:
            wrote = self._write_bytes_ordered(run_path, run_bytes, run_gen) or wrote
        if lib_bytes is not None:
            wrote = self._write_bytes_ordered(lib_path, lib_bytes, lib_gen) or wrote
        return wrote

    async def _flush_loop(self):
        current = asyncio.current_task()
        try:
            while True:
                await asyncio.sleep(0.15)
                if not self._flush_dirty:
                    break
                self._flush_dirty = False
                st = self.st
                run_path = (self.root / "runs" / (st["id"] + ".json")) if st else None
                run_bytes = dump_json(st).encode("utf-8") if st else None
                lib_bytes = dump_json(self.config).encode("utf-8")
                run_gen = self._reserve_gen(run_path) if run_path is not None else None
                lib_gen = self._reserve_gen(self.library)
                await asyncio.to_thread(
                    self._write_snapshot_sync,
                    run_path, run_bytes, run_gen,
                    self.library, lib_bytes, lib_gen,
                )
                if not self._flush_dirty:
                    break
        finally:
            if self._flush_task is current:
                self._flush_task = None

    def flush_pending(self):
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
        self._flush_task = None
        self._flush_dirty = False

    def persist(self, *, defer=False):
        st, conf = self.st, self.config
        if st:
            st.update(updated=now(), rev=st["rev"]+1)
            record = dict(id=st["id"], title=st["requirement"][:68], updated=st["updated"],
                          name=st["project"]["name"], path=st["project"]["path"], status=st["status"])
            conf["history"] = [record]+[r for r in conf["history"] if r["id"] != st["id"]]
        if defer:
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                defer = False
        if defer:
            if hasattr(getattr(self, "reg", None), "retime"):
                self.reg.retime(self.st)
            conf["active"] = st.get("id", "")
            self._flush_dirty = True
            if self._flush_task is None or self._flush_task.done():
                self._flush_task = loop.create_task(self._flush_loop())
            self._emit_state()
            return
        self.flush_pending()
        if st:
            self._write_bytes_ordered(self.root/"runs"/(st["id"]+".json"), dump_json(st).encode("utf-8"))
        self.publish_library()

    async def sync_validation(self, force=False):
        async with self.validation_lock:
            st = self.st
            key = validation.identity(st)
            if not key:
                self.validation_token = self.validation_data = self.validation_stamp = None
                return None
            token = (key, st["status"])
            stamp = await asyncio.to_thread(validation.stamp,self.root,st)
            if not force and token == self.validation_token and self.validation_stamp == stamp:
                return self.validation_data
            value = await asyncio.to_thread(validation.details,self.root,st) if stamp else None
            if st is not self.st or token != (validation.identity(st), st["status"]):
                return None
            changed = self.validation_data != value or (token != self.validation_token and value is not None)
            self.validation_token, self.validation_stamp, self.validation_data = token, stamp, value
            if changed:
                self.runtime_changed()
            return value

    async def watch_validation(self):
        # Only stat the current pointer between changes. Rehash inputs off the
        # event loop on entry, on publication and before any write.
        while True:
            with suppress(OSError,ValueError):
                await self.sync_validation()
            await asyncio.sleep(2)

    def _emit_state(self):
        st = self.st
        self.seq += 1
        self._full_state_token = (st.get("id", ""), st.get("generation", 1)) if st else ("", 1)
        self.notify({"state": self.view()})

    def runtime_changed(self):
        # Transient process/evidence updates must not rewrite the saved review
        # or resend the full conversation snapshot when the active session matches.
        st = self.st
        token = (st.get("id", ""), st.get("generation", 1)) if st else ("", 1)
        if self.seq > 0 and getattr(self, "_full_state_token", None) == token:
            self.seq += 1
            patch = {"version": self.seq, "id": token[0], "generation": token[1]}
            if hasattr(getattr(self, "reg", None), "runtime"):
                patch["runtime"] = {t["role"]: entry for t in st.get("turns", []) if t.get("session")
                                    and (entry := self.reg.runtime(t["session"]))}
            if st:
                evidence = activity.details(self.root, st)
                if evidence:
                    patch["activity"] = evidence
                if (getattr(self, "validation_data", None)
                        and self.validation_token == (validation.identity(st), st.get("status"))):
                    patch["validation"] = self.validation_data
            self.notify({"patch": patch})
            return
        self._emit_state()

    def publish_library(self):
        # Selecting a record or editing preferences is not progress on a project.
        if hasattr(getattr(self, "reg", None), "retime"):
            self.reg.retime(self.st)
        self.config["active"] = self.st.get("id", "")
        self._write_bytes_ordered(self.library, dump_json(self.config).encode("utf-8"))
        self._emit_state()

    async def selected(self, raw, refresh=False):
        if refresh or not self.project or str(self.project.root) != raw:
            self.project = await asyncio.to_thread(Project, raw)
        return self.project

    def remember(self, proj):
        meta = proj.meta()
        self.config.update(project=meta, recent=([meta]+[p for p in self.config["recent"]
                              if p["path"] != meta["path"]])[:20])

    def active(self):
        return self.task and not self.task.done()

    def run(self):
        self.preview = None
        self.st.pop("launchFailures", None)
        self.wake.clear()
        self.st.update(status="running", pauseRequested=False, error="", conflicts=[], verification=None)
        self.persist()
        self.task = asyncio.create_task(self.dispatch())

    async def bridge(self):
        # Heavy ACP/MCP imports run off the event loop. The command handler
        # serializes engine management, and only one runner can own the queue.
        if self.reg is None:
            adapters = await asyncio.to_thread(import_module, ".bridge", __package__)
            reg = adapters.registry(self.root, self.api_list)
            try:
                await reg.start()
            except BaseException:
                with suppress(Exception):
                    await reg.stop()
                raise
            self.reg = reg
            if hasattr(reg, "retime"):
                reg.resources_changed = self.runtime_changed
                reg.retime(self.st)
        return self.reg

    async def dispatch(self):
        try:
            reg = await self.bridge()
        except Exception as exc:
            diagnostics.before_dispatch(self.st, exc)
            self.st.update(status="error", pauseRequested=False, error=diagnostics.clean(error(exc)))
            self.persist()
            return
        router = Runner(reg, self.root, self.st, self.project, self.persist, self.config["engines"], self.wake)
        await router.run()

    async def pause(self):
        if self.active():
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            if self.st["status"] == "running":
                self.st.update(status="paused", error="已暂停")
                self.persist()

    async def manage(self, action, cmd):
        conf = self.config
        if action == "enginePreview":
            spec = await asyncio.to_thread(extension, cmd.get("engine", {}))
            self.trust = (uid(), spec, now())
            return {"confirm": self.trust[0], "engine": spec}
        if action == "engineTrust":
            if not self.trust or self.trust[0] != cmd.get("confirm") or now()-self.trust[2] > 300000:
                raise ValueError("请重新核对入口和参数")
            _, spec, _ = self.trust
            self.trust = None
            if any(v["label"].casefold() == spec["label"].casefold() for v in self.engines.values()):
                raise ValueError("已有同名引擎，请使用新名字")
            key = "local_"+uid()[:12]
            adapters = await asyncio.to_thread(import_module, ".bridge", __package__)
            cfg = await asyncio.to_thread(adapters.custom_config, key, spec)
            if self.reg is not None:
                self.reg.config.agents[key] = cfg
            conf["engines"][key] = spec
        elif action == "engineForget":
            key = cmd.get("engine")
            if key not in conf["engines"]:
                raise ValueError("无法移除内置引擎")
            if any(p["engine"] == key for p in self.st.get("team", {}).get("members", [])) and self.st["status"] not in ("done", "archived"):
                raise ValueError("当前任务仍需该引擎，请先结束或切换")
            del conf["engines"][key]
            conf["models"].pop(key, None)
            self.discovery.pop(key, None)
            if self.reg is not None:
                self.reg.config.agents.pop(key, None)
        elif action == "probe":
            key = cmd.get("engine")
            if key not in self.engines:
                raise ValueError("未知引擎")
            try:
                if not self.engines[key]["ready"]:
                    raise ValueError("找不到本机程序源文件")
                if api_providers.is_api_engine(key):
                    info = await asyncio.to_thread(api_providers.probe_models, key, self.root)
                elif key == "hermes":
                    from .live_models import hermes_catalog
                    info = await asyncio.to_thread(hermes_catalog)
                elif key == "codex":
                    from .live_models import codex_catalog
                    info = await codex_catalog(self.engines[key]["path"], self.root/"probe")
                else:
                    reg = await self.bridge()
                    from .bridge import custom_config, probe
                    if key in conf["engines"]:
                        reg.config.agents[key] = await asyncio.to_thread(custom_config, key, conf["engines"][key])
                    info = await probe(reg.config.get(key), reg, self.root)
            except google_region.RegionError as exc:
                notice = str(exc) if str(exc) in google_region.MESSAGES else google_region.UNKNOWN
                info = {"models":[], "regionNotice":notice}
            except agy_proxy.ProxyUnavailable:
                info = {"models":[], "issues":{"proxy":"offline"}}
            except Exception:
                # Never show the last successful list after a failed refresh.
                info = {"models":[], "issues":{key:"unverified"}}
            info["checkedAt"] = now()
            self.discovery[key] = info
            if type(info.get("image")) is bool:
                conf["models"][key] = {"image":info["image"]}
                self._write_bytes_ordered(self.library, dump_json(conf).encode("utf-8"))
            self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
            self._emit_state()
            return {"engine":key, "count":len(self.engines[key]["models"])}
        else:
            raise ValueError("未知引擎操作")
        self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
        self.publish_library()
        return {"engine": key}

    async def command(self, cmd):
        st, conf = self.st, self.config
        if not isinstance(cmd, dict) or cmd.get("id") != st.get("id", ""):
            raise ValueError("页面已过期，请先查看最新状态")
        action = cmd.get("action")
        status = st.get("status", "idle")
        if action == "showTests":
            import os
            from pathlib import Path
            if (not self.preview or self.preview["id"] != st.get("id")
                    or self.preview["key"] != st.get("reviewKey") or status != "review"
                    or cmd.get("nonce") != self.preview["nonce"]):
                raise ValueError("请重新准备测试副本")
            folder = Path(self.preview["path"])
            if (folder.resolve() != folder or folder.name != "source" or not folder.is_dir()
                    or folder.parent.parent != self.root/"checks"):
                raise ValueError("测试副本路径无效")
            os.startfile(folder)
            return {}
        if action == "openDataDir":
            import os
            self.root.mkdir(parents=True, exist_ok=True)
            os.startfile(self.root)
            return {}
        if action == "onboardingDone":
            conf["onboardingDone"] = True
            self.publish_library()
            return {}
        if action == "resourceCatalog":
            return await asyncio.to_thread(resources.catalog)
        if action == "detect":
            self.discovery = dict(conf["models"])
            self.api_list = api_providers.load_providers(self.root)
            self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
            self._emit_state()
            return {}
        if action == "proxySave":
            saved_proxy = await asyncio.to_thread(api_providers.save_proxy, cmd.get("proxy", {}), self.root)
            self._emit_state()
            return {"proxy": saved_proxy}
        if action == "localModelsDetect":
            services = await asyncio.to_thread(api_providers.detect_local_services)
            return {"services": services}
        if action == "apiProviderTest":
            payload = cmd.get("provider") or {}
            key = payload.get("id") or ""
            result = await asyncio.to_thread(
                api_providers.probe_models, key, self.root,
                base_url=payload.get("baseUrl"), api_key=payload.get("apiKey"),
            )
            return result
        if action == "apiProviderSave":
            if status == "applying":
                raise ValueError("正在写入项目，请稍后再保存")
            saved_api = await asyncio.to_thread(api_providers.save_provider, cmd.get("provider", {}), self.root)
            key = saved_api["id"]
            self.api_list = api_providers.load_providers(self.root)
            if self.reg is not None:
                adapters = await asyncio.to_thread(import_module, ".bridge", __package__)
                self.reg.config.agents[key] = await asyncio.to_thread(adapters.api_config, key, saved_api, self.root)
            self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
            probe_ok = None
            probe_warning = ""
            if cmd.get("probe"):
                try:
                    info = await asyncio.to_thread(api_providers.probe_models, key, self.root, timeout=5.0)
                    probe_ok = True
                    discovered = [m for m in (info.get("models") or []) if isinstance(m, str) and m]
                    existing_models = saved_api.get("models") or []
                    merged = list(dict.fromkeys([*existing_models, *discovered]))[:200]
                    default_model = saved_api.get("defaultModel") or info.get("current") or (merged[0] if merged else "")
                    if discovered and (merged != existing_models or default_model != saved_api.get("defaultModel")):
                        updated = {
                            "id": key,
                            "label": saved_api["label"],
                            "baseUrl": saved_api["baseUrl"],
                            "defaultModel": default_model,
                            "models": merged,
                            "jsonMode": saved_api.get("jsonMode", False),
                            "supportsImage": saved_api.get("supportsImage", False),
                        }
                        saved_api = await asyncio.to_thread(api_providers.save_provider, updated, self.root)
                        self.api_list = api_providers.load_providers(self.root)
                        if self.reg is not None:
                            adapters = await asyncio.to_thread(import_module, ".bridge", __package__)
                            self.reg.config.agents[key] = await asyncio.to_thread(adapters.api_config, key, saved_api, self.root)
                        self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
                        probe_warning = f"已连通，已回填 {len(merged)} 个可用模型"
                except Exception as exc:
                    probe_ok = False
                    probe_warning = error(exc)
            starter_created = False
            if cmd.get("createStarter"):
                team = starter_team(self.engines, key)
                if team["members"]:
                    meta = st.get("project") or conf.get("project")
                    if meta:
                        conf["profiles"][meta["path"]] = team
                    conf["lastTeam"] = resources.independent(team)
                    conf["onboardingDone"] = True
                    starter_created = True
            self.publish_library()
            return {"provider": saved_api, "starterCreated": starter_created,
                    "probeOk": probe_ok, "probeWarning": probe_warning}
        if action == "apiProviderDelete":
            if self.active():
                raise ValueError("请先暂停正在执行的任务")
            key = cmd.get("id")
            if any(p["engine"] == key for p in self.st.get("team", {}).get("members", [])) and self.st.get("status") not in ("done", "archived"):
                raise ValueError("当前任务仍需该 API 引擎，请先结束或切换")
            await asyncio.to_thread(api_providers.delete_provider, key, self.root)
            self.api_list = api_providers.load_providers(self.root)
            self.discovery.pop(key, None)
            if self.reg is not None:
                self.reg.config.agents.pop(key, None)
            self.engines = await asyncio.to_thread(catalog, conf["engines"], self.discovery, self.api_list)
            self.publish_library()
            return {}
        if action == "createStarterTeam":
            if status == "applying":
                raise ValueError("正在写入项目，请稍后再保存")
            team = starter_team(self.engines, cmd.get("engine"))
            if not team["members"]:
                raise ValueError("请先配置一个 API 服务商或接入本地 Agent CLI")
            meta = st.get("project") or conf.get("project")
            if meta:
                conf["profiles"][meta["path"]] = team
            conf["lastTeam"] = resources.independent(team)
            conf["onboardingDone"] = True
            self.publish_library()
            return {"team": team}
        if action in ("template", "team"):
            if status == "applying":
                raise ValueError("正在写入项目，请稍后再保存")
            team = validate_team(cmd.get("team"), self.engines)
            if action == "template":
                name = text(cmd.get("name"), "模板名称", 36)
                saved = conf.setdefault("templates", [])
                if any(t["name"].casefold() == name.casefold() for t in saved):
                    raise ValueError("已有同名模板，请换一个名称")
                saved.append(dict(id=uid(), name=name, team=resources.independent(team)))
            else:
                meta = st.get("project") or conf.get("project")
                if any(p.get("resources") for p in team["members"]):
                    if not meta or meta["path"] != cmd.get("path"):
                        raise ValueError("请先选择资源所属的本地项目")
                    await asyncio.to_thread(resources.check, team)
                if meta:
                    conf["profiles"][meta["path"]] = team
                    conf["project"] = meta
                conf["lastTeam"] = resources.independent(team)
            # Never replace an existing conversation's member or session IDs.
            self.publish_library()
            return {"pending": bool(st and team != st["team"])}
        if action == "inquire":
            actor = cmd.get("role")
            if (not st or status not in ("waiting", "review", "running") or st.get("pendingQuestion")
                    or any(j["kind"] in ("inquiry", "compare") for j in st["queue"])
                    or cmd.get("generation") != st.get("generation") or cmd.get("stage") != status
                    or (st.get("gate") or {}).get("id") != cmd.get("gate")
                    or st.get("reviewKey") != cmd.get("key")):
                raise ValueError("任务进度已变化，请重新查看成员会话")
            if actor not in people(st) or not session_for(st, actor):
                raise ValueError("该成员还没有可继续的会话")
            content = text(cmd.get("message"), "追问", 1500)
            if not self.active():
                await self.selected(st["project"]["path"], True)
            st["pendingQuestion"] = job("inquiry", actor, content, "you")
            say(st, "you", actor, content, "inquire")
            if self.active():
                self.persist()
                self.wake.set()
            else:
                route_inquiry(st)
                self.run()
            return {}
        if action == "endInquiry":
            current = st.get("queue", [None])[0] if st.get("queue") else None
            if (self.active() or status not in ("paused", "error") or not current
                    or current.get("kind") != "inquiry" or current["id"] != cmd.get("job")):
                raise ValueError("没有可取消的追问")
            st["queue"].pop(0)
            st.update(current["restore"])
            if st["status"] == "running":
                st.update(status="paused", error="追问已取消，原任务已暂停。")
            self.persist()
            return {}

        if action in ("validation", "validationImage"):
            if not validation.identity(st) or st["reviewKey"] != cmd.get("key"):
                raise ValueError("交付版本已变化，请重新查看")
            if action == "validationImage":
                return await asyncio.to_thread(validation.image,self.root,st,cmd.get("report"),cmd.get("index"))
            return {"validation":await self.sync_validation(True)}
        if action == "activityImage":
            return await asyncio.to_thread(activity.image, self.root, st, cmd.get("index"))
        if action == "activityReport":
            import os
            folder = await asyncio.to_thread(activity.report_directory, self.root, st)
            os.startfile(folder)
            return {}
        if action == "attachment":
            return materials.preview(self.root, st, cmd.get("key"))
        if action == "previewWeb":
            from .preview import open_page
            return await open_page(st, cmd)
        if action == "diff":
            rel = cmd.get("path")
            if not st or rel not in st["drafts"]:
                raise ValueError("没有此文件的草稿")
            entry = st["drafts"][rel]
            lines = diff(rel, entry)
            return {"path": rel, "lines": lines, "contents": entry["after"], "reviewKey": st.get("reviewKey")}
        if action == "pauseAfter" and self.active() and status == "running":
            st["pauseRequested"] = cmd.get("enabled") is True
            self.persist()
            self.wake.set()
            return {}
        if action == "pause" and self.active():
            await self.pause()
            return {}
        if action in ("compare","decide"):
            # A decision and an unrelated call can coexist. A queued response
            # wakes the owner, even if no other CLI will return for minutes.
            if not can_decide(st) or cmd.get("gate") != st["gate"]["id"]:
                raise ValueError("待确认事项已变化，请检查最新消息")
            if status == "waiting" and self.active():
                await asyncio.shield(self.task)
            if not self.active():
                await self.selected(st["project"]["path"], True)
            gate = st["gate"]
            ctx = gate["context"]
            if action == "compare":
                if len(gate["options"]) < 2:
                    raise ValueError("待确认事项已变化，请检查最新方案")
                st["queue"].insert(0, job("compare", st["lead"], "对比各方案的影响、代价与依据，保留用户选择权。", "you",
                                          threadId=ctx.get("threadId"), thread=ctx.get("thread", []),
                                          gateId=gate["id"]))
                say(st, "you", st["lead"], "对比各方案的影响和代价。", "compare", threadId=ctx.get("threadId"))
            else:
                reply = text(cmd.get("message"), "答复", 1800)
                batch = materials.collect(self.root, st, cmd, self.engines)
                on_decision(st, cmd.get("gate"), reply)
                materials.record(st, batch, job)
            if self.active():
                self.persist()
                self.wake.set()
            else:
                if len(st["turns"]) >= st["allowance"]:
                    st["allowance"] += st["team"]["budget"]
                self.run()
            return {}
        if action == "supplement":
            if not can_decide(st) or cmd.get("gate") != st["gate"]["id"]:
                raise ValueError("待确认事项已变化，请检查最新消息")
            content = text(cmd.get("message"), "补充说明", 3000)
            batch = materials.collect(self.root, st, cmd, self.engines)
            say(st, "you", st["lead"], content, "note", pending=st["gate"]["id"])
            materials.record(st, batch, job, defer=True)
            st["notes"].append(content)
            self.persist()
            return {}
        if action == "send" and st.get("queue") and st["queue"][0]["kind"] == "inquiry":
            raise ValueError("追问结束后可以继续补充要求")
        if action == "send" and self.active() and status == "running":
            content = text(cmd.get("message"), "补充要求", 2000)
            batch = materials.collect(self.root, st, cmd, self.engines)
            say(st, "you", st["lead"], content, "note")
            materials.record(st, batch, job, defer=True)
            st["notes"].append(content)
            st["redirect"] = True
            self.persist()
            self.wake.set()
            return {}
        if self.active():
            raise ValueError("请先暂停正在执行的任务")
        if action in ("probe", "engineTrust", "enginePreview", "engineForget"):
            return await self.manage(action, cmd)
        if action == "open":
            identifier = cmd.get("run")
            if not any(r["id"] == identifier for r in conf["history"]):
                raise ValueError("找不到开发会话")
            if identifier != st.get("id"):
                self.st = self.load(identifier)
                self.project = self.preview = None
                conf["project"] = self.st["project"]
                self.publish_library()
            return {}
        if action == "new":
            if st:
                conf["project"] = st["project"]
            self.st = {}
            self.project = None
            self.persist()
            return {}
        if action == "select":
            project = await self.selected(cmd.get("path"), True)
            self.st = {}
            self.remember(project)
            self.persist()
            return {"project": project.meta()}
        if action == "createPlayground":
            folder = await asyncio.to_thread(create_playground, self.root)
            project = await self.selected(str(folder), True)
            self.st = {}
            self.remember(project)
            self.persist()
            return {"project": project.meta()}

        if action == "start" and (status == "idle" or (status == "done" and cmd.get("fresh") is True)):
            meta = st.get("project") or conf.get("project")
            if not meta or cmd.get("path") != meta["path"]:
                raise ValueError("请先确认本地项目")
            req = text(cmd.get("message"), "需求", 6000)
            project = await self.selected(meta["path"], True)
            team = validate_team(self.profile(meta["path"]), self.engines)
            await asyncio.to_thread(resources.check, team)
            started = initial(project, team, req)
            batch = materials.collect(self.root, started, cmd, self.engines)
            materials.record(started, batch, job)
            self.remember(project)
            self.st = started
            self.run()
            return {}
        if not st:
            raise ValueError("请先创建开发需求")
        if action in ("prepareTests","runTests","rework") and status=="review":
            return await self.review_command(cmd)
        if action == "archive" and status in ("paused", "error", "waiting", "review"):
            st.update(status="archived", error="")
            self.persist()
            return {}
        if action == "accept" and status == "review":
            if not st.get("reviewKey") or cmd.get("key") != st["reviewKey"] or cmd.get("path") != st["project"]["path"]:
                raise ValueError("验收版本不匹配，查看最新差异后再提交")
            proof = await self.sync_validation(True)
            if proof and cmd.get("evidence") != proof["id"]+"-"+proof["status"]:
                raise ValueError("验证结果已更新，请重新核对后验收")
            if not proof and cmd.get("evidence"):
                raise ValueError("验证记录已变化，请重新核对")
            if any(not c["ok"] for c in st["checks"]):
                raise ValueError("存在未通过的检查，请先退回修改")
            if st["drafts"]:
                project = await self.selected(st["project"]["path"], True)
                self.validate_local(project)
                backup = self.backups/(st["id"]+"-"+uid()[:8])
                st.update(status="applying", backup=str(backup))
                self.persist()
                try:
                    st["backup"] = await asyncio.to_thread(project.apply, st["drafts"], backup)
                except Exception as exc:
                    st.update(status="review", error=error(exc))
                    self.persist()
                    raise
            st.update(status="done", finished=now(), error="")
            say(st, "you", st["lead"], "验收通过" + (f"，已写入 {len(st['drafts'])} 个文件。" if st["drafts"] else "。"), "accepted")
            self.persist()
            return {}
        if status in ("archived", "interrupted"):
            raise ValueError("会话只读。可以新建需求。")
        await self.selected(st["project"]["path"], True)
        if action == "cancelCompare" and status in ("paused", "error") and st.get("gate"):
            # Keep any image analysis preceding the comparison for the next turn.
            index = next((i for i, j in enumerate(st["queue"]) if j["kind"] == "compare"), None)
            if cmd.get("gate") != st["gate"]["id"] or index is None or any(j["kind"] != "visual" for j in st["queue"][:index]):
                raise ValueError("此处没有暂停的方案对比")
            st["pendingImages"] = st["queue"][:index] + st.get("pendingImages", [])
            st.update(status="waiting", queue=st["queue"][index+1:], error="", pauseRequested=False)
            self.persist()
            return {}
        elif action == "revise" and status == "review":
            if not st.get("reviewKey") or cmd.get("key") != st["reviewKey"]:
                raise ValueError("交付版本已变化，请重新查看差异")
            path = cmd.get("path")
            entry = st["drafts"].get(path)
            if not entry:
                raise ValueError("文件已变化，请重新查看差异")
            note = text(cmd.get("message"), "修改意见", 1200)
            lines = entry["after"].splitlines() if cmd.get("whole") else diff(path, entry)
            a, b = cmd.get("start"), cmd.get("end")
            if type(a) is not int or type(b) is not int or not 0 <= a <= b < len(lines):
                raise ValueError("请选择要修改的行")
            area = ("文件" if cmd.get("whole") else "差异视图") + f"第 {a+1}" + (f"–{b+1}" if a != b else "") + " 行"
            actor = entry["actor"]
            content = f"{path} · {area}\n{note}"
            say(st, "you", actor, content, "revise", cc=st["lead"], paths=[path])
            st["notes"].append(content)
            snippet = "\n".join(lines[a:b+1])[:1200]
            st.update(queue=[job("work", actor, "用户要求修改此前交付，其他草稿保留。\n"+content+
                                 "\n所选片段作为定位参考\n"+snippet, "you", [path]),
                             job("summary", st["lead"], "核对用户意见、修订结果和其他草稿后提交验收。", "team")],
                      gate=None, report="", reviewKey=None)
        elif action == "send" and status in ("review", "done", "error", "paused"):
            if status == "review" and "key" in cmd and cmd["key"] != st.get("reviewKey"):
                raise ValueError("交付版本已变化，请重新查看差异")
            content = text(cmd.get("message"), "补充要求", 3000)
            batch = materials.collect(self.root, st, cmd, self.engines, fresh=status == "done")
            if status == "done":
                save(self.root/"accepted"/(st["id"]+"-"+str(st["generation"])+".json"), st)
                st.pop("unavailableEngine", None)
                st.update(drafts={}, checks=[], seen={}, generation=st["generation"]+1, backup="",
                          requirement=content, notes=[], verdicts=[], project=self.project.meta())
            say(st, "you", st["lead"], content, "note")
            st["notes"].append(content)
            if status in ("paused", "error") and st["queue"]:
                # Continue the same work, including any outstanding consultation.
                st["queue"][0].pop("attempt", None)
                if any(not t.get("end") for t in st["turns"]):
                    st["redirect"] = True
            else:
                st.pop("redirect", None)
                st.update(queue=[job("amend", st["lead"], "请依据用户最新反馈检查现有成果，再次分派或答复。", "you")],
                          gate=None, report="", reviewKey=None)
            materials.record(st, batch, job, defer=True)
        elif action == "retry" and status in ("error", "paused"):
            if not st["queue"]:
                raise ValueError("没有待继续的任务，请补充需求")
            if "failed" in cmd or "takeover" in cmd:
                info = availability.issue(st)
                if (not info or cmd.get("failed") != info["failed"] or cmd.get("job") != info["job"]
                        or "reader" in cmd):
                    raise ValueError("待处理任务或负责人已变化，请重新查看")
            if "takeover" in cmd:
                target = availability.handoff(st, cmd)
                say(st, "you", target, "接替本轮负责人，继续处理当前需求。", "note")
            current = st["queue"][0]
            if "reader" in cmd:
                if current["kind"] != "visual" or current["id"] != cmd.get("job"):
                    raise ValueError("识图任务已变化")
                materials.check_reader(st, self.engines, cmd["reader"])
                current["role"] = cmd["reader"]
                current.pop("correction", None)
            st["queue"][0].pop("attempt", None)
        else:
            raise ValueError("状态已变化，此操作不再适用")
        if len(st["turns"]) >= st["allowance"] or status == "done":
            st["allowance"] = len(st["turns"]) + st["team"]["budget"]
        self.run()
        return {}

    def validate_local(self, project):
        st = self.st
        changed = []
        for name, record in st["drafts"].items():
            try:
                project.preflight({name: record})
            except (OSError, ValueError):
                changed.append(name)
        st["conflicts"] = changed
        if changed:
            st["error"] = f"有 {len(changed)} 个文件发生外部更改或不可访问，已阻止写回。"
            self.persist()
            raise ValueError(st["error"])

    async def review_command(self, cmd):
        st = self.st
        if not st.get("reviewKey") or cmd.get("key") != st["reviewKey"]:
            raise ValueError("验收版本过期，打开最新变更后重试")
        project = await self.selected(st["project"]["path"], True)
        if cmd["action"] == "rework":
            changed = st.get("conflicts", [])
            if not changed or cmd.get("paths") != changed:
                raise ValueError("请先核对冲突文件")
            record = self.root/"revisions"/(st["id"]+"-"+uid()[:8]+".json")
            save(record, st)
            for path in changed:
                st["drafts"].pop(path, None)
            st.update(seen={}, revision=str(record), checks=[x for x in st["checks"] if x["path"] not in changed],
                      reviewKey=None, report="")
            note = "以下路径已在本机变化。原草稿已另存，请重新读本机当前版本，保留已有修改，再按之前需求重新分派。"
            note += "、".join(changed)[:1300]
            st["notes"].append(note)
            say(st,"you",st["lead"],note,"note")
            st["queue"]=[job("amend",st["lead"],note,"you",changed[:8])]
            if len(st["turns"])>=st["allowance"]:
                st["allowance"] += st["team"]["budget"]
            self.run()
            return {}
        self.validate_local(project)
        if cmd["action"] == "prepareTests":
            self.preview = await asyncio.to_thread(verify.stage,self.root,project,st)
            return {k:v for k,v in self.preview.items() if k!="hashes"}
        plan = self.preview
        self.preview = None
        if (not plan or cmd.get("confirm")!=plan["nonce"] or cmd.get("trusted") is not True or
                st["id"]!=plan["id"] or st["reviewKey"]!=plan["key"] or now()-plan["created"]>900000):
            raise ValueError("请重新生成测试副本，并确认信任本轮代码")
        result = await asyncio.to_thread(verify.run,plan,cmd.get("runner"))
        st["verification"] = result
        summary = verify.RUNNERS[result["kind"]] + " · " + result["summary"]
        if result["count"] is not None:
            summary += f" · {result['count']} 项"
        say(st,"project","you",summary,"tested")
        self.persist()
        return result


# One desktop process owns the store. Messages only travel over its private
# stdin/stdout pipe. No HTTP listener, authorization token, or board mirror.
def validate_request(cmd, size):
    if not isinstance(cmd, dict) or type(cmd.get("seq")) is not int or cmd["seq"] < 1:
        raise ValueError("请求格式不正确")
    if size > 160_000:
        if (cmd.get("action") not in ("start", "send", "supplement", "decide") or
                not isinstance(cmd.get("attachments"), list) or
                len(json.dumps({**cmd, "attachments":[]}, ensure_ascii=False)) > 52_000):
            raise ValueError("输入太长")


async def main(root=LIVE):
    root.mkdir(exist_ok=True, parents=True)
    app = App(root, None)
    watcher = asyncio.create_task(app.watch_validation())
    try:
        app._emit_state()
        while line := await asyncio.to_thread(sys.stdin.buffer.readline):
            msg = {}
            try:
                if len(line) > 4_000_000:
                    raise ValueError("附件过大，请压缩后重试")
                msg = json.loads(line)
                validate_request(msg, len(line))
                if msg.get("action") == "snapshot":
                    app._emit_state()
                    value = {}
                else:
                    value = await app.command(msg)
                emit({"ack": msg["seq"], "ok": True, "value": value})
            except Exception as exc:
                emit({"ack": msg.get("seq") if isinstance(msg,dict) else None, "ok": False, "error": error(exc)})
    finally:
        watcher.cancel()
        with suppress(asyncio.CancelledError):
            await watcher
        try:
            await app.pause()
        finally:
            if getattr(app, "_flush_dirty", False):
                app.persist()
            if app.reg is not None:
                await app.reg.stop()
