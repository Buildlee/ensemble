"""Hermes transport normalization must not turn arbitrary text into actions."""
import json
import unittest

from . import hermes_cli, protocol


class ResourceTransportTests(unittest.TestCase):
    tail = "</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>"
    sample = '{"action":"resource","ref":"ekko:mcp:ekko-studio-api","message":"只读检查连接"}'

    def test_exact_resource_closing_tags(self):
        for ending in (self.tail, self.tail.replace("\n", "\r\n")):
            for ref in ("hermes:skill:impeccable", "ekko:mcp:ekko-studio-api"):
                data = {"ref": ref, "message": '查看说明 "只读"', "action": "resource"}
                encoded = json.dumps(data, ensure_ascii=False)
                output = hermes_cli.normalize_reply(encoded + ending)
                self.assertEqual(output, encoded)
                self.assertEqual(protocol.unpack(output), data)

    def test_plain_completion_closing_tags(self):
        for action in ("complete", "finish"):
            msg = json.dumps({"action":action, "message":"已复核，未写入"}, ensure_ascii=False)
            self.assertEqual(hermes_cli.normalize_reply(msg+self.tail), msg)
        for action in ("dispatch", "accept", "progress", "review", "arbitrary"):
            raw = json.dumps({"action":action, "message":"拒绝解析"})+self.tail
            self.assertEqual(hermes_cli.normalize_reply(raw), raw)
        for ending in (',"edits":[{"path":"file"}]}', ',"message":"重复"}', ',"files":[]}'):
            raw = '{"action":"complete","message":"完成"'+ending+self.tail
            self.assertEqual(hermes_cli.normalize_reply(raw), raw)

    def test_clean_response_unchanged(self):
        for raw in (self.sample, '{"action":"finish","message":"检查完成"}', 'plain text'):
            self.assertEqual(hermes_cli.normalize_reply(raw), raw)

    def test_no_command_recovery_or_extra_data(self):
        other = '{"action":"complete","message":"完成","edits":[]}'
        for raw in (self.sample + self.tail + other, other + self.tail,
                    self.sample + self.tail + self.tail,
                    self.sample + other + self.tail, self.sample + self.tail[:-1],
                    self.sample + '\nextra' + self.tail, '<tool>' + self.sample + self.tail,
                    self.sample.replace("只读检查连接", "｜DSML｜") + self.tail,
                    self.sample.replace('"message"', '"ref"') + self.tail,
                    self.sample[:-1] + ',"edits":[]}' + self.tail,
                    self.sample[:-1] + ',"ref":"other"}' + self.tail,
                    self.sample.replace('"只读检查连接"', 'false') + self.tail,
                    self.sample[:-1] + self.tail, '['+self.sample+']'+self.tail):
            with self.subTest(raw=raw):
                self.assertEqual(hermes_cli.normalize_reply(raw), raw)
                with self.assertRaises(ValueError):
                    protocol.unpack(hermes_cli.normalize_reply(raw))

    def test_transport_does_not_grant_resource_access(self):
        payload = protocol.unpack(hermes_cli.normalize_reply(self.sample + self.tail))
        job = protocol.job("plan", "m1", "复核项目", "you")
        members = [{"id":"m1", "readonly":True, "resources":[]}]
        st = {"lead":"m1","team":{"members":members}, "queue":[job], "checks":[], "drafts":{}}
        with self.assertRaisesRegex(ValueError, "只能使用已分配"):
            protocol.apply_action(st, None, job, payload, {})
        self.assertEqual(st["queue"], [job])
