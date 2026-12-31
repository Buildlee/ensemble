"""Small, display-safe call diagnostics. Never save a second copy of a prompt or result."""
import json
import re

from .common import SECRET, error, now
from . import google_region

# Accept only standalone, documented error shapes. A model can quote these
# strings inside a successful action (including an edit or a review).
_PROVIDER = re.compile(
    r"(?:⚠\ufe0f?\s*)?([A-Z][A-Z_]{2,45})\s*\(code\s+([45]\d\d)\)\s*:\s*([^\r\n]+)")
_HTTP = re.compile(
    r"(?:API\s+Error|HTTP(?:/[0-9.]+)?(?:\s+Error)?|Error code)\s*:?\s*([45]\d\d)"
    r"(?:(?:\s*[:\-]\s*|\s+)([^\r\n]*))?", re.I)
_SENSITIVE = re.compile(
    r"(?i)authorization|bearer\b|api[ _.-]?key|(?:access|refresh|session)[ _.-]?token|"
    r"cookie|password|passwd|credential|token[\x22\x27]?\s*[=:]|secret|private[ _.-]?key|"
    r"\b(?:sk-|gh[pousr]_|xox[baprs]-|eyJ)[\w.+/-]+|https?://|www\.|"
    r"[\w.+%-]+@[\w.-]+|[a-z]:[\\/]|(?:^|[\s(])(?:/|\\\\)|"
    r"[\w+/=-]{38,}|[<>{}\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
HIDDEN = "返回内容可能含有敏感信息，已隐藏。"
LIMIT = "请检查模型的调用额度和频率限制，稍后再试。"
CONNECT = "请检查引擎与服务的连接，恢复后再试。"
AUTH = "请检查引擎登录状态和所选模型的访问权限。"


def clean(value):
    """Drop the whole first line on suspicion. Do not truncate before checking it."""
    if not isinstance(value, str):
        return ""
    text = (value.strip().splitlines() or [""])[0]
    if SECRET.search(text) or _SENSITIVE.search(text):
        return HIDDEN
    return text[:360] + ("…" if len(text) > 360 else "")


def service(text):
    """Recognize brief service errors, not arbitrary prose or nested action data."""
    if not isinstance(text, str) or len(text) > 4096:
        return None
    text = text.strip()
    tag = ""
    match = _PROVIDER.fullmatch(text)
    if match:
        tag, code, message = match.groups()
    elif match := _HTTP.fullmatch(text):
        code, message = match.groups()
    elif text.startswith("{"):
        try:
            obj = json.loads(text)
        except (ValueError, RecursionError):
            return None
        if not isinstance(obj, dict) or set(obj) - {"error", "request_id", "type"}:
            return None
        err = obj.get("error")
        if not isinstance(err, dict):
            return None
        code = str(err.get("code", ""))
        tag = err.get("status") or err.get("type") or ""
        if not isinstance(tag, str) or not re.fullmatch("[A-Za-z_]{2,45}", tag):
            tag = ""
        if not re.fullmatch("[45][0-9]{2}", code):
            return None
        message = err.get("message")
    else:
        return None
    if clean(tag) == HIDDEN:
        tag = ""
    if code in ("401", "403"):
        reason, hint = "服务拒绝访问", AUTH
    elif code == "429":
        reason, hint = "服务限流或额度不足", LIMIT
    elif code in ("408", "504"):
        reason, hint = "服务响应超时", CONNECT
    elif code.startswith("5"):
        reason, hint = "服务暂时不可用", "请检查服务状态，稍后再试。"
    else:
        reason, hint = "服务拒绝了请求", "请检查模型名称、请求参数和服务要求。"
    return dict(category="服务响应", code="HTTP "+code+(" · "+tag if tag else ""),
                reason=reason, hint=hint, detail=clean(message))


def exception(exc):
    """CLI, Bridge, connection and local validation failures share one shape."""
    text = str(exc)
    if text in google_region.MESSAGES:
        return dict(category="引擎调用", code="REGION_CHECK", reason="Google 出口地区检查",
                    detail=text, hint="确认出口地区可用后重试，工作台会重新检测。")
    if report := service(text):
        return report
    detail = clean(text) or type(exc).__name__
    code, reason, hint = "", "引擎调用失败", "请检查引擎配置和运行状态。"
    if isinstance(exc, TimeoutError) or re.search(r"timed? ?out|ETIMEDOUT|超时|超过 10 分钟", text, re.I):
        code, reason, hint = "TIMEOUT", "调用超时", CONNECT
    elif match := re.search(r"\b(ECONNRESET|ECONNREFUSED|ENOTFOUND|EAI_AGAIN|EPIPE)\b", text, re.I):
        code, reason, hint = match[1].upper(), "连接失败", CONNECT
    elif isinstance(exc, ConnectionError) or re.search(r"network error|connection (?:refused|reset)|failed to fetch", text, re.I):
        code, reason, hint = "CONNECTION", "连接失败", CONNECT
    elif match := re.search(r"\b(?:exit(?:ed with)?(?: status| code)?|returncode)\s*[:=]?\s*(-?\d{1,10})\b", text, re.I):
        code, reason = "EXIT "+match[1], "引擎进程异常退出"
    elif re.search(r"not logged in|authentication failed|unauthorized|登录失效", text, re.I):
        code, reason, hint = "AUTH", "登录或授权失败", AUTH
    elif "会话" in text or "所选模型" in text or "CLI 回报" in text:
        code, reason = "RECEIPT", "会话或模型校验失败"
    elif not isinstance(exc, str):
        code = type(exc).__name__
    return dict(category="引擎调用", code=code, reason=reason, hint=hint, detail=detail)


def response(exc, raw, truncated=False):
    # The parser already reports a line and column. Never store the invalid
    # body, which can contain code, requirements, or credentials.
    report = dict(category="回复校验", chars=len(raw), code="INVALID_ACTION",
                  reason="回复未通过校验", hint="请根据校验信息检查回复内容。", detail=clean(error(exc)))
    if truncated:
        report.update(code="TRUNCATED", reason="回复超过长度限制")
    elif not raw:
        report.update(code="EMPTY_RESPONSE", reason="引擎返回空内容")
    elif isinstance(exc.__cause__, json.JSONDecodeError):
        e = exc.__cause__
        report.update(code="INVALID_JSON", reason="回复格式错误", line=e.lineno, column=e.colno,
                      detail=e.msg, hint="请让模型只返回一个完整的 JSON 对象。")
    return report

def before_dispatch(st, exc, job=None):
    # A launch failure has no Bridge task ID. Keep it separate from actual
    # calls, so viewing it never consumes budget or increments a retry count.
    context = dict(title="准备调用" if job else "启动 Bridge", start=now(), diagnostic=exception(exc))
    if job:
        context.update(role=job["role"], job=job["id"])
    st.setdefault("launchFailures", []).append(context)


def public_turn(row):
    data = {k:v for k,v in row.items() if k != "prompt"}
    if data.get("status") == "failed":
        data["error"] = clean(data.get("error", ""))
        if not data.get("diagnostic") and data["error"]:
            # A legacy summary cannot tell us what the provider returned.
            data["diagnostic"] = dict(category="历史记录", code="", reason="调用失败",
                                      detail=data["error"], hint="此记录只保留了错误摘要。")
    return data
