"""Evidence follows a review version, never a project display name or conversation timestamp."""
import base64
import copy
from pathlib import Path
import tempfile
import unittest

from . import evidence
from .app import App
from .common import uid, now, read, save
from .test_helpers import ensure_work_dir
from .project import Project

PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ensure_work_dir(),prefix="proof-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base=self.root/"example"
        self.image=self.root/"ui.png"
        self.copy=self.root/"copy"
        self.copy.mkdir()
        self.base.mkdir()
        (self.base/"page.js").write_bytes(b"first")
        (self.base/"a.png").write_bytes(PIXEL)
        (self.copy/"a.png").write_bytes(PIXEL)
        (self.copy/"page.js").write_bytes(b"revision")
        self.image.write_bytes(PIXEL)
        self.paths=["a.png","page.js"]
        self.st={"id":uid(),"status":"review","reviewKey":uid(),"generation":1,
                 "drafts":{"page.js":dict(actor="m2",before="first",after="revision")},
                 "project":Project(str(self.base)).meta()}
        self.original=copy.deepcopy(self.st)
        self.plan=evidence.prepare(self.root,self.st,self.copy,self.paths)
        self.report={"steps":{k:dict(status="passed",summary="示例",ms=40) for k in evidence.STEPS},
                     "images":[{"title":"屏幕","file":"ui.png"}],"note":"仅测试用例"}

    def publish(self):
        return evidence.publish(self.root,self.st,self.copy,self.plan,self.report,self.root)

    def get(self):
        return evidence.details(self.root,self.st)

    def test_valid_and_tampered_image(self):
        self.assertEqual(self.get()["status"],"pending")
        item=self.publish()
        self.assertEqual(self.get()["status"],"passed")
        result=evidence.image(self.root,self.st,item,0)
        self.assertEqual(base64.b64decode(result["data"].split(",")[1]),PIXEL)
        self.assertEqual(self.original,self.st)
        path=evidence.folder(self.root,self.st)/item/"0.png"
        path.write_bytes(PIXEL[:-2])
        self.assertEqual(self.get()["status"],"invalid")
        with self.assertRaises(ValueError):
            evidence.image(self.root,self.st,item,0)

    def test_mismatched_copy_and_baseline(self):
        self.publish()
        (self.copy/"page.js").write_bytes(b"third")
        with self.assertRaises(ValueError):
            self.publish()
        (self.base/"a.png").write_bytes(PIXEL+b"new")
        self.assertEqual(self.get()["status"],"stale")
        (self.base/"a.png").write_bytes(PIXEL)
        (self.base/"other.js").write_bytes(b"new")
        self.assertEqual(self.get()["status"],"stale")

    def _applied(self, new_file=False):
        if new_file:
            (self.copy/"new.js").write_bytes(b"new")
            self.st["drafts"]["new.js"] = dict(actor="m2",before=None,after="new")
            self.paths.append("new.js")
            self.plan = evidence.prepare(self.root,self.st,self.copy,self.paths)
        self.report["steps"]["browser"] = dict(status="running", summary="进行中", ms=0)
        self.publish()
        (self.base/"page.js").write_bytes(b"revision")
        if new_file:
            (self.base/"new.js").write_bytes(b"new")
        t = now()
        self.st.update(status="done", finished=t, feed=[{"kind":"accepted","from":"you","at":t}])
        self.report["steps"]["browser"] = dict(status="passed", summary="浏览器对照", ms=58)
        return evidence.folder(self.root,self.st)

    def test_finish_after_acceptance_keeps_original_and_version(self):
        folder = self._applied()
        first = (folder/"latest.json").read_bytes()
        before = copy.deepcopy(self.st)
        previous = evidence.stamp(self.root,self.st)
        self.assertIsNone(self.get()["atAcceptance"])
        item = self.publish()
        self.assertNotEqual(previous,evidence.stamp(self.root,self.st))
        self.assertEqual((folder/"latest.json").read_bytes(),first)
        self.assertEqual(self.st,before)
        after = self.get()
        self.assertTrue(after["historical"])
        self.assertEqual(after["atAcceptance"]["steps"]["browser"]["status"],"running")
        self.assertEqual(after["status"],"passed")
        self.assertEqual(after["version"],self.plan["version"])
        self.assertTrue(evidence.image(self.root,self.st,item,0)["data"].startswith("data:image/png"))
        self.report["steps"]["browser"]["status"] = "failed"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.get(),after)
        (self.base/"page.js").write_bytes(b"later unrelated work")
        self.assertEqual(self.get(),after)
        with self.assertRaises(ValueError):
            evidence.prepare(self.root,self.st,self.copy,self.paths)

    def test_late_verification_rejects_changed_data(self):
        folder = self._applied()
        for path in (self.base/"page.js", self.base/"a.png", self.copy/"page.js", self.copy/"a.png"):
            valid = path.read_bytes()
            path.write_bytes(valid+b"!")
            with self.assertRaises(ValueError):
                self.publish()
            path.write_bytes(valid)
        self.report["steps"]["unit"]["ms"] += 1
        with self.assertRaises(ValueError):
            self.publish()
        self.report["steps"]["unit"]["ms"] -= 1
        self.st["feed"].clear()
        with self.assertRaises(ValueError):
            self.publish()
        self.assertFalse((folder/"after.json").exists())
        self.assertEqual(self.get()["status"],"running")

    def test_new_file_and_tampered_after_link(self):
        folder = self._applied(new_file=True)
        self.publish()
        self.assertEqual(self.get()["status"], "passed")
        save(folder/"after.json", read(folder/"latest.json"))
        self.assertEqual(self.get()["status"], "invalid")

    def test_done_without_unfinished_tests_cannot_be_regraded(self):
        self.report["steps"]["browser"]["status"] = "failed"
        self.publish()
        (self.base/"page.js").write_bytes(b"revision")
        t=now()
        self.st.update(status="done", finished=t, feed=[{"kind":"accepted","from":"you","at":t}])
        self.report["steps"]["browser"]["status"]="passed"
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(self.get()["status"],"failed")

    def test_wrong_version(self):
        self.publish()
        self.st["drafts"]["page.js"]["after"]="other"
        self.assertEqual(self.get()["status"],"invalid")
        with self.assertRaises(ValueError):
            self.publish()
        self.st["reviewKey"]=uid()
        self.assertIsNone(self.get())

    def test_rejected_paths_payload_and_media(self):
        for name in ("../outside.png",".env","C:/a.png","bad.ps1/x/../file.md","links\\a.png"):
            with self.assertRaises(ValueError):
                evidence._rel(name)
        self.image.write_bytes(b"not a png")
        with self.assertRaises(ValueError):
            self.publish()
        self.image.write_bytes(PIXEL)
        self.report["images"][0]["file"]="../ui.png"
        with self.assertRaises(ValueError):
            self.publish()
        self.report["images"]=[]
        self.report["note"]="password: private-value-123456"
        with self.assertRaises(ValueError):
            self.publish()

    async def test_latest_version_and_refresh(self):
        events=[]
        app=App(self.root,None,notify=events.append)
        app.st=self.st
        app.st.update(team={"members":[],"lead":""},queue=[],checks=[],feed=[],turns=[])
        app.project=Project(str(self.base))
        await app.sync_validation()
        self.assertEqual(app.view()["validation"]["status"],"pending")
        report=self.publish()
        await app.sync_validation()
        self.assertEqual(app.view()["validation"]["status"],"passed")
        self.report["steps"]["browser"]["status"]="failed"
        self.publish()
        cmd=dict(action="accept",id=self.st["id"],key=self.st["reviewKey"],path=self.st["project"]["path"],
                 evidence=report+"-passed")
        with self.assertRaisesRegex(ValueError,"验证结果已更新"):
            await app.command(cmd)
        self.assertEqual((self.base/"page.js").read_bytes(),b"first")
        self.assertEqual(events[0]["state"]["validation"]["status"],"pending")
        self.assertEqual(events[-1]["patch"]["validation"]["status"],"failed")
        self.assertFalse((self.root/"runs").exists())
        self.assertFalse((self.root/"library.json").exists())
        app.st={}
        await app.sync_validation()
        self.assertNotIn("validation",app.view())
