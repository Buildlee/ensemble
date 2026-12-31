"""Dependency, session and file reservations for independent work in one durable queue."""
import re

from .common import uid
from .project import filename, validate_destinations

DEFAULT_PARALLEL = 3
MAX_PARALLEL = 8
IDENTIFIER = re.compile(r"[A-Za-z0-9_\-.]{1,48}")


def annotate(tasks, jobs, members):
    """Named dependencies are local to one dispatch. Old plans keep their serial semantics."""
    if not any({"id","after","writes","purpose"} & x.keys() for x in tasks):
        return
    group = uid()
    planned = {}
    for i, (raw, job) in enumerate(zip(tasks, jobs), 1):
        key = raw.get("id", f"job{i}")
        if not isinstance(key, str) or not IDENTIFIER.fullmatch(key) or key in planned:
            raise ValueError("每项分工的 id 要唯一，用英文、数字、点、下划线或短横线")
        needs = raw.get("after", [])
        if (not isinstance(needs, list) or len(needs) > 24 or
                any(not isinstance(n, str) or n == key for n in needs)):
            raise ValueError("after 只能填写本次计划内其他分工的 id 数组")
        writes = raw.get("writes")
        if writes is not None:
            if not isinstance(writes, list) or len(writes) > 120:
                raise ValueError("writes 请列出将修改或新增的相对文件路径，最多 120 个")
            writes = list(dict.fromkeys(filename(p) for p in writes))
        if members[job["role"]]["readonly"]:
            if writes:
                raise ValueError("只读成员的 writes 必须为空数组")
            writes = []
        # Unknown edit scopes are exclusive. A claim never grants read/write permission.
        job["schedule"] = dict(group=group, key=key, after=list(dict.fromkeys(needs)), writes=writes,
                               reads=[v["path"] for v in job["files"]])
        purpose = raw.get("purpose", "work")
        if purpose not in ("work", "review"):
            raise ValueError("purpose 只能是 work 或 review")
        if purpose == "review":
            if writes:
                raise ValueError("审查分工只读，writes 请填写空数组")
            job["schedule"].update(purpose="review", writes=[])
        planned[key] = set(needs)
    validate_destinations(path for job in jobs for path in job['schedule']['writes'] or [])
    if any(deps - planned.keys() for deps in planned.values()):
        raise ValueError("after 引用了不存在的分工，请使用本次 jobs 中的 id")
    while planned:
        ready = {key for key, deps in planned.items() if not deps}
        if not ready:
            raise ValueError("分工之间存在循环依赖，请调整 after")
        planned = {key: deps - ready for key, deps in planned.items() if key not in ready}


def _paths(job):
    meta = job.get("schedule") or {}
    writes = {p.casefold() for p in meta.get("writes") or []}
    # An author's limited repair runs inside the reviewer's branch. Reserve
    # its targets in addition to the original reads and writes.
    writes.update(p.casefold() for p in job.get("repairPaths", []))
    reads = {p.casefold() for p in meta.get("reads", [])}
    reads.update((f["path"] if isinstance(f, dict) else f).casefold() for f in job.get("files", []))
    return writes, reads


BRANCH_CALLS = {"work", "consult", "debate", "mediate", "route", "notify", "reviseDraft"}
SIDE_CALLS = {"visual", "compare", "inquiry"}


def same_assignment(a, b):
    first = a.get("schedule")
    second = b.get("schedule")
    return bool(first and second and first["group"] == second["group"] and first["key"] == second["key"])


def file_conflict(a, b):
    # Omitted scopes are exclusive, including while the owner is waiting for a decision.
    if any((j.get("schedule") or {}).get("writes") is None for j in (a, b)):
        return True
    aw, ar = _paths(a)
    bw, br = _paths(b)
    return bool((aw & (bw | br)) or (bw & ar))


def overlap(a, b):
    """One in-flight call per native session. Route, acknowledgement and resumption stay ordered."""
    if a["role"] == b["role"] or same_assignment(a, b):
        return True
    if a["kind"] in SIDE_CALLS or b["kind"] in SIDE_CALLS:
        return a["kind"] in SIDE_CALLS and b["kind"] in SIDE_CALLS
    return file_conflict(a, b)


def questions(st):
    return ([st["gate"]] if st.get("gate") else []) + st.get("gateBacklog", [])


def held_jobs(st):
    # A human decision replaces a queue entry but does not complete its assignment.
    return [g["context"] for g in questions(st) if g.get("context")]


def can_decide(st):
    if not st.get("gate") or st.get("status") not in ("running", "waiting"):
        return False
    return not st.get("pendingQuestion") and not any(
        j["kind"] in ("compare", "inquiry", "visual") for j in st.get("queue", []))


def pending_dependencies(queue, job, held=()):
    schedule = job.get("schedule")
    if not schedule:
        return []
    pending = {j["schedule"]["key"] for j in (*queue, *held)
               if (j.get("schedule") or {}).get("group") == schedule["group"]}
    return [name for name in schedule["after"] if name in pending]


def waits_on_decision(job, held):
    if job["kind"] in SIDE_CALLS:
        return False
    return any(same_assignment(job, h) or file_conflict(job, h) for h in held)


def ready_batch(st, active, room):
    """Scan a single plan. A conversation takes only its own slot and file reservation."""
    queue = st["queue"]
    held = held_jobs(st)
    running = [j for j in queue if j["id"] in active]
    # User questions, comparisons and images can precede a plan. They may run
    # beside independent assignments, but preserve their order relative to a route.
    primary = next((j for j in queue if j["kind"] not in SIDE_CALLS), None)
    group = (primary.get("schedule") or {}).get("group") if primary else None
    scoped = bool(group and primary["kind"] in BRANCH_CALLS)
    if not scoped:
        first = queue[0]
        if active or (held and first["kind"] not in SIDE_CALLS):
            return []
        return [(first, None)]
    result = []
    side = None
    images_before_route = False
    reserved = []
    seen = set()
    for item in queue:
        kind = item["kind"]
        if kind in SIDE_CALLS:
            images_before_route |= kind == "visual"
            if side:
                continue
            side = item
        else:
            plan = item.get("schedule") or {}
            if kind not in BRANCH_CALLS or plan.get("group") != group:
                break  # summary and subsequent plans remain a fence
            if plan["key"] in seen:
                continue
            seen.add(plan["key"])
            if pending_dependencies(queue, item, held) or waits_on_decision(item, held):
                continue
            if any(file_conflict(item, owner) for owner in reserved):
                continue
            # A peer may be busy on a different task. Keep the negotiating
            # branch's files reserved while its request waits for that session.
            if kind != "work" or item.get("threadId"):
                reserved.append(item)
            if images_before_route and kind == "route":
                continue
        if item["id"] in active or any(overlap(item, other) for other in running):
            continue
        result.append((item, None))
        running.append(item)
        if len(result) == room:
            break
    return result


def select_jobs(st, active):
    """Select eligible calls. Restore receipts first, then reserve capacity before starting any coroutine."""
    queue = st["queue"]
    if not queue:
        return []
    limit = min(MAX_PARALLEL, max(1, st["team"].get("parallel", DEFAULT_PARALLEL)))
    # Recover all unfinished receipts before spending budget on new calls. Use the
    # same request IDs or tickets after a restart, even if replies arrived out of order.
    unfinished = [t for t in st["turns"] if not t.get("end")]
    pending = {t["job"]: t for t in unfinished}
    if len(pending)!=len(unfinished) or not pending.keys() <= {j["id"] for j in queue}:
        raise ValueError("存在重复或无法对应到待办任务的回执，已停止自动调用")
    recovering = [(j, pending[j["id"]]) for j in queue if j["id"] in pending and j["id"] not in active]
    if recovering:
        return recovering[:max(0,limit-len(active))]
    # A custom executable may still be undergoing validation before a turn exists.
    unrecorded = len(set(active) - pending.keys())
    room = min(limit-len(active), st["allowance"]-len(st["turns"])-unrecorded)
    if room <= 0:
        return []
    return ready_batch(st, active, room)
