"""What must not be said, or sent, on a reading that did not happen.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""
import contextlib
import io as text_io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from armor_network import system_io
from armor_network.agent import Agent, Config
from armor_network.inventory import Inventory, Observation
from armor_network.orders import Order
from armor_network.sim_io import SimDevice, SimIO
from armor_network.system_io import SystemIO

CAMERA = "192.168.50.50"
CAMERA_MAC = "c0:56:e3:00:00:50"


class Clock:
    def __init__(self) -> None:
        self.ms = 1_800_000_000_000

    def __call__(self) -> int:
        return self.ms


class SteadyIO(SimIO):
    """The made-up network with a steady clock of its own, so that the time of day can be set back."""

    def __init__(self, devices=None) -> None:
        self.wall = Clock()
        self.steady = 1_000_000
        super().__init__(self.wall, devices=devices if devices is not None else [SimDevice(CAMERA, CAMERA_MAC, "cam", [], {80: ("http", "Webcam")}, 64)],
                         outage=(10**9, 10**9), lan_outage=(10**9, 10**9), conflict_at=10**9)

    def monotonic_ms(self) -> int:
        return self.steady

    def pass_time(self, seconds: float) -> None:
        self.wall.ms += int(seconds * 1000)
        self.steady += int(seconds * 1000)


class PasswordNeedsAKnownMachine(unittest.TestCase):
    def inspect(self, table_after_ping):
        io = SteadyIO()
        pinged: list[str] = []
        io.arp_table = lambda: dict(table_after_ping) if pinged else {}
        real_ping = io.ping_many
        io.ping_many = lambda ips: pinged.extend(ips) or real_ping(ips)
        io.inspect_web = mock.Mock(return_value={"ok": True, "output": "looked"})
        agent = Agent(io, Config(public_info=False))
        order = Order(id="o1", type="inspect", ip=CAMERA, mac=CAMERA_MAC, port=80, user="admin", password="secret")
        result = agent._execute(order, io.interface())
        return io.inspect_web.call_args.args, result, pinged

    def test_unknown_address_gets_no_password_and_says_so(self):
        args, result, pinged = self.inspect({})
        self.assertEqual(args[2:], (None, None))
        self.assertIn("not used", result["output"])
        self.assertEqual(pinged, [CAMERA])

    def test_the_echo_teaches_the_address_and_the_password_goes(self):
        args, _result, _pinged = self.inspect({CAMERA: CAMERA_MAC})
        self.assertEqual(args[2:], ("admin", "secret"))


class RouterPage(unittest.TestCase):
    def probe(self, status, url="http://connectivitycheck.gstatic.com/generate_204"):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.status = status
        response.geturl.return_value = url
        with mock.patch.object(system_io.socket, "create_connection", side_effect=OSError), mock.patch.object(system_io.socket, "socket", side_effect=lambda *a: mock.Mock(recvfrom=mock.Mock(side_effect=OSError))), \
                mock.patch.object(system_io, "urlopen", return_value=response):
            return SystemIO().probe_internet()[-1].ok

    def test_only_the_empty_answer_of_the_page_itself_counts(self):
        self.assertTrue(self.probe(204))
        self.assertFalse(self.probe(200))
        self.assertFalse(self.probe(204, "http://192.168.50.1/no-line"))


class TwoAddresses(unittest.TestCase):
    def rounds(self, inventory, start, observations, count=1):
        events = []
        for i in range(count):
            events += inventory.observe(start + i * 60_000, [Observation(**o) for o in observations])
        return [e["kind"] for e in events]

    def test_two_addresses_of_one_machine_are_not_a_change(self):
        inventory = Inventory(baseline_rounds=1)
        both = [{"ip": "192.168.50.20", "mac": CAMERA_MAC, "latency_ms": 1.0}, {"ip": "192.168.50.21", "mac": CAMERA_MAC, "latency_ms": 1.0}]
        self.assertNotIn("ip_changed", self.rounds(inventory, 0, both, 10))
        self.assertEqual(inventory.devices[CAMERA_MAC].ip, "192.168.50.20")
        self.assertIsNotNone(inventory.find_by_ip("192.168.50.21"))
        self.assertNotIn("ip_changed", self.rounds(inventory, 600_000, both[::-1], 3))

    def test_a_change_is_said_once_when_the_old_one_stops_answering(self):
        inventory = Inventory(baseline_rounds=1)
        self.rounds(inventory, 0, [{"ip": "192.168.50.20", "mac": CAMERA_MAC, "latency_ms": 1.0}])
        moved = [{"ip": "192.168.50.20", "mac": CAMERA_MAC}, {"ip": "192.168.50.30", "mac": CAMERA_MAC, "latency_ms": 1.0}]   # the old one lingers in the ARP table
        self.assertEqual(self.rounds(inventory, 60_000, moved, 5).count("ip_changed"), 1)
        self.assertEqual(inventory.devices[CAMERA_MAC].ip, "192.168.50.30")

    def test_the_second_address_takes_over_when_the_first_has_been_quiet(self):
        inventory = Inventory(baseline_rounds=1, offline_after_s=180)
        self.rounds(inventory, 0, [{"ip": "192.168.50.20", "mac": CAMERA_MAC, "latency_ms": 1.0}, {"ip": "192.168.50.21", "mac": CAMERA_MAC, "latency_ms": 1.0}])
        kinds = self.rounds(inventory, 60_000, [{"ip": "192.168.50.21", "mac": CAMERA_MAC, "latency_ms": 1.0}], 6)
        self.assertEqual(kinds.count("ip_changed"), 1)
        self.assertEqual(inventory.devices[CAMERA_MAC].ip, "192.168.50.21")


class AsleepIsNotClosed(unittest.TestCase):
    def test_silence_and_refusal_are_told_apart(self):
        with mock.patch.object(system_io.socket, "create_connection", side_effect=TimeoutError):
            self.assertIsNone(SystemIO().scan_ports(CAMERA, (80, 445)))
        with mock.patch.object(system_io.socket, "create_connection", side_effect=ConnectionRefusedError):
            self.assertEqual(SystemIO().scan_ports(CAMERA, (80, 445)), {})

    def test_a_device_that_says_nothing_keeps_its_ports(self):
        io = SteadyIO(devices=[SimDevice(CAMERA, CAMERA_MAC, "nas", [], {445: ("smb", "")}, 128)])
        io.ping_many = lambda ips: {}
        answers = [{445: ("smb", None)}, None, {445: ("smb", None)}]
        io.scan_ports = lambda ip, ports: answers.pop(0) if ip == CAMERA else {}
        agent = Agent(io, Config(public_info=False, ports_every_s=60))
        kinds: list[str] = []
        for _ in range(3):
            kinds += [e["kind"] for e in agent._scan(io.now_ms(), io.interface())]
            io.pass_time(120)
        self.assertEqual(answers, [])
        self.assertNotIn("port_closed", kinds)
        self.assertNotIn("port_opened", kinds)
        self.assertEqual(list(agent.inventory.devices[CAMERA_MAC].ports), [445])


class DhcpNotLooked(unittest.TestCase):
    def test_not_being_able_to_look_keeps_what_was_found(self):
        io = SteadyIO()
        answers = [[{"server": "192.168.50.66", "offered": "192.168.50.90"}], None, None]
        io.dhcp_offers = lambda: answers.pop(0)
        agent = Agent(io, Config(public_info=False, rogue_dhcp=True, rogue_dhcp_every_s=60))
        errors = text_io.StringIO()
        events: list[dict] = []
        with contextlib.redirect_stderr(errors):
            for _ in range(3):
                events += agent._findings(io.now_ms(), io.interface())
                io.pass_time(120)
        self.assertEqual([e["kind"] for e in events], ["rogue_dhcp"])
        self.assertEqual(len(agent._last_rogue), 1)
        self.assertEqual(errors.getvalue().count("DHCP_NOT_CHECKED"), 1)
        self.assertIs(agent._dhcp_checked, False)

    def test_the_message_says_that_it_could_not_look(self):
        io = SteadyIO()
        io.dhcp_offers = lambda: None
        agent = Agent(io, Config(public_info=False, rogue_dhcp=True, rogue_dhcp_every_s=60))
        with contextlib.redirect_stderr(text_io.StringIO()):
            message = agent.step()
        self.assertEqual(message["dhcp_check"], "not_checked")

    def test_the_real_question_says_when_it_could_not_be_asked(self):
        probe = SystemIO()
        probe.interface = lambda: {"mac": "c0:35:32:00:00:10", "ip": CAMERA, "name": "lan"}
        sock = mock.Mock()
        sock.bind.side_effect = PermissionError
        with mock.patch.object(system_io.socket, "socket", return_value=sock):
            self.assertIsNone(probe.dhcp_offers(listen_s=0.01))


class ClockSetBack(unittest.TestCase):
    def test_the_watch_goes_on_when_the_time_of_day_goes_back(self):
        io = SteadyIO()
        agent = Agent(io, Config(public_info=False))
        self.assertIsNotNone(agent.step())
        io.wall.ms -= 3_600_000
        said = []
        for _ in range(12):
            io.steady += 10_000
            io.wall.ms += 10_000
            said.append(agent.step())
        self.assertTrue(all(message is not None for message in said))


if __name__ == "__main__":
    unittest.main()
