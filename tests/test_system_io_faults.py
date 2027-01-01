# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""The system layer of the network watcher when the network or the router does not behave: every check of the internet that fails is a result that says it failed (never an exception), a
router that does not answer or has no login gives nothing, and the DHCP question is never asked from an address that is not private. The system is replaced by stand-ins: nothing here
sends a packet."""
import http.client
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from armor_network import router_login, rogue_dhcp, system_io  # noqa: E402
from armor_network.system_io import SystemIO  # noqa: E402


class BrokenSocket:
    """A datagram socket whose every use fails like a network that is down."""

    def __init__(self, *_args, **_kwargs) -> None:
        self.closed = False

    def settimeout(self, _value) -> None:
        pass

    def sendto(self, *_args) -> None:
        raise OSError("network is unreachable")

    def close(self) -> None:
        self.closed = True


class InternetProbeFaults(unittest.TestCase):
    def results(self) -> dict[str, object]:
        return {result.target: result for result in SystemIO().probe_internet(timeout=0.01)}

    def test_every_probe_that_fails_is_a_result_and_not_an_exception(self) -> None:
        with mock.patch.object(socket, "create_connection", side_effect=OSError("down")), mock.patch.object(socket, "socket", BrokenSocket), \
                mock.patch.object(system_io, "urlopen", side_effect=URLError("down")):
            results = SystemIO().probe_internet(timeout=0.01)
        self.assertEqual([result.ok for result in results], [False, False, False, False])
        self.assertEqual([result.kind for result in results], ["tcp", "dns", "dns", "http"])
        self.assertTrue(all(result.latency_ms is None for result in results))

    def test_a_dns_answer_that_is_not_a_dns_message_is_a_failed_probe(self) -> None:
        class Garbage(BrokenSocket):
            def sendto(self, *_args) -> None:
                pass

            def recvfrom(self, _size):
                return b"\x00\x01", ("1.1.1.1", 53)

        with mock.patch.object(socket, "create_connection", side_effect=OSError("down")), mock.patch.object(socket, "socket", Garbage), \
                mock.patch.object(system_io, "urlopen", side_effect=http.client.IncompleteRead(b"")):
            results = SystemIO().probe_internet(timeout=0.01)
        self.assertEqual([result.ok for result in results], [False, False, False, False])

    def test_a_page_that_answers_with_another_status_is_a_failed_probe(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.status = 503
        with mock.patch.object(socket, "create_connection", side_effect=OSError("down")), mock.patch.object(socket, "socket", BrokenSocket), \
                mock.patch.object(system_io, "urlopen", return_value=response):
            web = SystemIO().probe_internet(timeout=0.01)[3]
        self.assertFalse(web.ok)
        self.assertIsNone(web.latency_ms)

    def test_a_page_that_answers_204_is_a_good_probe_with_a_latency(self) -> None:
        response = mock.MagicMock()
        response.__enter__.return_value.status = 204
        response.__enter__.return_value.geturl.return_value = "http://connectivitycheck.gstatic.com/generate_204"
        with mock.patch.object(socket, "create_connection", side_effect=OSError("down")), mock.patch.object(socket, "socket", BrokenSocket), \
                mock.patch.object(system_io, "urlopen", return_value=response):
            web = SystemIO().probe_internet(timeout=0.01)[3]
        self.assertTrue(web.ok)
        self.assertIsNotNone(web.latency_ms)


class GatewayFaults(unittest.TestCase):
    def test_a_gateway_that_answers_the_ping_is_reachable_without_opening_a_port(self) -> None:
        with mock.patch.object(SystemIO, "ping_many", return_value={"192.168.50.1": (1.0, 64)}), mock.patch.object(socket, "create_connection", side_effect=AssertionError("no port")):
            self.assertTrue(SystemIO().probe_gateway("192.168.50.1"))

    def test_a_gateway_that_refuses_a_port_is_alive(self) -> None:
        with mock.patch.object(SystemIO, "ping_many", return_value={}), mock.patch.object(socket, "create_connection", side_effect=ConnectionRefusedError()):
            self.assertTrue(SystemIO().probe_gateway("192.168.50.1"))

    def test_a_gateway_that_answers_nothing_anywhere_is_down(self) -> None:
        with mock.patch.object(SystemIO, "ping_many", return_value={}), mock.patch.object(socket, "create_connection", side_effect=OSError("timed out")) as attempt:
            self.assertFalse(SystemIO().probe_gateway("192.168.50.1"))
        self.assertEqual(attempt.call_count, 3, "ports 80, 443 and 53 are tried before giving up")

    def test_a_gateway_that_opens_a_later_port_is_alive(self) -> None:
        opened = mock.MagicMock()
        with mock.patch.object(SystemIO, "ping_many", return_value={}), mock.patch.object(socket, "create_connection", side_effect=[OSError("x"), opened]):
            self.assertTrue(SystemIO().probe_gateway("192.168.50.1"))
        opened.close.assert_called_once()


class RouterTrafficFaults(unittest.TestCase):
    def io_with_location(self, gateway: str = "192.168.50.1") -> SystemIO:
        io = SystemIO()
        io._locations[gateway] = f"http://{gateway}:5000/desc.xml"
        return io

    def test_a_router_that_did_not_announce_itself_gives_no_totals(self) -> None:
        self.assertIsNone(SystemIO().igd_totals("192.168.50.1"))

    def test_an_address_that_is_not_private_is_never_asked(self) -> None:
        io = self.io_with_location("8.8.8.8")
        with mock.patch.object(system_io, "_open", side_effect=AssertionError("must not be asked")):
            self.assertIsNone(io.igd_totals("8.8.8.8"))

    def test_a_description_that_cannot_be_read_gives_nothing(self) -> None:
        for error in (OSError("refused"), URLError("down"), ValueError("bad url"), http.client.BadStatusLine("x")):
            with self.subTest(error=type(error).__name__), mock.patch.object(system_io, "_open", side_effect=error):
                self.assertIsNone(self.io_with_location().igd_totals("192.168.50.1"))

    def test_a_description_without_a_traffic_service_gives_nothing(self) -> None:
        opened = mock.MagicMock()
        opened.__enter__.return_value.read.return_value = b"<root></root>"
        with mock.patch.object(system_io, "_open", return_value=opened):
            self.assertIsNone(self.io_with_location().igd_totals("192.168.50.1"))

    def test_a_control_request_that_fails_gives_nothing_and_is_not_raised(self) -> None:
        opened = mock.MagicMock()
        opened.__enter__.return_value.read.return_value = b"<root/>"

        def totals(url, ask):
            return ask(url, b"<body/>", {"SOAPAction": "x"})

        for error in (OSError("reset"), URLError("down"), ValueError("bad"), http.client.RemoteDisconnected("closed")):
            with self.subTest(error=type(error).__name__), mock.patch.object(system_io, "_open", return_value=opened), \
                    mock.patch.object(system_io.igd, "control_url", return_value="http://192.168.50.1:5000/ctl"), mock.patch.object(system_io.igd, "read_totals", side_effect=totals), \
                    mock.patch.object(system_io, "urlopen", side_effect=error):
                self.assertIsNone(self.io_with_location().igd_totals("192.168.50.1"))

    def test_the_answer_of_the_router_is_handed_on_as_text(self) -> None:
        opened = mock.MagicMock()
        opened.__enter__.return_value.read.return_value = b"<root/>"
        answer = mock.MagicMock()
        answer.__enter__.return_value.read.return_value = "café".encode()

        def totals(url, ask):
            return ask(url, b"<body/>", {})

        with mock.patch.object(system_io, "_open", return_value=opened), mock.patch.object(system_io.igd, "control_url", return_value="http://192.168.50.1:5000/ctl"), \
                mock.patch.object(system_io.igd, "read_totals", side_effect=totals), mock.patch.object(system_io, "urlopen", return_value=answer):
            self.assertEqual(self.io_with_location().igd_totals("192.168.50.1"), "café")


class RouterNameFaults(unittest.TestCase):
    def test_without_a_login_there_are_no_names(self) -> None:
        self.assertIsNone(SystemIO().router_names("192.168.50.1"))

    def test_with_a_login_a_public_address_is_never_asked(self) -> None:
        login = router_login.RouterLogin("fritz", "", "admin", "x", False)
        with mock.patch.object(router_login, "read_names", side_effect=AssertionError("must not be asked")):
            self.assertIsNone(SystemIO(router=login).router_names("8.8.8.8"))

    def test_a_login_without_an_address_gets_the_default_one_for_its_kind(self) -> None:
        login = router_login.RouterLogin("fritz", "", "admin", "x", False)
        seen = []
        with mock.patch.object(router_login, "read_names", side_effect=lambda used, _http: seen.append(used) or {"192.168.50.9": "tv"}):
            self.assertEqual(SystemIO(router=login).router_names("192.168.50.1"), {"192.168.50.9": "tv"})
        self.assertEqual(seen[0].url, router_login.default_url("fritz", "192.168.50.1"))
        self.assertEqual((seen[0].user, seen[0].allow_plain_http), ("admin", False))

    def test_a_login_with_an_address_keeps_it(self) -> None:
        login = router_login.RouterLogin("fritz", "http://192.168.50.1:49000/", "admin", "x", True)
        seen = []
        with mock.patch.object(router_login, "read_names", side_effect=lambda used, _http: seen.append(used) or None):
            self.assertIsNone(SystemIO(router=login).router_names("192.168.50.1"))
        self.assertEqual(seen[0].url, "http://192.168.50.1:49000/")


class DhcpQuestionFaults(unittest.TestCase):
    def offers(self, info: dict, dhcp_local: str | None = None) -> list[dict]:
        io = SystemIO(dhcp_local=dhcp_local)
        with mock.patch.object(SystemIO, "interface", return_value=info), mock.patch.object(socket, "socket", side_effect=AssertionError("no socket may be opened")):
            return io.dhcp_offers(listen_s=0.01)

    def test_an_interface_without_a_mac_asks_nothing(self) -> None:
        for mac in ("", None, "not a mac", "aa:bb"):
            with self.subTest(mac=mac):
                self.assertIsNone(self.offers({"mac": mac, "ip": "192.168.50.50", "name": "eth0"}))

    def test_an_address_that_is_not_private_asks_nothing(self) -> None:
        self.assertIsNone(self.offers({"mac": "aa:bb:cc:00:00:01", "ip": "8.8.8.8", "name": "eth0"}))
        self.assertIsNone(self.offers({"mac": "aa:bb:cc:00:00:01", "ip": "192.168.50.50", "name": "eth0"}, dhcp_local="1.1.1.1"))
        self.assertIsNone(self.offers({"mac": "aa:bb:cc:00:00:01", "ip": "", "name": "eth0"}))

    def test_a_discover_that_cannot_be_built_asks_nothing(self) -> None:
        with mock.patch.object(rogue_dhcp, "build_discover", side_effect=ValueError("bad mac")):
            self.assertIsNone(self.offers({"mac": "aa:bb:cc:00:00:01", "ip": "192.168.50.50", "name": "eth0"}))

    def test_a_port_that_cannot_be_bound_is_not_a_look_and_the_socket_is_closed(self) -> None:
        class Refusing:
            closed = False

            def __init__(self, *_a, **_k) -> None:
                pass

            def setsockopt(self, *_a) -> None:
                pass

            def settimeout(self, _v) -> None:
                pass

            def bind(self, _address) -> None:
                raise PermissionError("port 68 needs permission")

            def close(self) -> None:
                Refusing.closed = True

        io = SystemIO()
        with mock.patch.object(SystemIO, "interface", return_value={"mac": "aa:bb:cc:00:00:01", "ip": "192.168.50.50", "name": "eth0"}), mock.patch.object(socket, "socket", Refusing):
            self.assertIsNone(io.dhcp_offers(listen_s=0.01))
        self.assertTrue(Refusing.closed)

    def test_offers_from_a_server_outside_the_private_ranges_are_dropped(self) -> None:
        class Answering:
            def __init__(self, *_a, **_k) -> None:
                self.sent = False

            def setsockopt(self, *_a) -> None:
                pass

            def settimeout(self, _v) -> None:
                pass

            def bind(self, _address) -> None:
                pass

            def sendto(self, *_a) -> None:
                pass

            def recvfrom(self, _size):
                return b"offer", ("1.2.3.4", 67)

            def close(self) -> None:
                pass

        public = {"server": "1.2.3.4"}
        private = {"server": "192.168.50.1"}
        parsed = iter([public, None, private, private, private, private, private, private, private, private])
        io = SystemIO()
        with mock.patch.object(SystemIO, "interface", return_value={"mac": "aa:bb:cc:00:00:01", "ip": "192.168.50.50", "name": "eth0"}), mock.patch.object(socket, "socket", Answering), \
                mock.patch.object(rogue_dhcp, "parse_offer", side_effect=lambda *_a: next(parsed, None)):
            found = io.dhcp_offers(listen_s=0.05)
        self.assertTrue(found)
        self.assertTrue(all(offer["server"] == "192.168.50.1" for offer in found))
        self.assertLessEqual(len(found), rogue_dhcp.MAX_OFFERS)


if __name__ == "__main__":
    unittest.main()
