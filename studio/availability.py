"""Provider availability is independent of the model's response format."""
from pathlib import Path
import re

from .common import linked
from . import google_region

LOCATION = "Antigravity 暂不支持当前访问地区。请核对账号所属地区和服务可用范围。"
REGION = "antigravity-location"
# Only classify the provider's complete diagnostic, never a sentence in an edit.
_BLOCKED = re.compile(
    r"(?:⚠\ufe0f?\s*)?FAILED_PRECONDITION\s*\(code\s+400\)\s*:\s*"
    r"User location is not supported for the API use\.?", re.I)


def blocked(engine, message):
    return (engine == "antigravity" and isinstance(message, str) and len(message) < 512
            and bool(_BLOCKED.fullmatch(message.strip())))


def record_failure(current, row):
    if current is not None:
        current.pop("attempt", None)
        current.pop("correction", None)
    row.update(providerIssue=REGION, error=LOCATION, diagnostic={
        "category":"服务响应", "code":"HTTP 400 · FAILED_PRECONDITION",
        "reason":"当前访问地区不受支持", "detail":"User location is not supported for the API use.",
        "hint":"请核对账号所属地区和服务可用范围。"})


def recover_legacy(root, st):
    """Check each matching receipt independently. Preserve all original files."""
    if st.get("status") != "error" or "JSON" not in st.get("error", ""):
        return
    roles = {m["id"]:m["engine"] for m in st["team"]["members"]}
    pending = {j["id"]:j for j in st.get("queue", [])}
    latest = set()
    for row in reversed(st.get("turns", [])):
        job = pending.get(row.get("job"))
        if not job or row.get("generation", 1) != st.get("generation", 1):
            continue
        newest = job["id"] not in latest
        latest.add(job["id"])
        if (job["role"] != row.get("role") or roles.get(job["role"]) != "antigravity"
                or row.get("status") != "failed" or "JSON" not in row.get("error", "")):
            continue
        task = row.get("task") or ""
        if not re.fullmatch(r"task_[a-f0-9]{10,32}", task):
            continue
        path = Path(root) / "bridge" / "results" / (task+".txt")
        try:
            if path.resolve()!=path or linked(path) or not path.is_file():
                continue
            with path.open("rb") as source:
                raw = source.read(513).decode("utf-8-sig")
        except (OSError, UnicodeError, RuntimeError):
            continue
        if blocked("antigravity", raw):
            record_failure(job if newest else None, row)
            if newest and len(st["queue"]) == 1:
                st["error"] = LOCATION


def issue(st):
    """Can only reassign a single, unencumbered lead step. Never move a native session."""
    if st.get("status") != "error" or st.get("launchFailures"):
        return None
    jobs = st.get("queue", [])
    if len(jobs) != 1:
        return None
    job = jobs[0]
    row = next((r for r in reversed(st["turns"]) if r.get("job") == job["id"]), None)
    if (not row or row.get("status") != "failed"
            or row.get("role") != job["role"] or not row.get("request")
            or row.get("generation",1) != st.get("generation",1)):
        return None
    engine = next((m["engine"] for m in st["team"]["members"] if m["id"] == job["role"]), None)
    if engine != "antigravity" or row.get("engine", engine) != engine:
        return None
    # Preflight stops before a provider reply. Keep its own diagnostic code,
    # and never guess from arbitrary text in a model's response.
    report = row.get("diagnostic") or {}
    preflight = (report.get("code") == "REGION_CHECK" and report.get("detail") in google_region.MESSAGES)
    if not preflight and row.get("providerIssue") != REGION:
        return None
    choices = []
    if (job["kind"] in ("plan", "amend", "summary", "answer") and st["lead"] == job["role"]
            and not any(st.get(k) for k in ("gate","pendingGates","pendingQuestion","pendingImages"))
            and not any(job.get(k) for k in ("resourceRequest","schedule","thread","evidence"))
            and all(t.get("end") for t in st["turns"])):
        choices = [m["id"] for m in st["team"]["members"]
                   if m["id"] != job["role"] and m["engine"] != "antigravity" and not m.get("readonly")]
    return dict(code="REGION_CHECK" if preflight else REGION, job=job["id"],
                failed=row["request"], role=job["role"], choices=choices)


def handoff(st, cmd):
    info = issue(st)
    new = cmd.get("takeover")
    if (not info or cmd.get("job") != info["job"] or cmd.get("failed") != info["failed"]
            or new not in info["choices"] or "reader" in cmd):
        raise ValueError("待处理任务或负责人已变化，请重新查看")
    # Profiles are shared by reference for a fresh run. Do not change project defaults.
    st["team"] = dict(st["team"], lead=new)
    st["lead"] = new
    st["queue"][0]["role"] = new
    st["queue"][0].pop("correction", None)
    st["unavailableEngine"] = "antigravity"
    return new
