"""Runtime boundary tests. These must not call installed engines or open a real project."""
import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from .app import App
from .common import read, save
from .test_helpers import ensure_work_dir
from .engines import EFFORT


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="engine-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app = App(self.root, None, notify=lambda event: None)

    async def test_settings_do_not_start_bridge(self):
        with patch("studio.app.import_module", side_effect=AssertionError("unexpected import")):
            await self.app.command({"id": "", "action": "detect"})
            view = self.app.view()
            self.assertTrue({"codex", "opencode", "antigravity", "hermes"} <= view["engines"].keys())
            self.assertIsNone(self.app.reg)
            self.assertFalse((self.root / "bridge").exists())

    async def test_probe_lifetime_freshness_and_failure(self):
        self.app.config["models"]["antigravity"]={"models":["stale"],"current":"stale","image":True}
        self.app.persist()
        with patch("studio.engines.discover_builtin_path", return_value=Path("antigravity.exe")):
            new=App(self.root,None,notify=lambda event:None)
            self.assertEqual(new.engines["antigravity"]["models"],[])
            self.assertTrue(new.engines["antigravity"]["image"])
            cmd={"id":"","action":"probe","engine":"antigravity"}
            answer=dict(models=["gemini-a"],current="gemini-a",image=True)
            fake=SimpleNamespace(config=SimpleNamespace(get=lambda key: key))
            with patch.object(new,"bridge",AsyncMock(return_value=fake)),patch("studio.bridge.probe",AsyncMock(
                    side_effect=[answer,{"models":[],"image":False},dict(answer),RuntimeError("never display")])):
                self.assertEqual((await new.command(cmd))["count"],1)
                self.assertEqual(new.engines["antigravity"]["models"],["gemini-a"])
                self.assertNotIn("gemini-a",str(read(new.library)))
                self.assertEqual((await new.command(cmd))["count"],0)
                self.assertFalse(new.engines["antigravity"]["image"])
                self.assertEqual((await new.command(cmd))["count"],1)
                self.assertEqual((await new.command(cmd))["count"],0)
                self.assertNotIn("never display",str(new.engines))
        self.assertEqual(App(self.root,None).engines["antigravity"]["models"],[])

    async def test_registry_is_reused(self):
        fake = SimpleNamespace(start=AsyncMock(), stop=AsyncMock())
        factory = Mock(return_value=fake)
        with patch("studio.app.import_module", return_value=SimpleNamespace(registry=factory)):
            self.assertIs(await self.app.bridge(), fake)
            self.assertIs(await self.app.bridge(), fake)
        fake.start.assert_awaited_once()
        factory.assert_called_once_with(self.root, {})

    async def test_cancel_during_startup_releases_resources(self):
        started = asyncio.Event()
        async def hold():
            started.set()
            await asyncio.Event().wait()
        fake = SimpleNamespace(start=hold, stop=AsyncMock())
        with patch("studio.app.import_module", return_value=SimpleNamespace(registry=lambda path, api_list=None: fake)):
            work = asyncio.create_task(self.app.bridge())
            await asyncio.wait_for(started.wait(), 3)
            work.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await work
        self.assertIsNone(self.app.reg)
        fake.stop.assert_awaited_once()

    async def test_failed_start_leaves_queue_for_retry(self):
        fake = SimpleNamespace(start=AsyncMock(side_effect=OSError("test failure")), stop=AsyncMock())
        self.app.st = {"status": "running", "queue": [{"id": "original"}]}
        with patch("studio.app.import_module", return_value=SimpleNamespace(registry=lambda path, api_list=None: fake)), \
                patch.object(self.app, "persist") as save:
            await self.app.dispatch()
        self.assertIsNone(self.app.reg)
        fake.stop.assert_awaited_once()
        self.assertEqual(self.app.st["status"], "error")
        self.assertEqual(self.app.st["queue"], [{"id": "original"}])
        save.assert_called_once()

    def test_transient_windows_reader_lock(self):
        item = self.root / "sample.json"
        save(item, {"v": 3})
        with patch.object(Path, "read_text", side_effect=[PermissionError(13, "busy"), '{"v": 3}']):
            self.assertEqual(read(item), {"v": 3})
        with patch.object(Path, "read_text", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(PermissionError):
                read(item, {})
        self.assertEqual(read(item), {"v": 3})

    def test_transient_windows_metadata_rename_lock(self):
        import os
        item = self.root / "sample.json"
        save(item, {"v": 1})
        replace = os.replace
        attempts = []
        def locked_once(source, target):
            attempts.append(source)
            if len(attempts)==1:
                raise PermissionError(13, "busy")
            return replace(source,target)
        with patch("studio.common.os.replace", side_effect=locked_once):
            save(item, {"v": 2})
        self.assertEqual(read(item), {"v": 2})
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])

    def test_effort_validation_matches_installed_adapter(self):
        from agent_bridge.models import SELECTION_PATTERN
        self.assertEqual(EFFORT.pattern, SELECTION_PATTERN)
