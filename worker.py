"""Start this workspace with the adjacent isolated interpreter (-I -u)."""
import asyncio
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from studio.app import emit, main
from studio.common import LIVE, error, linked
from studio.paths import checks_dir, ensure_runtime_dirs, tmp_dir


def store():
    if len(sys.argv) == 1 or sys.argv[1:] == ["--ekko"]:
        return LIVE
    if len(sys.argv) != 3 or sys.argv[1] not in ("--verify", "--profile") or not re.fullmatch("[0-9a-f]{32}", sys.argv[2]):
        raise ValueError("启动参数无效")
    base = checks_dir(LIVE) / sys.argv[2] / "state"
    if sys.argv[1] == "--profile":
        lib = base / "library.json"
        if not lib.is_file() or linked(lib) or linked(base) or base.resolve() != base:
            raise ValueError("找不到该独立记录，请保留原始会话目录")
    return base


if __name__ == "__main__":
    try:
        root = store()
        ensure_runtime_dirs(root)
        scratch = tmp_dir(root)
        os.environ.setdefault("TEMP", str(scratch))
        os.environ.setdefault("TMP", str(scratch))
        tempfile.tempdir = str(scratch)
        if root.resolve() != root or linked(root.parent):
            raise ValueError("数据目录包含链接，请检查工作台目录")
        for k in tuple(os.environ):
            if k.upper().startswith("AGETOR_"):
                os.environ.pop(k, None)
        if os.name == "nt" and root == LIVE:
            from studio.shared import connect
            connect(root)
        else:
            asyncio.run(main(root))
    except Exception as exc:
        emit({"fatal":error(exc)})
        sys.exit(1)
