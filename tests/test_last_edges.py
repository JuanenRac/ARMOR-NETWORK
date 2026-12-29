# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""The last uncovered edges of the node, found branch by branch: a neighbour line with no hardware address, a DHCP offer that stops or names its server badly, an outage that ends with the
router and the internet back together, a saved history that cannot be read, a router that refuses one entry, an order of an unknown kind, a page that needs no login and the made-up
network's own web pages. Only stand-ins; nothing here touches a network."""
import http.client
import io
import json
import struct
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
COMMON = ROOT.parent / "ARMOR-COMMON" / "src"
if COMMON.is_dir():
    sys.path.insert(0, str(COMMON))

from armor_network import neighbors, orders, rogue_dhcp, router_login, services, sim_io  # noqa: E402
from armor_network.agent import Agent, Config  # noqa: E402
from armor_network.internet import InternetMonitor, ProbeResult  # noqa: E402
from armor_network.router_login import RouterLogin  # noqa: E402
from armor_network.sim_io import SimIO  # noqa: E402


class Neighbours(unittest.TestCase):
    def test_a_pair_inside_a_foreign_network_is_not_kept(self):
        table: dict[str, str] = {}
        neighbors._pair("192.168.50.5", "aa:bb:cc:dd:ee:01", table, "8.8.8.8")
        self.assertEqual(table, {})
        neighbors._pair("192.168.50.5", "aa:bb:cc:dd:ee:01", table, "192.168.50.1")
        self.assertEqual(table, {"192.168.50.5": "aa:bb:cc:dd:ee:01"})

    def test_a_neighbour_line_with_an_address_and_no_hardware_address_is_left_out(self):
        text = "192.168.50.9 dev eth0 REACHABLE\n192.168.50.10 dev eth0 lladdr aa:bb:cc:dd:ee:10 REACHABLE"
        self.assertEqual(neighbors.parse_ip_neigh(text), {"192.168.50.10": "aa:bb:cc:dd:ee:10"})


def bare_offer(options: bytes, xid: int = 7) -> bytes:
    header = bytearray(236)
    header[0] = 2
    header[4:8] = struct.pack("!I", xid)
    return bytes(header) + rogue_dhcp.MAGIC_COOKIE + options


class DhcpOptions(unittest.TestCase):
    def test_options_that_end_with_the_packet_and_no_end_marker_are_still_read(self):
        self.assertEqual(rogue_dhcp._options(bytes([53, 1, 2])), {53: bytes([2])})

    def test_a_server_identifier_that_is_not_four_bytes_makes_the_offer_unreadable(self):
        self.assertIsNone(rogue_dhcp.parse_offer(bare_offer(bytes([53, 1, 2, 54, 3, 1, 2, 3, 255])), 7))
        good = rogue_dhcp.parse_offer(bare_offer(bytes([53, 1, 2, 54, 4, 192, 168, 1, 1, 255])), 7)
        self.assertEqual(good["server"], "192.168.1.1")


class Clock:
    def __init__(self, start: int = 1_790_000_000_000) -> None:
        self.now = start

    def __call__(self) -> int:
        return self.now


def round_of(monitor, clock, ok, gateway=True, seconds=5):
    clock.now += seconds * 1000
    results = [ProbeResult("1.1.1.1:443", "tcp", ok, 20.0 if ok else None), ProbeResult("8.8.8.8", "dns", ok, 20.0 if ok else None), ProbeResult("web", "http", ok, 20.0 if ok else None)]
    return monitor.feed(clock.now, gateway, results)


class Outages(unittest.TestCase):
    def test_the_router_and_the_internet_that_come_back_together_end_both_outages_at_once(self):
        clock = Clock()
        monitor = InternetMonitor()
        round_of(monitor, clock, True)
        for _ in range(3):
            round_of(monitor, clock, False, gateway=False)
        self.assertEqual(monitor.state, "lan_down")
        self.assertEqual(round_of(monitor, clock, True, gateway=None), [])      # the router is not asked: one good round is not yet "back"
        events = round_of(monitor, clock, True, gateway=None)
        self.assertEqual(sorted(e["kind"] for e in events), ["gateway_up", "internet_up"])
        self.assertEqual({e["outage_s"] for e in events}, {15})
        self.assertEqual(monitor.state, "up")

    def test_a_saved_history_that_cannot_be_read_is_started_again_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "internet.json"
            path.write_text(json.dumps({"history": [{"started_ms": 1}]}), encoding="utf-8")        # an entry with no end
            self.assertEqual(InternetMonitor(path).history, [])
            path.write_text(json.dumps({"history": [{"started_ms": "soon", "ended_ms": 2}]}), encoding="utf-8")
            self.assertEqual(InternetMonitor(path).history, [])
            path.write_text("[1, 2", encoding="utf-8")
            self.assertEqual(InternetMonitor(path).history, [])


class RouterAnswers(unittest.TestCase):
    def test_an_entry_the_router_refuses_is_skipped_and_the_others_are_kept(self):
        def http(url, body, headers, user, password):
            text = body.decode()
            if "GetHostNumberOfEntries" in text:
                return 200, "<NewHostNumberOfEntries>2</NewHostNumberOfEntries>"
            if "<NewIndex>0</NewIndex>" in text:
                return 500, ""
            return 200, "<NewIPAddress>192.168.50.31</NewIPAddress><NewMACAddress>aa:bb:cc:00:00:31</NewMACAddress><NewHostName>tv</NewHostName>"
        login = RouterLogin("tr064", "http://192.168.50.1:49000", "fritz", "secret")
        self.assertEqual(router_login.read_names(login, http), {"192.168.50.31": "tv"})

    def test_openwrt_leases_that_are_not_a_list_give_nothing(self):
        session = "a" * 32

        def http(url, body, headers, user, password):
            call = json.loads(body)
            if call["params"][1:3] == ["session", "login"]:
                return 200, json.dumps({"jsonrpc": "2.0", "id": 1, "result": [0, {"ubus_rpc_session": session}]})
            return 200, json.dumps({"jsonrpc": "2.0", "id": 2, "result": [0, {"dhcp_leases": "none"}]})
        self.assertIsNone(router_login.read_names(RouterLogin("openwrt", "https://192.168.1.1", "root", "secret"), http))


class Kinds(unittest.TestCase):
    def test_a_phone_of_a_maker_of_computers_is_told_by_its_name(self):
        self.assertEqual(services.guess_kind(vendor="Intel Corporate", hostname="Johns-iPhone"), "phone")
        self.assertEqual(services.guess_kind(vendor="Intel Corporate", hostname="workstation"), "computer")


class Answer:
    def __init__(self, status=200, body=b"", server=""):
        self.status, self._body, self.headers = status, body, ({"Server": server} if server else {})

    def read(self, _limit=None):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class CutBody(io.BytesIO):
    def __init__(self, error):
        super().__init__(b"x")
        self._error = error

    def read(self, *_args):
        raise self._error


def inspect(first, user="admin", password="hunter22", port=80):
    with mock.patch.object(orders, "_open", lambda *a, **k: first if not isinstance(first, BaseException) else (_ for _ in ()).throw(first)):
        return orders._inspect_one("192.168.1.9", port, user, password, 1.0)


class Pages(unittest.TestCase):
    def test_a_page_that_asks_for_no_login_says_so_and_names_what_it_is(self):
        result = inspect(Answer(200, b"<title>Printer</title>", server="Boa"))
        self.assertTrue(result["ok"])
        self.assertIn("HTTP 200", result["output"])
        self.assertIn("login: not required", result["output"])
        self.assertIn("server: Boa", result["output"])
        self.assertIn("title: Printer", result["output"])

    def test_a_refusal_whose_body_is_cut_still_gives_its_status_and_its_kind_of_login(self):
        for cut in (OSError("reset"), http.client.IncompleteRead(b"")):
            headers = Message()
            headers["WWW-Authenticate"] = 'Digest realm="cam"'
            error = HTTPError("http://192.168.1.9/", 401, "x", headers, CutBody(cut))
            result = inspect(error, user=None, password=None)
            self.assertIn("HTTP 401", result["output"])
            self.assertIn("required (Digest), no login was given; realm: cam", result["output"])


class MadeUpNetwork(unittest.TestCase):
    def test_a_made_up_register_without_the_maker_gives_a_locally_administered_address(self):
        with mock.patch.object(sim_io.oui, "_table", return_value={}):
            self.assertEqual(sim_io._mac_of("Espressif", "11:22:33"), "02:00:00:11:22:33")

    def test_the_made_up_router_page_answers_to_a_look_and_to_every_kind_of_login(self):
        io_ = SimIO(lambda: 0)
        self.assertEqual(io_.http_look("192.168.50.1", 80), {"ok": True, "output": "http://192.168.50.1:80/ -> HTTP 200\ntitle: router"})
        self.assertFalse(io_.http_look("192.168.50.1", 8080)["ok"])
        none = io_.inspect_web("192.168.50.1", None, None, None)
        self.assertIn("login: required (Digest), no login was given", none["output"])
        refused = io_.inspect_web("192.168.50.1", 80, "root", "wrong")
        self.assertFalse(refused["ok"])
        self.assertIn("login: refused", refused["output"])
        accepted = io_.inspect_web("192.168.50.1", 80, "admin", "admin")
        self.assertTrue(accepted["ok"])
        self.assertIn("factory login", accepted["output"])
        self.assertIn("title: router", accepted["output"])
        absent = io_.inspect_web("192.168.50.77", 80, None, None)       # joins on the third tick: not there yet
        self.assertFalse(absent["ok"])
        self.assertIn("no web interface answered", absent["output"])


def started():
    clock = Clock(0)
    io_ = SimIO(clock)
    agent = Agent(io_, Config(scan_every_s=10, publish_every_s=10, internet_every_s=5))
    agent.step()
    clock.now = 10_000
    return agent, io_, clock


def results_of(agent, *order_list):
    agent.submit(list(order_list))
    message = agent.step()
    return {result["id"]: result for result in message["results"]}


class AgentEdges(unittest.TestCase):
    def test_an_order_of_a_kind_nobody_knows_is_refused_by_name(self):
        agent, _, _ = started()
        result = results_of(agent, orders.Order("u1", "explode", ip="192.168.50.50"))["u1"]
        self.assertEqual((result["ok"], result["output"]), (False, "unknown order"))

    def test_an_answer_with_no_text_travels_without_one(self):
        agent, io_, _ = started()
        io_.inspect_web = lambda ip, port, user, password: {"ok": False}
        result = results_of(agent, orders.Order("w1", "inspect", ip="192.168.50.50", user="admin", password="p", login_withheld=True))["w1"]
        self.assertFalse(result["ok"])
        self.assertNotIn("output", result)

    def test_an_inspection_without_a_login_is_made_without_one_and_without_a_note(self):
        agent, io_, _ = started()
        calls = []
        io_.inspect_web = lambda ip, port, user, password: calls.append((user, password)) or {"ok": True, "output": "looked"}
        result = results_of(agent, orders.Order("w1", "inspect", ip="192.168.50.50"))["w1"]
        self.assertEqual(calls, [(None, None)])
        self.assertEqual(result["output"], "looked")

    def test_a_second_reading_of_the_counters_within_a_second_keeps_the_first_base(self):
        agent, io_, clock = started()
        readings = iter([(1_000_000, 500_000), (1_500_000, 700_000), (2_000_000, 900_000)])
        io_.traffic = lambda: next(readings)
        agent._counters, agent._counted_by, agent._bps = None, "", None
        clock.now = 100_000
        agent._traffic(clock.now)
        agent._traffic(clock.now + 500)                 # half a second later: too soon to say a rate
        self.assertEqual(agent._counters, (100_000, 1_000_000, 500_000))
        self.assertIsNone(agent._bps)
        agent._traffic(clock.now + 10_000)
        self.assertEqual(agent._bps, (800_000, 320_000))

    def test_a_message_of_an_interface_with_no_router_and_before_any_sweep_carries_neither(self):
        io_ = SimIO(Clock(0))
        agent = Agent(io_, Config())
        message = agent.build_message(1_000, {"name": "eth0", "ip": "192.168.50.10", "cidr": "192.168.50.0/24"})
        self.assertNotIn("gateway", message["interface"])
        self.assertNotIn("rx_bps", message["interface"])
        self.assertNotIn("scan", message)


if __name__ == "__main__":
    unittest.main()
