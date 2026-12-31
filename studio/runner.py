"""Concurrent tool calls. Queue transitions and project edits commit on one event loop."""
import asyncio
from contextlib import suppress
import time
from pathlib import Path
import uuid

from .common import error, now, uid, SECRET, linked
from . import availability, diagnostics
from .receipts import read_result, recover_work
from . import efficiency, resources
from .scheduling import can_decide, select_jobs, ready_batch, BRANCH_CALLS
from .materials import picture
from .engines import codex_receipt, BUILTIN
from . import api_providers
from .protocol import LEAD, TITLES, people, prepare, agent_action, apply_action, job, say


def session_for(st, actor):
    return next((t for t in st["turns"] if t["role"] == actor and t.get("native")), None)


async def turn_resource(st, current, member, prior):
    """A correction resumes the same native conversation without repeating a read."""
    ref = current.get("resourceRequest")
    if not ref:
        return None, None
    assigned = member.get("resources", [])
    if prior and current.get("correction") and ref in resources.validate(assigned):
        for old in reversed(st["turns"]):
            receipt = old.get("resource")
            if (receipt and receipt.get("ref") == ref and old.get("status") == "failed"
                    and old.get("job") == current["id"] and old.get("role") == current["role"]
                    and old.get("generation", 1) == st.get("generation", 1)
                    and old.get("session") == prior["session"] and old.get("native") == prior["native"]):
                # Keep only the earlier receipt. Never cache a Skill body or
                # mark another call in history just to retry the output format.
                data = {k:receipt[k] for k in ("ref","ok","op","http","count","characters","truncated")
                        if k in receipt}
                data["notice"] = "上次已提供此结果，本次仅纠正输出格式。沿用同一会话的记录，不重复调用。"
                return data, None
    return await asyncio.to_thread(resources.fetch, ref, assigned)


def route_inquiry(st):
    """Switch at a completed turn boundary. The held gate or review is immutable."""
    question = st.pop("pendingQuestion", None)
    if question:
        question["restore"] = {k: st.get(k) for k in ("status", "error", "verification", "conflicts")}
        st["queue"].insert(0, question)
        st["status"] = "running"


def on_decision(st, gate_id, reply):
    gate = st.get("gate")
    if not can_decide(st) or gate["id"] != gate_id:
        raise ValueError("该问题已处理或页面已过期")
    current, lead = gate["context"], st["lead"]
    question = " ".join(dict.fromkeys(v for v in (gate.get("subject"), gate["message"]) if v))
    st["verdicts"].append({"at": now(), "choice": reply, "question": question, "gate": gate_id})
    say(st, "you", lead, reply, "decision", threadId=current.get("threadId"))
    if gate["kind"] == "research":
        nxt = efficiency.resume(current, reply)
    elif gate["kind"] == "ask":
        nxt = job("route", lead, current["task"], "you", thread=current["thread"],
                  choice=reply, threadId=current.get("threadId"), requester=current["requester"], peer=current["peer"])
    else:
        nxt = job("answer", lead, "用户已补充信息，请按答复继续安排。", "you", choice=reply)
    if current.get("schedule"):
        nxt["schedule"] = current["schedule"]
    for key in ("handoffs", "peerRounds"):
        if key in current:
            nxt[key] = current[key]
    st["queue"].insert(0, nxt)
    st["gate"] = st["gateBacklog"].pop(0) if st.get("gateBacklog") else None


class Runner:
    def __init__(self, reg, root, st, project, persist, extensions, wake=None):
        self.reg, self.root, self.st = reg, root, st
        self.project, self.persist, self.extensions = project, persist, extensions
        self.wake = wake or asyncio.Event()

    async def drain(self):
        """Dispatch ready work. A failure stops new calls but lets other replies settle."""
        st = self.st
        active, failures = {}, []
        signal = None
        try:
            while active or st["status"] == "running":
                if not active and failures:
                    raise RuntimeError(" · ".join(failures))
                if not active and st.pop("pauseRequested", False):
                    st.update(status="paused", error="当前调用已结束，剩余任务已暂停。")
                    self.persist()
                    return
                # A policy change, question or decision can arrive while a slow sibling
                # is executing. Never dispatch a second runner to process that message.
                unrecovered = any(not t.get("end") and t["job"] not in active for t in st["turns"])
                scoped = any(j["kind"] in BRANCH_CALLS and j.get("schedule") for j in st["queue"])
                if not unrecovered and (not active or scoped) and not failures:
                    if st.get("pendingQuestion"):
                        route_inquiry(st)
                    head = st["queue"][0]["kind"] if st["queue"] else ""
                    if (st.get("pendingImages") and head != "inquiry" and
                            (not st.get("gate") or head in ("compare", "route"))):
                        st["queue"][:0] = st.pop("pendingImages")
                if not failures and st["status"] == "running" and not st.get("pauseRequested"):
                    for current, row in select_jobs(st, active):
                        active[current["id"]] = asyncio.create_task(self.tracked_turn(current, row))
                if not active:
                    if st.get("gate") and (not st["queue"] or not ready_batch(st, {}, 1)):
                        st.update(status="waiting", error="")
                        self.persist()
                        return
                    if not st["queue"]:
                        raise RuntimeError("待办队列为空，未收到正式交付")
                    if len(st["turns"]) >= st["allowance"]:
                        st.update(status="paused", error="本次调用已达到上限。继续会增加一组调用额度。")
                        self.persist()
                        return
                    raise RuntimeError("没有可执行的任务，请检查当前分工与依赖")
                if signal is None:
                    signal = asyncio.create_task(self.wake.wait())
                await asyncio.wait([*active.values(), signal], return_when=asyncio.FIRST_COMPLETED)
                if signal.done():
                    signal.result()
                    self.wake.clear()
                    signal = None
                for key, task in list(active.items()):
                    if not task.done():
                        continue
                    del active[key]
                    try:
                        task.result()
                    except Exception as exc:
                        failures.append(diagnostics.clean(error(exc)))
                if not active and st["status"] != "running" and st.get("pendingQuestion") and not failures:
                    route_inquiry(st)
                if not active and failures:
                    raise RuntimeError(" · ".join(failures))
        finally:
            children = [*active.values()]
            if signal is not None:
                children.append(signal)
            for task in children:
                task.cancel()
            if children:
                await asyncio.gather(*children, return_exceptions=True)

    async def run(self):
        st = self.st
        try:
            if await recover_work(self.reg, st, self.project):
                self.persist()
            await self.drain()
        except asyncio.CancelledError:
            st.update(status="paused", pauseRequested=False, error="已暂停，已完成的会话和草稿已保留。")
            self.persist()
            raise
        except Exception as exc:
            st.update(status="error", pauseRequested=False, error=error(exc))
            self.persist()

    def directory(self, role, prior, row):
        # New agents use separate tool working directories. Preserve the exact
        # original directory for sessions created by an earlier build.
        st = self.st
        parent = self.root / "sessions"
        folders = st.setdefault("workdirs", {})
        if role not in folders:
            folders[role] = st["id"] if prior or row else uid()
        folder = parent / folders[role]
        if (folder.parent != parent or folder.resolve()!=folder or linked(parent) or
                len(folder.name)!=32 or any(c not in "0123456789abcdef" for c in folder.name)):
            raise ValueError("成员工作目录无效")
        if prior and Path(self.reg.sessions[prior].cwd).resolve()!=folder:
            raise ValueError("原生会话绑定的工作目录发生变化，已停止调用")
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    async def tracked_turn(self, current, row):
        # Workdir, extension and session checks can fail before dispatch_task.
        first = len(self.st["turns"])
        try:
            await self.turn(current, row)
        except Exception as exc:
            if not row and not any(t["job"] == current["id"] for t in self.st["turns"][first:]):
                diagnostics.before_dispatch(self.st, exc, current)
            raise

    async def turn(self, current, row=None):
        st, role = self.st, current["role"]
        spec = people(st)[role]
        agent = spec["engine"]
        if agent == st.get("unavailableEngine"):
            raise RuntimeError("该引擎本轮已停用，请选择其他成员")
        if agent not in BUILTIN:
            from .bridge import api_config, custom_config
            if api_providers.is_api_engine(agent):
                spec_api = api_providers.load_providers(self.root).get(agent)
                if not spec_api:
                    raise RuntimeError("未找到对应的 API 服务商配置，请在设置中重新保存")
                self.reg.config.agents[agent] = await asyncio.to_thread(api_config, agent, spec_api, self.root)
            else:
                self.reg.config.agents[agent] = await asyncio.to_thread(custom_config, agent, self.extensions[agent])
        old = session_for(st, role)
        prior = old["session"] if old else None
        if prior:
            stored = self.reg.sessions.get(prior)
            if stored is None or stored.native_session_id != old["native"] or stored.agent != agent:
                raise RuntimeError(f"{spec['name']} 的原会话不可用。未创建替代会话，请检查工具登录或重开需求")
        folder = self.directory(role, prior, row)
        if row is None:
            title = TITLES[current["kind"]]
            if current.get("correction"):
                title = "修正回复"
            resource, receipt = await turn_resource(st, current, spec, old)
            prompt = prepare(st, self.project, current, resource)
            if current["kind"] in LEAD:
                st.pop("redirect", None)
            row = {"job": current["id"], "generation": st.get("generation", 1), "request": str(uuid.uuid4()), "role": role, "title": title,
                   "source": current["source"], "kind": current["kind"], "model": spec["model"], "engine": agent,
                   "incoming": current["task"], "status": "dispatching", "start": now(), "prompt": prompt,
                   "resume": bool(prior), "schedule": current.get("schedule")}
            if receipt:
                row["resource"] = receipt
                say(st, role, "project", receipt["ref"].split(":")[-1], "resourceReceipt",
                    turn=row["request"], receipt=receipt)
            st["turns"].append(row)
            self.persist()
        done = False
        batch = None
        prompt = row["prompt"]

        def check_service(content):
            if availability.blocked(agent, content):
                availability.record_failure(current, row)
                raise RuntimeError(availability.LOCATION)
            report = diagnostics.service(content)
            if report:
                current.pop("attempt", None)
                current.pop("correction", None)
                row["diagnostic"] = report
                raise RuntimeError(f"{spec['name']} · {report['code']} · {report['reason']}")

        try:
            if current["kind"] == "visual":
                # Bind to the exact prompt generated here, including a unique job ID.
                # Untrusted text and filenames have no access to the OS path resolver.
                batch = {"pictures": [picture(self.root, st, key) for key in current["images"]],
                         "sent": False, "agent": agent, "cwd": str(folder)}
                self.reg.image_batches[prompt] = batch
            if not row.get("task"):
                ticket = await self.reg.dispatch_task(agent=agent, message=row["prompt"],
                    cwd=str(folder), session_id=prior, model=spec["model"] or None, effort=spec["effort"] or None,
                    title="Studio " + st["id"][:6] + " " + role, user_requested=True, request_id=row["request"])
                row.update(task=ticket["task_id"], session=ticket["session_id"], status="queued")
                self.persist()
            if prior and row["session"] != prior:
                raise RuntimeError("Bridge 会话变化，已停止")
            until = time.monotonic() + 600
            snap = await self.reg.check_task(row["task"])
            while snap["status"] in ("queued", "running"):
                status = snap["status"]
                if status == "running" and "command_started" in snap and not snap["command_started"]:
                    status = "starting"
                if row["status"] != status:
                    row["status"] = status
                    if snap.get("command_started"):
                        row["commandStarted"] = snap["command_started"]
                    row["bridgeStarted"] = snap.get("started_at")
                    try:
                        self.persist(defer=True)
                    except TypeError:
                        self.persist()
                left = until - time.monotonic()
                if left <= 0:
                    raise TimeoutError("此轮已超过 10 分钟，请检查模型连接")
                # Poll only until the command has actually started. Once running,
                # use the completion signal rather than polling every member.
                interval = 15.0 if status == "running" else .25
                snap = await self.reg.wait_task(row["task"], timeout_sec=min(left, interval))
            status = snap["status"]
            row.update(bridgeStarted=snap.get("started_at"), bridgeFinished=snap.get("finished_at"))
            if snap.get("command_started"):
                row["commandStarted"] = snap["command_started"]
            done = True
            if status != "completed":
                message = str(snap.get("error") or status)
                check_service(message)
                row["diagnostic"] = diagnostics.exception(message)
                raise RuntimeError(f"{spec['name']} · " + diagnostics.clean(message))
            if batch and not batch["sent"]:
                raise RuntimeError("未确认图片发送，请检查所选引擎后重试")
            result = await read_result(self.reg, row["task"])
            if result.get("pages"):
                row["receiptPages"] = result["pages"]
            raw = (result.get("result_text") or "").strip()
            truncated = result.get("has_more") or result.get("result_truncated")
            # An ACP server can report success even for a rejected request.
            # Inspect the whole envelope before requiring a model/session receipt.
            if not truncated:
                check_service(raw)
            native = self.reg.sessions[row["session"]].native_session_id
            if not native or (old and old["native"] != native):
                raise RuntimeError(f"{spec['name']} 没有返回一致的原生会话 ID，已阻止后续派发")
            if any(t.get("native") == native and t["role"] != role and
                   people(st)[t["role"]]["engine"] == agent for t in st["turns"]):
                raise RuntimeError("同一工具为不同成员返回了相同会话，已暂停")
            observed = result.get("observed_model")
            level = result.get("observed_effort")
            if agent == "codex":
                observed = codex_receipt(native, (old or row)["start"])
            if agent not in BUILTIN and not api_providers.is_api_engine(agent) and self.extensions[agent]["kind"] == "cli":
                # Upstream's CLI parser may substitute the requested ID when the program did not report it.
                if observed and spec["model"] and observed != spec["model"]:
                    raise RuntimeError("CLI 回报的模型与所选 ID 不符")
                observed = None
            if spec["model"] and (observed or agent in BUILTIN or api_providers.is_api_engine(agent)) and observed != spec["model"]:
                raise RuntimeError(f"未确认所选模型 {spec['model']}，实际回执 {observed or '空'}，已暂停")
            if batch:
                row["imagesSent"] = len(batch["pictures"])
            usage_raw = result.get("usage")
            if not usage_raw and hasattr(self.reg, "tasks"):
                task_obj = self.reg.tasks.get(row["task"])
                usage_raw = getattr(task_obj, "usage", None) if task_obj is not None else None
            if isinstance(usage_raw, dict) and (usage_raw.get("input_tokens") or usage_raw.get("output_tokens")):
                inp = int(usage_raw.get("input_tokens") or 0)
                out = int(usage_raw.get("output_tokens") or 0)
                row["usage"] = {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out}
            row.update(native=native, observed=observed, effort=level, verified=bool(old),
                       duration=now()-row["start"])
            try:
                if not raw or truncated:
                    raise ValueError("回复为空或超过长度限制，请分批提交")
                if SECRET.search(raw):
                    raise ValueError("回复含疑似凭据，请省略这些值")
                payload, ignored_echo = agent_action(raw, agent, current)
                if ignored_echo:
                    row["ignoredProgressEcho"] = True
                apply_action(st, self.project, current, payload, row)
                # A scoped question suspends its assignment. Only drain() can tell
                # when all other branches have actually exhausted their work.
                if st["status"] == "waiting" and (st.get("gate") or {}).get("context", {}).get("schedule"):
                    st["status"] = "running"
            except (ValueError, KeyError, TypeError) as exc:
                note = diagnostics.clean(error(exc))
                row["diagnostic"] = diagnostics.response(exc, raw, truncated)
                current.update(correction=note, attempt=current.get("attempt", 0)+1)
                row.update(status="failed", error=note, end=now())
                row.pop("prompt", None)
                if current["attempt"] <= 2:
                    row.update(correcting=True)
                    self.persist()
                    return
                raise RuntimeError(f"{spec['name']} 连续回复无法使用 · {note}") from None
            row.update(status="completed", end=now())
            row.pop("prompt", None)
            self.persist()
        except (Exception, asyncio.CancelledError) as exc:
            if row.get("task") and not done:
                with suppress(Exception):
                    await asyncio.wait_for(self.reg.cancel_task(row["task"]), timeout=12)
            cancelled = isinstance(exc, asyncio.CancelledError)
            if not cancelled and not row.get("diagnostic"):
                row["diagnostic"] = diagnostics.exception(exc)
            row.update(status="cancelled" if cancelled else "failed",
                       error="已暂停" if cancelled else diagnostics.clean(error(exc)), end=now())
            row.pop("prompt", None)
            self.persist()
            raise
        finally:
            if batch:
                self.reg.image_batches.pop(prompt, None)
