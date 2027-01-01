# =============================================================================
# ARMOR-NETWORK - what must survive a damaged file, a restart, a slow router and a lost message
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from armor_network import cli, mqtt_out, parsers, router_login
from armor_network.agent import Agent, Config
from armor_network.internet import InternetMonitor
from armor_network.inventory import Inventory


class DamagedStateTests(unittest.TestCase):
    def test_a_state_file_that_is_not_an_object_does_not_stop_the_start(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, build in (("inventory.json", Inventory), ("internet.json", InternetMonitor)):
                path = Path(folder) / name
                path.write_text("[]", encoding="utf-8")
                with redirect_stderr(io.StringIO()) as said:
                    build(path)
                if name == "inventory.json":
                    self.assertIn("INVENTORY_LOST", said.getvalue())


class ToldOnceTests(unittest.TestCase):
    def test_a_finding_told_before_a_restart_is_not_told_again(self):
        port = [{"id": "d1", "ports": [{"port": 445, "proto": "tcp"}]}]
        with tempfile.TemporaryDirectory() as folder:
            told = []
            for _ in range(2):
                agent = Agent(mock.Mock(**{"monotonic_ms.return_value": 0}), Config(data_dir=Path(folder)))
                with mock.patch.object(agent.inventory, "snapshot", return_value=port):
                    told.append([event["kind"] for event in agent._findings(1000, {})])
                agent.inventory.save(force=True)
        self.assertEqual(told, [["risky_port"], []])


class PingTests(unittest.TestCase):
    def test_a_reply_in_japanese_or_chinese_is_understood(self):
        self.assertEqual(parsers.parse_ping("192.168.0.1 からの応答: バイト数 =32 時間 =3ms TTL=64"), (3.0, 64))
        self.assertEqual(parsers.parse_ping("来自 192.168.0.1 的回复: 字节=32 时间<1ms TTL=128"), (0.5, 128))
        self.assertEqual(parsers.parse_ping("64 bytes from 192.168.0.1: icmp_seq=1 ttl=64 time=1.25 ms"), (1.25, 64))


class SlowRouterTests(unittest.TestCase):
    def test_the_reading_of_a_slow_router_stops_at_its_limit(self):
        clock = [0.0]
        asked = []

        def http(url, body, headers, user, password):
            asked.append(body)
            clock[0] += 3.0
            if b"NumberOfEntries" in body:
                return 200, "<NewHostNumberOfEntries>256</NewHostNumberOfEntries>"
            return 200, "<NewIPAddress>192.168.0.9</NewIPAddress><NewHostName>tv</NewHostName>"

        with mock.patch.object(router_login.time, "monotonic", lambda: clock[0]):
            found = router_login.read_tr064("http://192.168.0.1:49000", "u", "p", http)
        self.assertLessEqual(len(asked), 12)
        self.assertTrue(found)


class Broker:
    def __init__(self, replies):
        self.replies, self.sent = list(replies), []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def settimeout(self, _):
        pass

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, _):
        return self.replies.pop(0) if self.replies else b""


class MqttTests(unittest.TestCase):
    def test_a_message_the_broker_does_not_acknowledge_is_not_delivered(self):
        with mock.patch.object(mqtt_out.socket, "create_connection", return_value=Broker([b"\x20\x02\x00\x00"])):
            with self.assertRaises(mqtt_out.MqttError):
                mqtt_out.publish("mqtt://broker.local", "armor/x", b"{}")
        broker = Broker([b"\x20\x02\x00\x00", b"\x40\x02\x00\x01"])
        with mock.patch.object(mqtt_out.socket, "create_connection", return_value=broker):
            mqtt_out.publish("mqtt://broker.local", "armor/x", b"{}")
        self.assertEqual(broker.sent[1][0], 0x32)
        self.assertEqual(broker.sent[2], b"\xe0\x00")

    def test_a_port_out_of_range_is_refused_with_a_message(self):
        with self.assertRaisesRegex(ValueError, "port"):
            mqtt_out.check_mqtt_url("mqtt://broker.local:99999")


class RetryTests(unittest.TestCase):
    def test_the_wait_after_a_failed_delivery_is_a_minute_at_most(self):
        self.assertEqual(cli.MAX_RETRY_S, 60)


if __name__ == "__main__":
    unittest.main()
