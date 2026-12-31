"""Generic network policy for built-in Antigravity ACP and optional region checks.

Removes any hardcoded dependency on Scoop v2rayN or a fixed loopback port.
Users choose direct, system proxy, or a custom HTTP proxy URL in Settings.
"""
import asyncio
from http.client import HTTPSConnection, HTTPException
from urllib.parse import urlparse

from .api_providers import resolve_proxy_url

SERVICE = "daily-cloudcode-pa.googleapis.com"


class ProxyUnavailable(RuntimeError):
    """Only fixed, credential-free diagnostics may leave the preflight."""


def environment(root=None):
    url = resolve_proxy_url(root)
    if not url:
        return {}
    return dict(
        HTTP_PROXY=url,
        HTTPS_PROXY=url,
        ALL_PROXY=url,
        NO_PROXY="localhost,127.0.0.1,::1",
    )


def _check(root=None):
    proxy_url = resolve_proxy_url(root)
    if not proxy_url:
        # Direct mode: verify TLS reachability without requiring a local proxy process.
        conn = HTTPSConnection(SERVICE, 443, timeout=6)
        try:
            conn.connect()
        except (OSError, HTTPException):
            raise ProxyUnavailable("无法连接到 Antigravity 服务。如需通过代理访问，请在「设置 → 网络代理」中配置。") from None
        finally:
            conn.close()
        return
    parsed = urlparse(proxy_url)
    conn = HTTPSConnection(parsed.hostname, parsed.port, timeout=6)
    try:
        conn.set_tunnel(SERVICE, 443)
        conn.connect()
    except (OSError, HTTPException):
        raise ProxyUnavailable("代理无法与 Antigravity 服务建立安全连接，请检查代理地址、端口和节点后重试。") from None
    finally:
        conn.close()


async def require_proxy(root=None):
    try:
        await asyncio.wait_for(asyncio.to_thread(_check, root), timeout=8)
    except TimeoutError:
        raise ProxyUnavailable("连接 Antigravity 超时，请检查网络或代理设置后重试。") from None
