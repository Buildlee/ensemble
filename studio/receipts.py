"""Read complete, bounded Bridge replies. A result page is not a model turn."""
from .common import SECRET
from .protocol import agent_action, apply_action, people

PAGE = 60_000  # Bridge's per-request maximum, in Unicode characters.
LIMIT = 4 * PAGE
_IDENTITY = ("task_id", "session_id", "status", "agent", "model", "observed_model",
             "observed_effort", "started_at", "finished_at", "result_total_chars")


async def read_result(reg, task):
    first = await reg.get_result(task, max_chars=PAGE)
    if not first.get("has_more"):
        return first
    # Never concatenate a legacy summary, a moving cursor, or a different task.
    # On an incomplete read leave the original truncation signal intact.
    total = first.get("result_total_chars")
    if (first.get("task_id") != task or first.get("status") != "completed"
            or type(total) is not int or not PAGE < total <= LIMIT):
        return first
    page, offset, parts = first, 0, []
    while True:
        end = min(offset + PAGE, total)
        part = page.get("result_text")
        if (page.get("result_complete") is not True or page.get("result_source") != "artifact"
                or any(page.get(key) != first.get(key) for key in _IDENTITY)
                or page.get("result_offset") != offset or not isinstance(part, str)
                or len(part) != end - offset or page.get("has_more") is not (end < total)):
            return first
        parts.append(part)
        if end == total:
            if page.get("next_cursor") is not None or page.get("result_truncated"):
                return first
            return dict(first, result_text="".join(parts), has_more=False, result_truncated=False,
                        next_cursor=None, pages=len(parts))
        if page.get("next_cursor") != end:
            return first
        offset = end
        page = await reg.get_result(task, cursor=offset, max_chars=PAGE)


async def recover_work(reg, st, project):
    """On resume only, salvage a completed scoped delivery rejected at the old page boundary."""
    if (st.get("status") != "running" or st.get("gate") or st.get("pendingGates")
            or any(not t.get("end") for t in st["turns"])):
        return False
    recovered = False
    for job in list(st["queue"]):
        writes = (job.get("schedule") or {}).get("writes")
        if job["kind"] != "work" or not job.get("correction") or not writes:
            continue
        row = next((t for t in reversed(st["turns"]) if t["job"] == job["id"]), None)
        diag = (row or {}).get("diagnostic") or {}
        if (diag.get("code") != "TRUNCATED" or diag.get("chars") != PAGE
                or row.get("status") != "failed" or not row.get("verified")
                or row.get("generation", 1) != st.get("generation", 1)
                or row.get("incoming") != job["task"]
                or any(row.get(k) != job.get(k) for k in ("role", "kind", "source", "schedule"))):
            continue
        spec = people(st)[job["role"]]
        session = reg.sessions.get(row.get("session"))
        # Bridge stores the original idempotency mapping as (fingerprint, task_id).
        binding = getattr(reg, "_requests", {}).get(row.get("request"))
        if (not binding or not row.get("task") or binding[1] != row["task"]
                or not row.get("native") or not session or session.native_session_id != row["native"]
                or session.agent != spec["engine"] or row.get("engine") != spec["engine"]
                or row.get("model") != spec["model"] or not row.get("observed")
                or not row.get("bridgeStarted") or not row.get("bridgeFinished")):
            continue
        result = await read_result(reg, row["task"])
        if (not result.get("pages") or result.get("session_id") != row["session"]
                or result.get("agent") != row["engine"] or result.get("model") != row["model"]
                or result.get("observed_model") != row["observed"]
                or result.get("started_at") != row["bridgeStarted"]
                or result.get("finished_at") != row["bridgeFinished"]):
            continue
        raw = result["result_text"].strip()
        if SECRET.search(raw):
            continue
        try:
            payload, _ = agent_action(raw, row["engine"], job)
            edits = payload.get("edits")
            # No replay of routing, reads, edits to existing files, or acceptance.
            if (payload["action"] != "complete" or not isinstance(edits, list) or not edits
                    or any(not isinstance(e, dict) or e.get("before") is not None
                           or e.get("path") not in writes or e["path"] in st["drafts"] for e in edits)):
                continue
            apply_action(st, project, job, payload, row)
        except (ValueError, TypeError, KeyError):
            continue  # The normal correction job still owns this reply.
        row.update(status="completed", recoveredDiagnostic=row.pop("diagnostic"),
                   receiptPages=result["pages"])
        row.pop("error", None)
        row.pop("correcting", None)
        recovered = True
    return recovered
