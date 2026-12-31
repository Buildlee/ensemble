"""Read-only evidence for a recorded run. It never creates tasks or model messages."""
import base64
from hashlib import sha256
import json
import re

import os
from pathlib import Path
from .common import linked


def _file(base, path, limit):
    if not path.is_relative_to(base) or ".." in path.parts:
        raise ValueError
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError
    if any(linked(p) for p in (path, *path.parents)) or path.resolve() != path:
        raise ValueError
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError
    return data


def _text(value, size):
    if not isinstance(value, str) or not 0 < len(value) <= size or not value.isprintable():
        raise ValueError
    return value


def _time(value):
    if type(value) is not int or not 0 < value < 10**14:
        raise ValueError
    return value


def _read(root, st):
    key = st.get("id")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError
    folder = root / "evidence" / key
    raw = _file(root, folder / "activity.json", 120_000)
    data = json.loads(raw)
    if not isinstance(data, dict) or data["id"] != key:
        raise ValueError
    gen = data["generation"]
    if type(gen) is not int or not 1 <= gen <= st.get("generation", 1):
        raise ValueError
    # Identify the old events individually. Later turns by the user stay attributed to them.
    for name, kind in (("requestAt", "request"), ("acceptedAt", "accepted")):
        stamp = _time(data[name])
        if not any(e.get("from") == "you" and e["kind"] == kind and e["at"] == stamp
                   and e.get("generation", 1) == gen for e in st.get("feed", ())):
            raise ValueError
    if not isinstance(data["steps"], list) or not 1 <= len(data["steps"]) <= 100:
        raise ValueError
    if not isinstance(data["screens"], list) or len(data["screens"]) > 200:
        raise ValueError
    return folder, data


def details(root, st):
    """A damaged optional attachment must not prevent opening the original run."""
    try:
        _, data = _read(root, st)
        steps = [dict(at=_time(r["at"]), title=_text(r["title"], 100),
                      summary=_text(r["summary"], 1500)) for r in data["steps"]]
        return dict(generation=data["generation"], operator=_text(data["operator"], 60),
                    requestAt=data["requestAt"], acceptedAt=data["acceptedAt"],
                    steps=steps, images=len(data["screens"]),
                    report=_text(data["reportName"], 120) if data.get("reportName") else "")
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        return None


def image(root, st, index):
    try:
        folder, data = _read(root, st)
        if type(index) is not int or not 0 <= index < len(data["screens"]):
            raise ValueError
        frame = data["screens"][index]
        name = frame["name"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}\.png", name):
            raise ValueError
        raw = _file(root, folder / "screens" / name, 1_500_000)
        if (not raw.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or
                any(not 0 < int.from_bytes(raw[k:k+4], "big") <= 6000 for k in (16, 20))
                or sha256(raw).hexdigest() != frame["digest"]):
            raise ValueError
        return dict(at=_time(frame["at"]), png=base64.b64encode(raw).decode("ascii"))
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        raise ValueError("截图缺失或内容已变更") from None


def report_directory(root, st):
    """Resolve a verified report in one local output folder. Never run report code."""
    try:
        _, data = _read(root, st)
        raw_base = os.environ.get("ENSEMBLE_REPORTS_DIR", "").strip()
        if not raw_base:
            raise ValueError("未配置验收报告目录")
        base = Path(raw_base)
        if not base.is_dir():
            raise ValueError("验收报告目录不存在")
        name, filename = data["reportFolder"], data["reportName"]
        if (not re.fullmatch(r"[\w-]{1,100}", name)
                or not re.fullmatch(r"[\w-]{1,110}\.html", filename)):
            raise ValueError
        report = base / name / filename
        if sha256(_file(base, report, 12_000_000)).hexdigest() != data["reportHash"]:
            raise ValueError
        return report.parent
    except (OSError, TypeError, KeyError, ValueError, RecursionError):
        raise ValueError("验收报告缺失或内容已变更") from None
