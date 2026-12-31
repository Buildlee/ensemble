"""Offline coverage for the anonymous Google check, including a warm ACP session."""
import gzip
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from agent_bridge.config import EnvConfig
from . import diagnostics, google_region as geo
from .app import App
from .bridge import ProjectACP, builtin_config


def page(country):
    return ('<p><a class="test" data-name="country-version" role="button">'
            'Country version:</a> ' + country + '</p>').encode()


def response(raw, status=200, encoding="identity", mime="text/html"):
    reply = BytesIO(raw)
    reply.status = status
    reply.getheader = Mock(return_value=encoding)
    reply.headers = Mock()
    reply.headers.get_content_type.return_value = mime
    return reply


class RegionTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_country_and_aliases(self):
        for name in ("United States", "Singapore", "Hong Kong", "Taiwan", "Japan", "Germany", "Macao"):
            self.assertEqual(geo._parse(page(name).decode()), name)
        self.assertEqual(geo._parse(page("Trinidad &amp; Tobago").decode()), "Trinidad & Tobago")
        for name in ("China", "Mainland China"):
            with self.assertRaisesRegex(geo.RegionError, "中国大陆"):
                geo._parse(page(name).decode())
        for doc in ("Country version: United States", "", page("Atlantis").decode(),
                    (page("United States")+page("China")).decode(), page("China<script>").decode()):
            with self.assertRaises(geo.RegionError):
                geo._parse(doc)

    async def test_no_cookies_no_redirect_no_cached_result(self):
        with patch.object(geo, "load_proxy", return_value={"mode": "custom", "url": "http://127.0.0.1:7890", "regionCheck": True}), \
             patch.object(geo, "resolve_proxy_url", return_value="http://127.0.0.1:7890"), \
             patch.object(geo, "HTTPSConnection") as make:
            conn = make.return_value
            conn.getresponse.side_effect = [
                response(gzip.compress(page("United States")), encoding="gzip"),
                response(page("China")), response(page("United States"), 302),
                response(b"private"), response(b"x"*(geo._LIMIT+1)), response(page("Japan"), mime="text/plain"),
                response(b"private", encoding="gzip"), TimeoutError("private"), OSError("private")]
            self.assertEqual(await geo.require_region(), "United States")
            for expected in (geo.BLOCKED, geo.UNKNOWN, geo.UNKNOWN, geo.UNKNOWN, geo.UNKNOWN,
                             geo.UNKNOWN, geo.TIMED_OUT, geo.UNKNOWN):
                with self.assertRaises(geo.RegionError) as caught:
                    await geo.require_region()
                self.assertEqual(str(caught.exception), expected)
            self.assertEqual(make.call_count, 9)
            self.assertEqual(conn.close.call_count, 9)
            make.assert_called_with("127.0.0.1",7890,timeout=8)
            conn.set_tunnel.assert_called_with("policies.google.com",443)
            for call in conn.request.call_args_list:
                self.assertEqual(call.args, ("GET","/terms?hl=en"))
                self.assertEqual(set(call.kwargs["headers"]), {"Accept","Accept-Encoding","Cache-Control"})

    async def test_first_turn_and_reuse_both_checked(self):
        cfg = builtin_config("antigravity",Path.cwd())
        adapter = ProjectACP(cfg,Path.cwd(),EnvConfig(discover_proxy=False))
        session = SimpleNamespace(native_session_id=None,session_id="local")
        with patch("studio.agy_proxy.require_proxy",new_callable=AsyncMock), \
             patch.object(geo, "require_region", AsyncMock(side_effect=[
                 geo.RegionError(geo.BLOCKED), "Singapore", geo.RegionError(geo.UNKNOWN), "United States"])) as check, \
             patch("studio.bridge.AcpAdapter.ensure_session",new_callable=AsyncMock) as start:
            for native in (None, "existing"):
                session.native_session_id=native
                before = start.await_count
                with self.assertRaises(geo.RegionError):
                    await adapter.ensure_session(session)
                self.assertEqual(start.await_count,before)
                self.assertEqual(session.native_session_id,native)
                await adapter.ensure_session(session)
                self.assertEqual(start.await_count,before+1)
            self.assertEqual(check.await_count,4)

    async def test_probe_notice_clears_on_recovery(self):
        with patch("studio.engines.discover_builtin_path", return_value=Path("antigravity.exe")):
            app = App(Path.cwd()/"unittest-proxy-empty",None,notify=Mock())
            reg = SimpleNamespace(config=SimpleNamespace(get=lambda key:key))
            cmd = dict(id="",action="probe",engine="antigravity")
            with patch.object(app,"bridge",AsyncMock(return_value=reg)), \
                 patch("studio.bridge.probe",AsyncMock(side_effect=[
                     {"models":["old"]},geo.RegionError(geo.BLOCKED),{"models":["new"]}])):
                self.assertEqual((await app.command(cmd))["count"],1)
                self.assertEqual((await app.command(cmd))["count"],0)
                self.assertEqual(app.view()["engines"]["antigravity"]["regionNotice"],geo.BLOCKED)
                self.assertEqual((await app.command(cmd))["count"],1)
                self.assertFalse(app.view()["engines"]["antigravity"].get("regionNotice"))

    def test_preflight_is_distinct_from_service_error(self):
        for message in geo.MESSAGES:
            report = diagnostics.exception(message)
            self.assertEqual(report["code"],"REGION_CHECK")
            self.assertEqual(report["detail"],message)
            self.assertNotIn("HTTP 400",str(report))
