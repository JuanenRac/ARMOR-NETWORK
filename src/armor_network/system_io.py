"""The real network: what the agent asks of the machine and of the devices on the network it is plugged into.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

Everything the program sends is listed here, and none of it is an attack: an ICMP echo and a TCP connection to a handful of ports of the devices of the private network it
watches, a UDP datagram to the discard port to make the system resolve their addresses, the multicast questions of mDNS and SSDP, a NetBIOS name request, and, for the internet
check, a TCP connection, two DNS questions and one web request to well-known public addresses. It never sends a password and never tries a login by itself (only an `inspect` order from an administrator carries one, in orders.py, and the opt-in login to the router of
router_login.py, off by default and read only), never leaves the private
range for anything but that check (`check_scan_range`), and reads at most a few hundred bytes of what answers.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import functools
import http.client
import ipaddress
import os
import socket
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPDigestAuthHandler, HTTPPasswordMgrWithDefaultRealm, Request, build_opener, urlopen

from . import dnswire, igd, parsers, rogue_dhcp, router_login
from .internet import ProbeResult
from .ipnet import MAX_HOSTS, check_scan_range, hosts_of, is_private_address, network_of
from .neighbors import in_network, parse_arp_windows, parse_ip_neigh, parse_proc_net_arp
from .oui import normalize_mac
from .orders import PinChanged, PinUnavailable, _open, fetch_public_info, http_look, inspect_web, pinned_handler, resolve_dns_name, send_magic_packet
from .services import clean_banner, parse_http, service_name

INTERFACE_REFRESH_S = 60.0   # the address, network and router of this machine are read again this often: a lease renewed or a cable moved must not stay wrong for ever

WINDOWS = sys.platform.startswith("win")
DHCP_BROADCAST = "255.255.255.255"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HTTP_PORTS = {80, 8000, 8008, 8080, 8081, 3000, 5000, 9000, 18080, 18081}
TALKING_PORTS = {21, 22, 23, 25, 110, 143, 993, 1883}       # services that say something first


# The calls that were too slow and whose threads are still running: there are never more than this many at once, so that a name server that does not answer cannot pile threads up.
_MAX_STUCK = 32
_stuck: set[threading.Thread] = set()
_stuck_lock = threading.Lock()


def stuck_calls() -> int:
    """How many calls that took too long are still running."""
    with _stuck_lock:
        for thread in [t for t in _stuck if not t.is_alive()]:
            _stuck.discard(thread)
        return len(_stuck)


def bounded(function, timeout: float):
    """The result of `function()`, or None when it takes longer than `timeout` seconds. The system's name lookups ignore socket timeouts (one for a phone that does not answer
    took sixteen seconds), so the call is made in a thread that is left behind when it is too slow; the thread never keeps the program from ending."""
    box: list = []

    def work() -> None:
        try:
            box.append(function())
        except (OSError, UnicodeError):
            box.append(None)
    if stuck_calls() >= _MAX_STUCK:
        return None   # too many calls are already stuck: this one is not made (the answer would be "too slow" anyway)
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(timeout)
    if box:
        return box[0]
    with _stuck_lock:
        _stuck.add(thread)
    return None


def run(command: list[str], timeout: float = 6.0) -> str:
    """The text a tool printed, in the system's own encoding; empty when it is not there or takes too long."""
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, creationflags=NO_WINDOW if WINDOWS else 0)   # noqa: S603 - fixed argument lists, never a shell
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("oem" if WINDOWS else "utf-8", "replace")


def _router_http(url: str, body: bytes, headers: dict[str, str], user: str | None, password: str | None, pin: bool = False) -> tuple[int, str]:
    """One POST to the router; (0, "") when it does not answer. With a user the login is HTTP digest (TR-064), which does not send the password. Answers are cut at 64 KiB."""
    handlers: list = []
    if user is not None and password is not None:
        manager = HTTPPasswordMgrWithDefaultRealm()
        manager.add_password(None, url, user, password)
        handlers.append(HTTPDigestAuthHandler(manager))
    address = urlparse(url)
    if pin and address.scheme == "https" and address.hostname:
        handlers.append(pinned_handler(address.hostname, address.port or 443))
    opener = build_opener(*handlers)
    try:
        with opener.open(Request(url, data=body, headers=headers, method="POST"), timeout=3.0) as response:   # noqa: S310 - a private address, checked by read_names
            return int(response.status), response.read(65536).decode("utf-8", "replace")
    except HTTPError as error:
        return int(error.code), ""
    except URLError as error:
        if isinstance(error, (PinChanged, PinUnavailable)) or isinstance(error.reason, (PinChanged, PinUnavailable)):
            print(f"router login: {getattr(error.reason, 'reason', error.reason)}; nothing was sent (a new router: take its line out of https-pins.json)", file=sys.stderr)
        return 0, ""
    except (OSError, ValueError, http.client.HTTPException):
        return 0, ""


class SystemIO:
    """The `NetworkIO` of the real machine (see agent.py)."""

    settle_s = 1.5      # how long the system gets to learn the neighbours after they were poked

    def __init__(self, cidr: str | None = None, interface_ip: str | None = None, dhcp_local: str | None = None, router: router_login.RouterLogin | None = None) -> None:
        self._router = router                  # the login to the router (opt-in); None: the names are not asked of it
        self._cidr_override = cidr
        self._interface_ip = interface_ip
        self._dhcp_local = dhcp_local          # the address of this machine the DHCP question is bound to (default: the one of the interface the default route leaves by)
        self._info: dict | None = None
        self._info_at = 0.0
        self._locations: dict[str, str] = {}   # the UPnP description each device announced (the router's is where its counters are asked)

    # ---- the clock and the interface ---------------------------------------------------------------------------------------------------------
    def now_ms(self) -> int:
        return int(time.time() * 1000)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def own_name(self) -> str | None:
        try:
            return socket.gethostname()
        except OSError:
            return None

    def interface(self) -> dict:
        """{"name", "ip", "cidr", "gateway", "mac"}: the interface the default route leaves by. The network is the one of its address and mask unless it was given."""
        if self._info is not None and time.monotonic() - self._info_at < INTERFACE_REFRESH_S:
            return self._info
        try:
            return self._read_interface()
        except RuntimeError:
            if self._info is not None:     # a moment without a route (a renewal of the lease) does not make the node forget where it is
                return self._info
            raise

    def _read_interface(self) -> dict:
        if self._cidr_override:
            check_scan_range(self._cidr_override)   # a target outside the private ranges is refused first, whatever the state of this machine's routes
        gateway = ip = None
        name = "lan"
        mac = None
        mask_cidr = None
        if WINDOWS:
            found = parsers.parse_route_windows(run(["route", "print", "-4"]))
            if found:
                gateway, ip = found
            for adapter in parsers.parse_ipconfig(run(["ipconfig", "/all"])):
                if ip in adapter.ips:
                    name, mac = adapter.name, adapter.mac
                    if ip in adapter.masks:
                        mask_cidr = network_of(ip, adapter.masks[ip])
        else:
            route = parsers.parse_ip_route(run(["ip", "route", "show", "default"]))
            if route:
                gateway, device = route
                for iface, address in parsers.parse_ip_addr(run(["ip", "-o", "-4", "addr", "show"])):
                    if iface == device:
                        ip, name = address.split("/")[0], iface
                        mask_cidr = str(ipaddress.ip_interface(address).network)
                        try:
                            with open(f"/sys/class/net/{iface}/address", encoding="ascii") as address_file:
                                mac = normalize_mac(address_file.read().strip())
                        except OSError:
                            mac = None
        if self._interface_ip:
            ip = self._interface_ip
        if not ip:
            raise RuntimeError("no default route: this machine is not on a network")
        cidr = self._cidr_override or mask_cidr or network_of(ip, "255.255.255.0")
        if not self._cidr_override and ipaddress.ip_network(cidr, strict=False).num_addresses > MAX_HOSTS:
            cidr = network_of(ip, "255.255.255.0")      # a network larger than a /22 (an office /16): look only at the /24 this machine is in
        check_scan_range(cidr)
        self._info = {"name": name, "ip": ip, "cidr": cidr, "gateway": gateway, "mac": mac}
        self._info_at = time.monotonic()
        return self._info

    # ---- who is there ----------------------------------------------------------------------------------------------------------------------------
    def poke(self, ips: list[str]) -> None:
        """A one-byte datagram to the discard port of every address: nobody answers it, and the system asks who has each address, which is what fills its neighbour table."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setblocking(False)
            for ip in ips:
                if not is_private_address(ip):
                    continue
                try:
                    sock.sendto(b"\x00", (ip, 9))
                except (BlockingIOError, OSError):
                    pass
        finally:
            sock.close()

    def arp_table(self) -> dict[str, str]:
        cidr = self.interface()["cidr"]
        if WINDOWS:
            table = parse_arp_windows(run(["arp", "-a"]))
        else:
            try:
                with open("/proc/net/arp", encoding="ascii") as handle:
                    table = parse_proc_net_arp(handle.read())
            except OSError:
                table = parse_ip_neigh(run(["ip", "neigh"]))
        return in_network(table, cidr)

    def ping_many(self, ips: list[str], timeout_ms: int = 800, workers: int = 32) -> dict[str, tuple[float, int | None]]:
        """The devices that answered an echo: ip -> (milliseconds, TTL)."""
        def one(ip: str):
            command = ["ping", "-n", "1", "-w", str(timeout_ms), ip] if WINDOWS else ["ping", "-c", "1", "-W", str(max(1, timeout_ms // 1000)), ip]
            return ip, parsers.parse_ping(run(command, timeout=timeout_ms / 1000 + 3))
        found = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for ip, reply in pool.map(one, [ip for ip in ips if is_private_address(ip)]):
                if reply is not None:
                    found[ip] = reply
        return found

    # ---- what each one offers ----------------------------------------------------------------------------------------------------------------
    def scan_ports(self, ip: str, ports: tuple[int, ...], timeout: float = 0.6) -> dict[int, tuple[str | None, str | None]] | None:
        """The open TCP ports of one device with the service each is known for and what it says. Twelve connections at a time at most, and only to a private address.
        None when no port was open and none was refused either: a device that says nothing has not said that its ports are closed."""
        if not is_private_address(ip):
            return {}

        def probe(port: int):
            try:
                with socket.create_connection((ip, port), timeout=timeout) as sock:
                    return port, True, self._banner(sock, ip, port)
            except ConnectionRefusedError:
                return port, False, None
            except OSError:
                return None
        found: dict[int, tuple[str | None, str | None]] = {}
        answered = False
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            for result in pool.map(probe, ports):
                if result is not None:
                    port, is_open, banner = result
                    answered = True
                    if is_open:
                        found[port] = (service_name(port), banner)
        return found if answered or not ports else None

    @staticmethod
    def _banner(sock: socket.socket, ip: str, port: int) -> str | None:
        sock.settimeout(0.5)
        try:
            if port in HTTP_PORTS:
                sock.sendall(f"GET / HTTP/1.0\r\nHost: {ip}\r\nUser-Agent: armor-network\r\nConnection: close\r\n\r\n".encode("ascii"))
                return parse_http(sock.recv(2048))
            if port in TALKING_PORTS:
                return clean_banner(sock.recv(256))
        except OSError:
            return None
        return None

    def discover(self, listen_s: float = 2.5) -> dict[str, dict]:
        """What devices announce about themselves: {ip: {"hostname", "services"}} from mDNS and SSDP (the multicast questions, and what comes back)."""
        found: dict[str, dict] = {}

        def entry(ip: str) -> dict:
            return found.setdefault(ip, {"hostname": None, "services": []})
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.3)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            try:
                sock.sendto(dnswire.build_query("_services._dns-sd._udp.local", dnswire.TYPE_PTR, query_id=0, recursion=False), ("224.0.0.251", 5353))
                search = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: ssdp:all\r\n\r\n").encode("ascii")
                sock.sendto(search, ("239.255.255.250", 1900))
            except OSError:
                return found
            locations: dict[str, str] = {}
            end = time.monotonic() + listen_s
            while time.monotonic() < end:
                try:
                    data, (ip, port) = sock.recvfrom(4096)
                except (socket.timeout, OSError):
                    continue
                if not is_private_address(ip):
                    continue
                if port == 5353:
                    try:
                        message = dnswire.parse_message(data)
                    except ValueError:
                        continue
                    for answer in message["answers"]:
                        if answer["type"] == dnswire.TYPE_PTR and isinstance(answer["data"], str):
                            service = answer["data"].removesuffix(".local")
                            if service and service not in entry(ip)["services"]:
                                entry(ip)["services"].append(service[:48])
                        elif answer["type"] == dnswire.TYPE_A and answer["data"] == ip and answer["name"].endswith(".local"):
                            entry(ip)["hostname"] = answer["name"][:-len(".local")][:63]
                elif port == 1900:
                    headers = parsers.parse_ssdp_response(data)
                    ssdp_name = parsers.ssdp_service(headers.get("ST", ""))
                    if ssdp_name and ssdp_name not in entry(ip)["services"]:
                        entry(ip)["services"].append(ssdp_name)
                    if headers.get("LOCATION", "").startswith(f"http://{ip}:"):
                        locations.setdefault(ip, headers["LOCATION"])
                        self._locations.setdefault(ip, headers["LOCATION"])
        finally:
            sock.close()
        for ip, location in list(locations.items())[:20]:      # the description of a UPnP device names it (a TV says "Living room TV")
            try:
                with _open(location, None, None, None, 1.5) as response:   # a redirect is followed only to another private address
                    info = parsers.upnp_device_info(response.read(16384).decode("utf-8", "replace"))
            except (OSError, URLError, ValueError, http.client.HTTPException):
                continue
            if info.get("friendlyName") and not entry(ip)["hostname"]:
                entry(ip)["hostname"] = info["friendlyName"][:63]
        return found

    def resolve(self, ip: str) -> str | None:
        """A name for an address: the system's reverse DNS (the router often knows the names of what it lent an address to), then NetBIOS."""
        if not is_private_address(ip):
            return None
        found = bounded(lambda: socket.gethostbyaddr(ip)[0], 1.5)
        if found and found != ip:
            return found.split(".")[0][:63]
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.6)
            sock.sendto(parsers.nbstat_query(), (ip, 137))
            data, source = sock.recvfrom(1024)
            return parsers.parse_nbstat(data) if source[0] == ip else None
        except OSError:
            return None
        finally:
            sock.close()

    # ---- the router and the internet -----------------------------------------------------------------------------------------------------------
    def probe_gateway(self, gateway: str) -> bool:
        """Does the router answer: an echo, or else a TCP connection that either succeeds or is refused (a refusal comes from the router itself, so it is there)."""
        if ping := self.ping_many([gateway], timeout_ms=1000, workers=1):
            return bool(ping)
        for port in (80, 443, 53):
            try:
                socket.create_connection((gateway, port), timeout=0.8).close()
                return True
            except ConnectionRefusedError:
                return True
            except OSError:
                continue
        return False

    def probe_internet(self, timeout: float = 2.0) -> list[ProbeResult]:
        """One round of the internet check, the probes in parallel: a TCP connection to 1.1.1.1:443, a DNS question to 1.1.1.1 and another to 8.8.8.8, and the 204 page."""
        def tcp():
            start = time.perf_counter()
            try:
                socket.create_connection(("1.1.1.1", 443), timeout=timeout).close()
                return ProbeResult("1.1.1.1:443", "tcp", True, (time.perf_counter() - start) * 1000)
            except OSError:
                return ProbeResult("1.1.1.1:443", "tcp", False)

        def dns(server: str, name: str):
            start = time.perf_counter()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.settimeout(timeout)
                query = dnswire.build_query(name)
                sock.sendto(query, (server, 53))
                data, _ = sock.recvfrom(1500)
                message = dnswire.parse_message(data)
                ok = message["id"] == 0x4152 and dnswire.rcode(message) == 0 and any(a["type"] == dnswire.TYPE_A for a in message["answers"])
                return ProbeResult(server, "dns", ok, (time.perf_counter() - start) * 1000 if ok else None)
            except (OSError, ValueError):
                return ProbeResult(server, "dns", False)
            finally:
                sock.close()

        def web():
            start = time.perf_counter()
            try:
                url = "http://connectivitycheck.gstatic.com/generate_204"
                request = Request(url, headers={"User-Agent": "armor-network"})
                with urlopen(request, timeout=timeout + 1) as response:  # noqa: S310 - a fixed address
                    # Only the empty answer of that very page counts: a router with no line often shows its own notice (a 200, or a redirect to it) to every request.
                    ok = response.status == 204 and response.geturl() == url
                return ProbeResult("connectivitycheck.gstatic.com", "http", ok, (time.perf_counter() - start) * 1000 if ok else None)
            except (OSError, URLError, ValueError, http.client.HTTPException):
                return ProbeResult("connectivitycheck.gstatic.com", "http", False)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(tcp), pool.submit(dns, "1.1.1.1", "cloudflare.com"), pool.submit(dns, "8.8.8.8", "google.com"), pool.submit(web)]
            return [job.result() for job in jobs]

    # ---- the manual orders ---------------------------------------------------------------------------------------------------------------------
    def public_info(self, url: str) -> dict | None:
        return fetch_public_info(url)

    def resolve_name(self, name: str) -> list[str]:
        return resolve_dns_name(name)

    def traceroute(self, ip: str) -> str:
        """The route to a device of the network, as the system's own tool prints it (a fixed argument list, never a shell), trimmed."""
        if WINDOWS:
            command = ["tracert", "-d", "-h", "12", "-w", "600", ip]
        else:
            command = ["traceroute", "-n", "-m", "12", "-w", "1", ip]
        text = run(command, timeout=40)
        if not text.strip() and not WINDOWS:
            text = run(["tracepath", "-n", "-m", "12", ip], timeout=40)
        return text.strip() or "this machine has no traceroute tool (on Linux: apt install traceroute)"

    def wake(self, mac: str, broadcast: str) -> str:
        send_magic_packet(mac, broadcast)
        return f"a wake-up packet for {mac} was broadcast on {broadcast}"

    def http_look(self, ip: str, port: int) -> dict:
        return http_look(ip, port)

    def inspect_web(self, ip: str, port: int | None, user: str | None, password: str | None) -> dict:
        return inspect_web(ip, port, user, password)

    # ---- how much goes through -------------------------------------------------------------------------------------------------------------------
    def dhcp_offers(self, listen_s: float = 4.0) -> list[dict] | None:
        """One DHCPDISCOVER on the broadcast address and the offers that come back. It binds the DHCP client port, which needs permission on most systems (and is taken while a DHCP
        client runs): when it cannot, the answer is None (not looked), never an error; an empty list means it asked and nobody offered. The offers are never answered with a request, so no
        address is leased."""
        info = self.interface()
        mac = normalize_mac(str(info.get("mac") or ""))
        if not mac:
            return None
        local = self._dhcp_local or str(info.get("ip") or "")
        if not is_private_address(local):
            return None
        try:
            local = str(ipaddress.ip_address(local))   # the address the socket is tied to is always a parsed private address, never an empty text (which would mean every interface)
        except ValueError:
            return None
        xid = int.from_bytes(os.urandom(4), "big")
        try:
            packet = rogue_dhcp.build_discover(bytes.fromhex(mac.replace(":", "")), xid)
        except ValueError:
            return None
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        offers: list[dict] = []
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(0.5)
            # Never the wildcard address: the socket is tied to one interface. A DHCP server answers a client that owns no address to the broadcast address, so on Linux the
            # socket listens on the broadcast address alone and is bound to the device (SO_BINDTODEVICE, a best effort that needs no more than the permission for port 68);
            # elsewhere it is bound to the address of the chosen interface, which also receives the broadcasts of its own network.
            device = str(info.get("name") or "")
            if hasattr(socket, "SO_BINDTODEVICE") and device and not WINDOWS:
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, device.encode("ascii") + b"\0")
                except OSError:
                    pass
                sock.bind((DHCP_BROADCAST, rogue_dhcp.CLIENT_PORT))
            else:
                sock.bind((local, rogue_dhcp.CLIENT_PORT))
            sock.sendto(packet, (DHCP_BROADCAST, rogue_dhcp.SERVER_PORT))
            end = time.monotonic() + listen_s
            while time.monotonic() < end and len(offers) < rogue_dhcp.MAX_OFFERS:
                try:
                    data, _ = sock.recvfrom(2048)
                except socket.timeout:
                    continue
                offer = rogue_dhcp.parse_offer(data, xid)
                if offer is not None and is_private_address(offer["server"]):
                    offers.append(offer)
        except OSError:
            return offers or None
        finally:
            sock.close()
        return offers

    def igd_totals(self, gateway: str) -> tuple[int, int] | None:
        """(received, sent) bytes the router has carried, asked of it as a UPnP Internet Gateway Device (no login). None when it has no such service or does not answer."""
        location = self._locations.get(gateway)
        if not location or not is_private_address(gateway):
            return None
        try:
            with _open(location, None, None, None, 1.5) as response:
                description = response.read(65536).decode("utf-8", "replace")
        except (OSError, URLError, ValueError, http.client.HTTPException):
            self._locations.pop(gateway, None)   # the router may announce another address next time
            return None
        url = igd.control_url(description, location)
        if url is None:
            return None

        def ask(target: str, body: bytes, headers: dict[str, str]) -> str | None:
            try:
                with urlopen(Request(target, data=body, headers=headers, method="POST"), timeout=2.0) as response:   # noqa: S310 - a private http address, checked by control_url
                    return response.read(16384).decode("utf-8", "replace")
            except (OSError, URLError, ValueError, http.client.HTTPException):
                return None
        return igd.read_totals(url, ask)

    def router_names(self, gateway: str) -> dict[str, str] | None:
        """{address: name} of the devices the router lists, asked WITH the login the owner gave (TR-064 or OpenWrt); None when none was given or the router does not answer."""
        login = self._router
        if login is None or not is_private_address(gateway):
            return None
        if not login.url:
            login = dataclasses.replace(login, url=router_login.default_url(login.kind, gateway))
        pin = login.pin_certificate and login.url.startswith("https://")
        return router_login.read_names(login, functools.partial(_router_http, pin=True) if pin else _router_http)

    def traffic(self) -> tuple[int, int] | None:
        """(received, sent) bytes counted by the system: this interface's on Linux, the sum of the interfaces on Windows (`netstat -e`)."""
        if WINDOWS:
            return parsers.parse_netstat_e(run(["netstat", "-e"]))
        try:
            with open("/proc/net/dev", encoding="ascii") as handle:
                return parsers.parse_proc_net_dev(handle.read(), self.interface()["name"])
        except OSError:
            return None

    def all_hosts(self) -> list[str]:
        return hosts_of(self.interface()["cidr"])

    def monotonic_ms(self) -> int:
        return int(time.monotonic() * 1000)
