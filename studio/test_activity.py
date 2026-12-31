"""Regression checks for imported evidence and non-mutating history navigation."""
import asyncio
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from . import activity
from .app import App
from .common import read, save, sha


class ActivityTests(unittest.TestCase):
    def setUp(self):
        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.root = Path(tree.name).resolve()
        self.key = "c"*32
        self.folder = self.root/"evidence"/self.key
        self.path = self.folder/"activity.json"
        self.run = dict(id=self.key, status="done", generation=1, rev=3, updated=41,
                        project={"path": "example"}, feed=[
                            {"from": "you", "at": 13, "kind": "request"},
                            {"from": "you", "at": 41, "kind": "accepted"}])
        self.raw = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        self.data = dict(id=self.key, generation=1, requestAt=13, acceptedAt=41, operator="Proxy",
                         steps=[dict(title="Build", summary="Passed", at=42)],
                         screens=[dict(at=15, name="capture.png", digest=sha(self.raw))])
        save(self.path, self.data)
        (self.folder/"screens").mkdir()
        self.image = self.folder/"screens/capture.png"
        self.image.write_bytes(self.raw)

    def test_no_later_generation_misattribution(self):
        self.run["generation"] = 2
        evidence = activity.details(self.root, self.run)
        self.assertEqual(evidence["generation"], 1)
        self.assertEqual(evidence["images"], 1)
        self.assertNotIn("screens", evidence)
        self.run["feed"][1]["generation"] = 2
        self.assertIsNone(activity.details(self.root, self.run))
        with self.assertRaises(ValueError):
            activity.image(self.root, self.run, 0)

    def test_optional_evidence_cannot_break_history(self):
        for value in (None, [], {"id": self.key}, dict(self.data, id="d"*32),
                      dict(self.data, steps=[{"title": []}]), dict(self.data, generation=True)):
            save(self.path, value)
            self.assertIsNone(activity.details(self.root, self.run))
        for raw in (b"{", b"null", b" "*120001, b"\xff"):
            self.path.write_bytes(raw)
            self.assertIsNone(activity.details(self.root, self.run))

    def test_only_attached_unchanged_images(self):
        v = activity.image(self.root, self.run, 0)
        self.assertEqual(base64.b64decode(v["png"]), self.raw)
        for bad in (-1, 1, True, "0", None):
            with self.assertRaises(ValueError):
                activity.image(self.root, self.run, bad)
        self.image.write_bytes(self.raw + b"changed")
        with self.assertRaises(ValueError):
            activity.image(self.root, self.run, 0)
        self.data["screens"][0]["name"] = "../../capture.png"
        save(self.path, self.data)
        with self.assertRaises(ValueError):
            activity.image(self.root, self.run, 0)

    def test_report_is_a_local_directory_only(self):
        folder = self.root/"outputs"/"verified"
        folder.mkdir(parents=True)
        report = folder/"summary.html"
        report.write_bytes(b"verified")
        self.data.update(reportName=report.name, reportFolder=folder.name,
                         reportHash=sha(report.read_bytes()))
        with patch.dict("os.environ", {"ENSEMBLE_REPORTS_DIR": str(self.root/"outputs")}):
            save(self.path, self.data)
            self.assertEqual(activity.report_directory(self.root, self.run), folder)
            for field, value in (("reportName", "../summary.html"), ("reportFolder", ".."),
                                 ("reportHash", "0"*64), ("reportName", "a.exe")):
                save(self.path, {**self.data, field: value})
                with self.assertRaises(ValueError):
                    activity.report_directory(self.root, self.run)

    def test_reading_history_does_not_rewrite_it(self):
        record = self.root/"runs"/(self.key+".json")
        save(record, self.run)
        obj = App.__new__(App)
        obj.root, obj.library = self.root, self.root/"library.json"
        obj.config = dict(active="", history=[dict(id="b"*32), dict(id=self.key)])
        obj.st, obj.task, obj.seq = {}, None, 0
        obj.notify, obj.view = Mock(), Mock(return_value={})
        old = record.read_bytes()
        for before in ("", self.key):
            asyncio.run(obj.command(dict(id=before, action="open", run=self.key)))
        self.assertEqual(record.read_bytes(), old)
        self.assertEqual(read(obj.library)["active"], self.key)
        self.assertEqual(read(obj.library)["history"][0]["id"], "b"*32)
        self.assertEqual(obj.seq, 1)
        obj.notify.assert_called_once()
