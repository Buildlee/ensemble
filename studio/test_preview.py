"""No user project or GUI needed for the preview protocol tests."""
import io
import struct
import unittest
from unittest.mock import patch
from .preview import snapshot
from .app import App


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.state = dict(id="s", reviewKey="k", status="review", drafts={
            "测试/index.html":{"before":"OLD","after":"<script src='app.js'></script>"},
            "测试/app.js":{"after":"window.count=2"},
            "notes.md":{"after":"not an asset"},
            "other.html":{"after":"unrelated page"},
        })
        self.cmd = dict(action="previewWeb", id="s", key="k", path="测试/index.html")

    def test_only_proposed_assets(self):
        for status in ("review", "done"):
            f=io.BytesIO(snapshot(dict(self.state,status=status),self.cmd))
            def number():
                return struct.unpack("<I",f.read(4))[0]
            def field():
                return f.read(number()).decode("utf-8")
            self.assertEqual(f.read(4),b"EVP1")
            self.assertEqual(field(),self.cmd["path"])
            files={field():field() for _ in range(number())}
            self.assertEqual(files,{"测试/index.html":"<script src='app.js'></script>","测试/app.js":"window.count=2"})
            self.assertEqual(f.read(),b"")

    def test_forged_old_and_non_web_targets(self):
        for changes in ({"id":"old"},{"key":"old"},{"path":"../../index.html"},{"path":"C:/index.html"},
                        {"path":"notes.md"},{"path":"unknown.html"},{"path":"测试/app.js"},{"path":None}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                snapshot(self.state,dict(self.cmd,**changes))
        for status in ("applying","paused","running","error"):
            with self.assertRaises(ValueError):
                snapshot(dict(self.state,status=status),self.cmd)

    def test_content_limits(self):
        for text in ("x"*660000,'api_key = "not-a-real-credential"'):
            self.state["drafts"]["测试/app.js"]["after"]=text
            with self.assertRaises(ValueError):
                snapshot(self.state,self.cmd)

    async def test_app_dispatch_does_not_accept(self):
        app=App.__new__(App)
        app.st=self.state
        app.config={}
        with patch("studio.preview.open_page",return_value={"key":"k"}) as fn:
            self.assertEqual(await app.command(self.cmd),{"key":"k"})
            fn.assert_awaited_once()
            with self.assertRaises(ValueError):
                await app.command(dict(self.cmd,id="wrong-run"))
            fn.assert_awaited_once()
        self.assertEqual(app.st["status"],"review")
