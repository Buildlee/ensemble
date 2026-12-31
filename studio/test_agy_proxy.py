"""Offline tests: never launch a real engine or access a live proxy."""
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from . import agy_proxy
from .app import App
from .bridge import ProjectACP, builtin_config, PROXY
from agent_bridge.config import EnvConfig


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    def adapter(self, engine="antigravity"):
        cfg = builtin_config(engine, Path.cwd())
        return ProjectACP(cfg, Path.cwd(), EnvConfig(inherit=PROXY, discover_proxy=False))

    def test_overrides_inherited_proxy_for_antigravity_only(self):
        with patch.dict(os.environ, {key: "*" if key == "NO_PROXY" else "http://127.0.0.1:1" for key in PROXY}), \
             patch.object(agy_proxy, "resolve_proxy_url", return_value="http://127.0.0.1:7890"):
            adapter = self.adapter()
            env = adapter._env()
            self.assertEqual({k:env[k] for k in PROXY}, agy_proxy.environment())
            self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:7890")
            self.assertEqual(env["NO_PROXY"], "localhost,127.0.0.1,::1")
            self.assertEqual(adapter.agent.command[-2:], ["acp", "--sandbox"])
            self.assertEqual(self.adapter("opencode")._env()["HTTPS_PROXY"], "http://127.0.0.1:1")
            self.assertEqual(os.environ["NO_PROXY"], "*")

    async def test_no_spawn_or_reuse_without_proxy(self):
        adapter = self.adapter()
        for native in (None, "existing"):
            session = SimpleNamespace(native_session_id=native, session_id="test")
            with patch.object(agy_proxy, "resolve_proxy_url", return_value="http://127.0.0.1:7890"), \
                 patch.object(agy_proxy, "HTTPSConnection") as conn, \
                 patch("studio.bridge.AcpAdapter.ensure_session", new_callable=AsyncMock) as start:
                conn.return_value.connect.side_effect = OSError("refused")
                with self.assertRaisesRegex(agy_proxy.ProxyUnavailable, "代理"):
                    await adapter.ensure_session(session)
                start.assert_not_awaited()
                self.assertEqual(session.native_session_id, native)

    async def test_other_engine_unchanged(self):
        with patch.object(agy_proxy, "require_proxy") as check, \
             patch("studio.bridge.AcpAdapter.ensure_session", new_callable=AsyncMock) as start:
            await self.adapter("opencode").ensure_session(SimpleNamespace(native_session_id=None))
            check.assert_not_awaited()
            start.assert_awaited_once()

    async def test_tls_failure_no_direct_retry(self):
        with patch.object(agy_proxy, "resolve_proxy_url", return_value="http://127.0.0.1:7890"), \
             patch.object(agy_proxy, "HTTPSConnection") as create:
            tunnel = create.return_value
            tunnel.connect.side_effect = OSError("private")
            with self.assertRaisesRegex(agy_proxy.ProxyUnavailable, "安全连接") as caught:
                await agy_proxy.require_proxy()
            self.assertNotIn("private", str(caught.exception))
            create.assert_called_once_with("127.0.0.1", 7890, timeout=6)
            tunnel.set_tunnel.assert_called_once_with("daily-cloudcode-pa.googleapis.com", 443)
            tunnel.connect.assert_called_once_with()
            tunnel.close.assert_called_once_with()

    async def test_probe_clears_stale_models_and_reports_proxy(self):
        with patch("studio.engines.discover_builtin_path", return_value=Path("antigravity.exe")):
            app = App(Path.cwd() / "unittest-proxy-empty", None, notify=Mock())
            app.discovery["antigravity"] = {"models":["old"]}
            reg = SimpleNamespace(config=SimpleNamespace(get=lambda key: key))
            with patch.object(app, "bridge", AsyncMock(return_value=reg)), \
                 patch("studio.bridge.probe", AsyncMock(side_effect=agy_proxy.ProxyUnavailable("offline"))):
                reply = await app.command(dict(action="probe", engine="antigravity", id=""))
                self.assertEqual(reply["count"], 0)
                self.assertEqual(app.engines["antigravity"]["modelIssues"], {"proxy":"offline"})
