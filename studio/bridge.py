"""Runtime adapters. Imported only on first dispatch, probe or custom engine validation."""
import asyncio
import base64
from concurrent.futures import Future
from contextlib import suppress
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil

from acp.schema import ImageContentBlock
from agent_bridge.acp_config import config_option_values
from agent_bridge.adapters.acp import AcpAdapter
from agent_bridge.adapters.cli import CliAdapter
from agent_bridge.adapters.codex import CodexAdapter
from agent_bridge.config import AgentConfig, CliConfig, EnvConfig, load_config
from agent_bridge.models import Session
from agent_bridge.paths import ensure_home
from agent_bridge.registry import Registry
from .common import HERE, HERMES, PYTHON, uid
from .engines import BUILTIN, discover_builtin_path, extension
from .idle import AdaptiveIdle
from . import agy_proxy, api_providers, google_region
from .api_adapter import ApiAdapter
from .model_catalog import valid_id, valid_effort

PROXY = ["HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY"]


def custom_config(key, info):
    path = Path(info["path"])
    if extension(info) != info:
        raise ValueError(f"{info['label']} 文件或配置变了，请在引擎管理中重新核对")
    if path.suffix.lower() == ".py":
        cmd = [str(PYTHON), "-I", str(path)]
    elif path.suffix.lower() in (".js", ".mjs", ".cjs"):
        node = shutil.which("node")
        if not node:
            raise ValueError("缺少 Node.js")
        cmd = [node, str(path)]
    else:
        cmd = [str(path)]
    cli = CliConfig()
    if info["kind"] == "cli":
        cli = CliConfig(prompt_stdin=True, prompt_args=[], parser=info["parser"],
                        resume_args=[info["resumeFlag"], "{session}"],
                        model_args=[info["modelFlag"], "{model}"] if info["modelFlag"] else [])
    config = AgentConfig(name=key, protocol=info["kind"], revivable=True,
                         command=cmd + info["args"], cli=cli, permission_policy="deny", idle_unload_sec=300)
    if config.unsafe_remote_permissions():
        raise ValueError("禁止绕过工具审批的启动项")
    return config


def api_config(key, spec, root):
    if not api_providers.is_api_engine(key):
        raise ValueError("无效的 API 引擎标识")
    cmd = [str(PYTHON), "-I", "-B", str(HERE / "studio/api_cli.py"), "--provider", key]
    env = {
        "ENSEMBLE_DATA_DIR": str(root),
        "STUDIO_WORK": str(root / "sessions"),
        "PYTHONUTF8": "1",
    }
    cli = CliConfig(
        prompt_stdin=True, prompt_args=[], parser="jsonl",
        resume_args=["--resume", "{session}"],
        model_args=["--model", "{model}"],
    )
    return AgentConfig(name=key, protocol="cli", revivable=True, command=cmd, cli=cli,
                       env=env, permission_policy="deny", idle_unload_sec=300)


def builtin_config(key, root):
    _, kind = BUILTIN[key]
    found = discover_builtin_path(key)
    cmd, env, cli = [str(found) if found else key], {}, CliConfig()
    if key == "hermes":
        cmd = [str(PYTHON), "-I", "-B", str(HERE / "studio/hermes_cli.py")]
        env = {"HERMES_HOME": str(HERMES) if HERMES else "", "STUDIO_WORK": str(root / "sessions"), "PYTHONUTF8": "1"}
        cli = CliConfig(parser="jsonl", prompt_stdin=True, prompt_args=[],
                        model_args=["--model", "{model}"], resume_args=["--resume", "{session}"])
    if key == "opencode":
        cmd.append("acp")
        env = {"OPENCODE_CONFIG_CONTENT": '{"permission":{"*":"deny"}}'}
    if key == "antigravity":
        cmd.extend(["acp", "--sandbox"])
        env = agy_proxy.environment(root)
    return AgentConfig(name=key, command=cmd, protocol=kind, permission_policy="deny", revivable=True,
                       cli=cli, env=env, idle_unload_sec=600)


def visual_input(adapter, session, task):
    batch = getattr(adapter, "image_batches", {}).get(task.message)
    if batch and (session.agent != batch["agent"] or task.cwd != batch["cwd"]):
        raise ValueError("图片接收方与当前任务不匹配")
    return batch


class OneShotCommand:
    """Keep Windows process creation off the scheduler's event loop.

    A one-shot adapter owns no persistent connections. Run its subprocess,
    pipes and cancellation on one worker loop, preserving the Bridge context.
    ACP connections stay on their original loop across turns.
    """
    _worker = None
    launch = (None, None)

    async def _write_prompt(self, proc, message):
        # The Bridge accepts a task before Windows has even created a process.
        # The prompt writer runs only after its pipes and PID are available.
        self.launch = (self.launch[0], datetime.now(timezone.utc).isoformat())
        await super()._write_prompt(proc, message)

    async def run_turn(self, session, task):
        if self._worker is not None:
            raise RuntimeError("同一会话已有调用在执行")
        self.launch = (task.task_id, None)
        stop = Future()
        invoke = super().run_turn

        async def execute():
            loop, current = asyncio.get_running_loop(), asyncio.current_task()

            def interrupt(_):
                with suppress(RuntimeError):  # the command may already have exited
                    loop.call_soon_threadsafe(current.cancel)

            stop.add_done_callback(interrupt)
            if stop.cancelled():
                raise asyncio.CancelledError
            return await invoke(session, task)

        work = asyncio.create_task(asyncio.to_thread(lambda: asyncio.run(execute())))
        self._worker = stop, work
        try:
            return await asyncio.shield(work)
        except asyncio.CancelledError:
            await self.cancel(session)
            raise
        finally:
            self._worker = None

    async def cancel(self, session):
        active = self._worker
        if active is None:
            return
        stop, work = active
        if asyncio.get_running_loop() is not work.get_loop():
            # The CLI adapter invokes its own process cleanup on cancellation.
            return await super().cancel(session)
        if not work.done():
            stop.cancel()
            await asyncio.wait({work})


class LocalCLI(OneShotCommand, CliAdapter):
    pass


class ReadOnlyCodex(OneShotCommand, CodexAdapter):
    def _build_cmd(self, session, task, env=None):
        argv = super()._build_cmd(session, task, env)
        pos = argv.index("--approve-for-me")
        argv[pos:pos+1] = ["--sandbox", "read-only"]
        # Bridge 0.1 drops xhigh and newer model-specific keys. Pass the
        # validated raw value through the same CLI option exactly once.
        level = task.effort or session.effort
        if level and level not in ("off", "low", "medium", "high", "max"):
            if not valid_effort(level) or argv[-1] != "-":
                raise ValueError("推理强度或 Codex 参数无效")
            pos = argv.index("resume") if "resume" in argv else len(argv)-1
            argv[pos:pos] = ["-c", f'model_reasoning_effort="{level}"']
        batch = visual_input(self, session, task)
        if batch:
            if argv[-1] != "-":
                raise ValueError("Codex 输入参数与已验证版本不符")
            args = [arg for path, _ in batch["pictures"] for arg in ("--image", str(path))]
            argv[-1:-1] = args
            batch["sent"] = True
        return argv


class ImagePrompt:
    """One turn only. Forward the connection unchanged except for the negotiated image blocks."""
    def __init__(self, conn, batch):
        self.conn, self.batch = conn, batch

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def prompt(self, *, session_id, prompt, **kw):
        content = [ImageContentBlock(type="image", mimeType="image/png", data=base64.b64encode(raw).decode("ascii"))
                   for _, raw in self.batch["pictures"]]
        self.batch["sent"] = True
        return self.conn.prompt(session_id=session_id, prompt=[*prompt, *content], **kw)


class ProjectACP(AcpAdapter):
    """Only select announced config options. Never switch permission modes or prompt a fallback session."""
    active_batch = None
    image_supported = False

    async def _rpc(self, coro, what, session, timeout=60.0):
        response = await super()._rpc(coro, what, session, timeout)
        if what == "initialize":
            capabilities = getattr(response, "agent_capabilities", None)
            prompts = getattr(capabilities, "prompt_capabilities", None)
            self.image_supported = getattr(prompts, "image", False) is True
        return response

    def _remember_config_options(self, live, response):
        options = getattr(response, "config_options", None)
        if isinstance(options, (list, tuple)):
            live.config_options = list(options)

    async def ensure_session(self, session):
        if self.agent.name == "antigravity":
            # Also check reused ACP connections before sending a new prompt.
            data_root = self.home.parent
            await agy_proxy.require_proxy(data_root)
            await google_region.require_region(data_root)
        previous = session.native_session_id
        await super().ensure_session(session)
        if previous and previous != session.native_session_id:
            await self.shutdown(session)
            session.native_session_id = previous
            raise RuntimeError("工具没有恢复原生会话，已阻止把新任务发进空会话")

        if self.active_batch:
            if not self.image_supported:
                raise ValueError("这个 ACP 引擎未声明支持图片，请更换识图成员")
            live = self._live[session.session_id]
            if not isinstance(live.conn, ImagePrompt):
                live.conn = ImagePrompt(live.conn, self.active_batch)

    async def _sync_selection(self, live, session):
        for keys, expected, target in [(("model",), session.model, "applied_model"),
                                         (("thought_level", "effort", "reasoning_effort"), session.effort, "applied_effort")]:
            key = next((k for k in keys if config_option_values(live.config_options, k)[0] is not None), keys[0])
            current, offered = config_option_values(live.config_options, key)
            if expected and current != expected:
                if offered and expected not in offered:
                    raise ValueError(f"{key} 不可用，请从引擎返回的列表重新选择")
                await self._set_config_option(live, session, key, expected)
                current = config_option_values(live.config_options, key)[0]
                if current != expected:
                    raise RuntimeError(f"工具未确认 {key}，已暂停以免误用默认模型")
            setattr(live, target, current)

    async def run_turn(self, session, task):
        self.active_batch = visual_input(self, session, task)
        try:
            return await super().run_turn(session, task.model_copy(update={"model": None, "effort": None}))
        finally:
            live = self._live.get(session.session_id)
            if live and isinstance(live.conn, ImagePrompt):
                live.conn = live.conn.conn
            self.active_batch = None


class StudioRegistry(AdaptiveIdle, Registry):
    def _task_snapshot(self, task, include_result=False):
        snap = super()._task_snapshot(task, include_result)
        adapter = self._adapters.get(task.session_id)
        if isinstance(adapter, OneShotCommand):
            key, started = adapter.launch
            snap["command_started"] = started if key == task.task_id else None
        return snap

    def _adapter_for(self, session):
        cfg = self.config.get(session.agent)
        if api_providers.is_api_engine(session.agent):
            if session.session_id not in self._adapters:
                adapter = ApiAdapter(cfg, self.home, self.config.env)
                adapter.image_batches = self.image_batches
                self._adapters[session.session_id] = adapter
            return self._adapters[session.session_id]
        factory = {"acp": ProjectACP, "codex": ReadOnlyCodex, "cli": LocalCLI}.get(cfg.protocol)
        if factory is None:
            return super()._adapter_for(session)
        if session.session_id not in self._adapters:
            adapter = factory(cfg, self.home, self.config.env)
            if self.worker_url is not None:
                adapter.worker_tokens = self.worker_tokens
            adapter.image_batches = self.image_batches
            self._adapters[session.session_id] = adapter
        return self._adapters[session.session_id]


def registry(root, api_list=None):
    home = root / "bridge"
    os.environ["AGENT_BRIDGE_HOME"] = str(home)
    cfg = load_config(ensure_home(home))
    cfg.env = EnvConfig(inherit=PROXY, discover_proxy=False, deny=[
        "*TOKEN*", "*PASSWORD*", "*SECRET*", "*API_KEY*", "*CREDENTIAL*", "AGETOR_*",
        "GITHUB_*", "AWS_*", "SSH_*", "NODE_OPTIONS", "PYTHONPATH", "PYTHONSTARTUP",
    ])
    cfg.quota.enabled = False
    cfg.agents = {key: builtin_config(key, root) for key in BUILTIN}
    for key, spec in (api_list or api_providers.load_providers(root)).items():
        cfg.agents[key] = api_config(key, spec, root)
    reg = StudioRegistry(home, cfg)
    reg.image_batches = {}
    if not reg.dispatch_enabled:
        raise RuntimeError("当前在嵌套的 Bridge 进程中，请从桌面启动")
    return reg


async def probe(cfg, reg, root):
    if cfg.protocol != "acp":
        raise ValueError("只有 ACP 支持此处的实时选项读取")
    folder = root / "probe"
    folder.mkdir(exist_ok=True)
    session = Session(session_id="probe_"+uid(), agent=cfg.name, cwd=str(folder))
    adapter = ProjectACP(cfg, reg.home, reg.config.env)
    try:
        await asyncio.wait_for(adapter.ensure_session(session), timeout=45)
        live = adapter._live[session.session_id]
        current, choices = config_option_values(live.config_options, "model")
        efforts = []
        for key in ("thought_level", "effort", "reasoning_effort"):
            efforts.extend(config_option_values(live.config_options, key)[1])
        return {"current": current if valid_id(current) else "", "image": adapter.image_supported,
                "models": list(dict.fromkeys(m for m in choices if valid_id(m)))[:500],
                "efforts": list(dict.fromkeys(e for e in efforts if valid_id(e) and len(e) <= 32))[:50]}
    finally:
        await adapter.shutdown(session)
