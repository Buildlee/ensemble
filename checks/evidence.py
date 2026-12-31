"""Link an isolated QA run to a pending review without changing the conversation."""
import argparse
import json
from pathlib import Path

from studio import evidence
from studio.common import LIVE, ROOT, linked
from studio.activity import _file


def directory(path):
    p = Path(path).absolute()
    base = ROOT/"work"
    if (not p.is_relative_to(base) or p == base or p.is_relative_to(LIVE) or not p.is_dir()
            or p.resolve() != p or any(linked(d) for d in (p,*p.parents))):
        raise ValueError("请在独立的本机 work 子目录中验证")
    return p


def run_state(run, *, finishing=False):
    if not evidence.ID.fullmatch(run):
        raise ValueError("无效会话编号")
    st = json.loads(_file(LIVE,LIVE/"runs"/(run+".json"),32*1024*1024))
    if (st["id"] != run or not st.get("reviewKey") or
            (st["status"] != "review" and not (finishing and st["status"] == "done"))):
        raise ValueError("需要待验收的会话")
    return st


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=["prepare","publish"])
    parser.add_argument("run")
    parser.add_argument("copy",help="Isolated candidate under work")
    parser.add_argument("folder",help="Dedicated evidence folder under work")
    a = parser.parse_args()
    st = run_state(a.run, finishing=a.phase=="publish")
    source, work = directory(a.copy), directory(a.folder)
    if source.is_relative_to(work) or work.is_relative_to(source):
        raise ValueError("验证资料与项目副本必须分开")
    binding = work/"binding.json"
    if a.phase=="prepare":
        if binding.exists():
            raise ValueError("该文件夹已绑定过版本，请使用新目录")
        # Work with clean snapshots, without dependencies or generated output.
        paths = []
        for item in source.rglob("*"):
            if linked(item) or len(paths)>6000:
                raise ValueError("副本包含链接或文件数量过多")
            if item.is_file():
                paths.append(item.relative_to(source).as_posix())
        value = evidence.prepare(LIVE,st,source,paths)
        with binding.open("x",encoding="utf8") as f:
            json.dump(value,f,ensure_ascii=False)
        print("Bound",value["count"],"files",value["version"][:12])
    else:
        snapshot = json.loads(_file(work,binding,2_000_000))
        report = json.loads(_file(work,work/"results.json",100_000).decode("utf-8-sig"))
        ref = evidence.publish(LIVE,st,source,snapshot,report,work)
        current = evidence.details(LIVE,st)
        if current.get("id") != ref or current["status"] in ("invalid","stale"):
            raise RuntimeError("无法复核已关联的结果")
        print("Validation",current["version"][:12],current["status"],len(current["images"]),"images")


if __name__ == "__main__":
    main()
