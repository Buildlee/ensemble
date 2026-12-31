"""Direct delivery between assigned members. Never grant write access from a message."""
from .common import sha
from .project import normalized


def recent(st):
    generation = st.get("generation", 1)
    return (e for e in reversed(st["feed"]) if e.get("generation", 1) == generation)


def handoffs(st, item):
    """Deliver the results for actual dependencies and drafts in the declared input list.

    Do this at dequeue, not at dispatch. A dependency may be in a different
    session, still negotiating, or waiting for the user's decision.
    """
    plan = item.get("schedule") or {}
    actor = item["role"]
    if not plan or item["kind"] != "work":
        return []
    drafts = st["drafts"]
    first = "handoffs" not in item
    inputs = set(plan["reads"]) if first else set()
    # A member can discover a dependency by reading a draft after starting.
    # Deliver that version once, even across page requests and retries.
    inputs.update(f["path"] if isinstance(f, dict) else f for f in item.get("files", []))
    pending = set(plan["after"]) if first else set()
    if not inputs and not pending:
        return []
    previous = {(h.get("sourceTurn"), p) for h in item.get("handoffs", []) for p in h["paths"]}
    rows = []
    for event in recent(st):
        if event["kind"] not in ("complete", "revision", "progress"):
            continue
        owner = event["from"]
        source = event.get("schedule") or {}
        dependency = (event["kind"] == "complete" and source.get("group") == plan["group"]
                      and source.get("key") in pending)
        if dependency:
            pending.remove(source["key"])
        # Only route files whose most recent writer still owns the current draft.
        paths = [p for p in event.get("paths", []) if (dependency or p in inputs) and
                 drafts.get(p, {}).get("actor") == owner]
        inputs.difference_update(paths)
        paths = [p for p in paths if (event.get("turn"), p) not in previous]
        if (dependency or paths) and owner != actor:
            rows.append(dict(sender=owner, result=event["message"], paths=paths,
                             sourceTask=source.get("key", ""), sourceTurn=event.get("turn"),
                             basis="dependency" if dependency else "draft"))
        if not inputs and not pending:
            break
    return rows[::-1]


def peer_context(st, item, deliveries):
    """Small routing directory, scoped to the current plan and this member's inbox."""
    plan = item.get("schedule") or {}
    actor = item["role"]
    directory = []
    notes = []
    for e in recent(st):
        assignment = e.get("schedule") or {}
        if (e["kind"] == "assign" and plan and assignment.get("group") == plan["group"]
                and e["to"] != actor):
            directory.append(dict(id=e["to"], task=assignment["key"], goal=e["message"][:100],
                                  writes=(assignment.get("writes") or [])[:6],
                                  purpose=assignment.get("purpose", "work")))
        if e["kind"] == "reviewed" and e["to"] == actor and len(notes) < 3:
            notes.append(dict(sender=e["from"], result=e["message"][:300], paths=e.get("paths", [])[:6]))
    out = {}
    if directory:
        out["assignments"] = directory[::-1]
    if deliveries:
        out["handoffs"] = [dict(sender=h["sender"], task=h["sourceTask"],
                                result=h["result"][:460], paths=h["paths"]) for h in deliveries]
    if notes:
        out["reviewNotes"] = notes[::-1]
    return out


def rounds_used(item):
    # Old sessions predate the per-partner counter.
    used = dict(item.get("peerRounds", {}))
    if item.get("peer") and item["peer"] not in used:
        used[item["peer"]] = len(item.get("thread", [])) // 2
    return used


def allowed_peers(st, item):
    used = rounds_used(item)
    return [p["id"] for p in st["team"]["members"]
            if p["id"] != item["role"] and used.get(p["id"], 0) < st["team"]["rounds"]]


def recipient(st, item, target, paths, needs_lead):
    """Bypass a relay only for an unambiguous, file-specific question."""
    lead = st["lead"]
    if target != lead or needs_lead or not paths:
        return target
    group = (item.get("schedule") or {}).get("group")
    writers = {}
    if group:
        for event in recent(st):
            plan = event.get("schedule") or {}
            if event["kind"] == "assign" and plan.get("group") == group:
                for path in plan.get("writes") or []:
                    writers.setdefault(path, set()).add(event["to"])
    owners = set()
    for path in paths:
        author = st["drafts"].get(path, {}).get("actor")
        matches = writers.get(path, set()) | ({author} if author else set())
        if len(matches) != 1:
            return target
        owners.update(matches)
    if len(owners) == 1 and item["role"] not in owners:
        return next(iter(owners))
    return target


def revision_scope(st, requester, author, files):
    paths = list(dict.fromkeys(f["path"] for f in files))
    if not paths:
        raise ValueError("反馈请列出已读过的作者草稿，其他问题请直接协商")
    for path in paths:
        draft = st["drafts"].get(path)
        if not draft or draft["actor"] != author:
            raise ValueError("只能请当前草稿的作者修正其负责的文件")
        revision = sha(normalized(draft["after"]).encode())
        if st["seen"].get(requester, {}).get(path) != revision:
            raise ValueError("反馈前请先 read 最新草稿")
    return paths


def scope(item):
    if item["kind"] == "reviseDraft":
        return item["repairPaths"]
    return (item.get("schedule") or {}).get("writes")


def check_revision(st, item, edits):
    for edit in edits:
        path = edit["path"]
        draft = st["drafts"].get(path)
        if (not draft or draft["actor"] != item["role"] or
                sha(normalized(draft["after"]).encode()) != item["versions"][path]):
            raise ValueError("最新草稿与反馈版本不一致，请用空 edits 说明情况，让审查者重新核对")


def review_targets(deliveries):
    targets = {}
    for h in deliveries:
        paths = targets.setdefault(h["sender"], [])
        paths.extend(p for p in h["paths"] if p not in paths)
    return targets
