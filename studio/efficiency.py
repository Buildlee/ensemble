"""Per-assignment lookup pressure. No guessed progress and no synthetic completions."""
from .common import sha, uid
import json

DEFAULT_LIMIT = 5
LOOKUPS = {"read", "list", "search", "attachment", "resource"}


def limit(team):
    n = team.get("lookups", DEFAULT_LIMIT)
    if type(n) is not int or not 2 <= n <= 12:
        raise ValueError("每项分工可连续查阅 2–12 次")
    return n


def advice(team, current):
    trace = current.get("lookup", {})
    count = trace.get("count", 0)
    maximum = limit(team)
    if trace.get("stop") or count >= maximum:
        return ("查阅已结束。只从本轮允许的业务动作中选一项，严禁再请求材料。"
                "据已知事实提交结果，缺失的依据写明未验证。需要帮助时可向相关成员协商，不要虚构结论。")
    return (f"每项分工可连续查阅 {maximum} 次，剩余 {maximum-count} 次。"
            "使用已收到的资料，合并关联文件的读取。若材料标有 more，按行号续读，不重复请求同一页。")


def signature(action, spec):
    return sha(json.dumps([action, spec], sort_keys=True, ensure_ascii=False).encode())


def read_signature(project, drafts, files):
    # Compare pages against their current draft/source, not just filenames.
    result = []
    for f in files:
        try:
            version = sha(project.source(f["path"], drafts).encode())
        except (ValueError, OSError):
            version = None
        result.append((f["path"], f["line"], version))
    return sorted(result)



def record(team, current, row, action, spec):
    """Carry a bounded set of fingerprints, never text from files or servers."""
    trace = current.get("lookup", {})
    seen = trace.get("seen", [])
    cap = limit(team)
    count = trace.get("count", 0)
    sig = signature(action, spec)
    repeated = sig in seen
    stopped = trace.get("stop") or count >= cap
    if not repeated and not stopped:
        count += 1
        seen = [*seen, sig]
    reason = "limit" if stopped or count >= cap else ("duplicate" if repeated else "")
    next_trace = {"count": count, "seen": seen}
    if reason:
        next_trace["stop"] = True
    if stopped or repeated:
        next_trace["blocked"] = True
    row["lookup"] = {"used": count, "limit": cap, "reason": reason, "skipped": bool(stopped or repeated)}
    return next_trace, bool(stopped or repeated), bool(trace.get("blocked"))


def hold(st, current, row, msg, name):
    # Only a second ignored instruction can park this assignment. Its consumers
    # still depend on it and the other independent assignments remain eligible.
    gate = dict(id=uid(), kind="research", subject=f"{name} 需要补充依据",
                message="已停止重复查阅。请补充范围、文件位置或处理意见。最后一次请求为 " + msg[:360],
                options=[], impacts=[], context=current)
    if st.get("gate"):
        st.setdefault("gateBacklog", []).append(gate)
    else:
        st.update(status="waiting", gate=gate)
    row["held"] = True
    return gate


def resume(current, reply):
    item = {k:v for k,v in current.items()
            if k not in ("lookup", "attempt", "correction", "evidence", "resourceRequest")}
    item.update(id=uid(), choice=reply)
    return item
