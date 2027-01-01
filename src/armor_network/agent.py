"""The agent: what to look at, how often, and the message that comes of it.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

`Agent.step()` is called every second or so; it does whatever is due at that moment (the internet check every few seconds, a sweep of the network every minute, the ports of
each device every quarter of an hour, the announcements of the devices every few minutes) and returns the message to publish when there is something new or the time to
repeat has come. It knows the network only through a `NetworkIO` (the real one in `system_io.py`, a scripted one in `sim_io.py`), so all of it is tested without a network.

What it never does: probe an address that is not private, probe a device in the skip list (something fragile that must not be poked), scan ports more than a few hosts at a
time, or change anything on any device. It reads.
"""

from __future__ import annotations

import ipaddress
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, cast

from .findings import risky_port_findings, rogue_dhcp_findings
from .internet import InternetMonitor, ProbeResult
from .inventory import EventLog, Inventory, Observation
from .orders import DEFAULT_PUBLIC_URL, OUTPUT_LIMIT, Order, PublicTracker, target_allowed
from .rogue_dhcp import judge
from .services import PROFILES

#: The version of the network contract this node speaks. It goes in every message, so that the server can tell a node older than itself from a current one.
CONTRACT_VERSION = 1


class NetworkIO(Protocol):
    settle_s: float

    def now_ms(self) -> int: ...
    def monotonic_ms(self) -> int: ...
    def sleep(self, seconds: float) -> None: ...
    def interface(self) -> dict: ...
    def own_name(self) -> str | None: ...
    def all_hosts(self) -> list[str]: ...
    def poke(self, ips: list[str]) -> None: ...
    def arp_table(self) -> dict[str, str]: ...
    def ping_many(self, ips: list[str]) -> dict[str, tuple[float, int | None]]: ...
    def scan_ports(self, ip: str, ports: tuple[int, ...]) -> dict[int, tuple[str | None, str | None]] | None: ...   # None: nothing answered at all, not even with a refusal
    def discover(self) -> dict[str, dict]: ...
    def resolve(self, ip: str) -> str | None: ...
    def probe_gateway(self, gateway: str) -> bool: ...
    def probe_internet(self) -> list[ProbeResult]: ...
    def traffic(self) -> tuple[int, int] | None: ...
    def dhcp_offers(self) -> list[dict] | None: ...   # None: the network could not be asked, which is not the same as nobody answering
    def igd_totals(self, gateway: str) -> tuple[int, int] | None: ...
    def public_info(self, url: str) -> dict | None: ...
    def resolve_name(self, name: str) -> list[str]: ...
    def traceroute(self, ip: str) -> str: ...
    def wake(self, mac: str, broadcast: str) -> str: ...
    def http_look(self, ip: str, port: int) -> dict: ...
    def inspect_web(self, ip: str, port: int | None, user: str | None, password: str | None) -> dict: ...


@dataclass
class Config:
    node_id: str = "network-1"
    profile: str = "quick"                  # the ports to look at: quick or standard
    no_ports: bool = False
    scan_every_s: int = 60
    ports_every_s: int = 900
    discovery_every_s: int = 180
    internet_every_s: int = 5
    publish_every_s: int = 10
    offline_after_s: int = 180
    max_ports_per_step: int = 4
    max_names_per_step: int = 8
    traffic_every_s: int = 5
    public_info: bool = True               # ask a public service for the public address now and then (one https request, nothing about the house)
    public_url: str = DEFAULT_PUBLIC_URL
    public_every_s: int = 600
    dns_name: str = ""                       # the name the house is reached by from outside: checked against the public address each time it is asked for
    skip: set[str] = field(default_factory=set)
    rogue_dhcp: bool = False                 # OPT-IN: one DHCP question on the broadcast address now and then, to find a second DHCP server (nothing is leased)
    rogue_dhcp_every_s: int = 600
    dhcp_allowed: set[str] = field(default_factory=set)   # the DHCP servers that belong (the router is always one)
    router_igd: bool = False                 # OPT-IN: read the traffic counters of the router over UPnP (no login, read only)
    router_login: bool = False               # OPT-IN: ask the router, WITH the login the owner gave, the names of its devices (read only; see router_login.py)
    router_every_s: int = 300
    data_dir: Path | None = None


class Agent:
    _counted_by = ""   # whose counters the base is made of: the router's and this machine's cannot be subtracted from each other

    def __init__(self, io: NetworkIO, config: Config | None = None) -> None:
        self.io = io
        self.config = config or Config()
        directory = self.config.data_dir
        self.log = EventLog()
        self.inventory = Inventory(directory / "inventory.json" if directory else None, offline_after_s=self.config.offline_after_s, log=self.log)
        self.monitor = InternetMonitor(directory / "internet.json" if directory else None, log=self.log)
        self._next = {"internet": 0, "scan": 0, "discovery": 0, "publish": 0, "traffic": 0, "public": 0, "dhcp": 0, "router": 0}
        self._router_names: dict[str, str] = {}   # address -> name, as the router lists them (only when the login is on)
        self._last_rogue: list[dict] = []
        self._dhcp_checked: bool | None = None   # None: never asked; kept for the message
        self._dns_addresses: list[str] | None = None
        self._public = PublicTracker(directory / "public.json" if directory else None)
        self._orders: list[Order] = []
        self._results: list[dict] = []
        self._done_ids: list[str] = []   # the orders already done: the server offers again one whose result it never got, and it is not done twice
        self._announced: dict[str, dict] = {}
        self._ports_at: dict[str, int] = {}
        self._silent: set[str] = set()   # addresses whose last port look got no answer at all
        self._dhcp_unchecked = False
        self._names_tried: dict[str, int] = {}
        self._scan_info: dict | None = None
        self._counters: tuple[int, int, int] | None = None
        self._bps: tuple[int, int] | None = None

    # ---- one turn --------------------------------------------------------------------------------------------------------------------------
    def step(self) -> dict | None:
        """Do what is due now. The message to publish, or None when there is nothing to say yet.
        What is due is counted with the monotonic clock, which never goes back; the time of day only dates what is said."""
        now = self.io.now_ms()
        tick = self.io.monotonic_ms()
        info = self.io.interface()
        events: list[dict] = []
        if self._orders:
            self._do_orders(now, info)
        if tick >= self._next["internet"]:
            gateway = info.get("gateway")
            events += self.monitor.feed(now, self.io.probe_gateway(gateway) if gateway else None, self.io.probe_internet())
            self._next["internet"] = tick + self.config.internet_every_s * 1000
        if self.config.public_info and tick >= self._next["public"]:
            self._public.update(self.io.public_info(self.config.public_url), now)
            if self.config.dns_name:
                self._dns_addresses = self.io.resolve_name(self.config.dns_name)[:8]
            self._next["public"] = tick + self.config.public_every_s * 1000
        if tick >= self._next["discovery"]:
            self._announced.update(self.io.discover())
            self._next["discovery"] = tick + self.config.discovery_every_s * 1000
        if tick >= self._next["scan"]:
            events += self._scan(now, info)
            self._next["scan"] = tick + self.config.scan_every_s * 1000
        events += self._findings(now, info)
        if tick >= self._next["traffic"]:
            self._traffic(tick, info)
            self._next["traffic"] = tick + self.config.traffic_every_s * 1000
        if events or tick >= self._next["publish"]:
            self._next["publish"] = tick + self.config.publish_every_s * 1000
            self.inventory.save(now, force=bool(events))
            return self.build_message(now, info)
        return None

    # ---- the manual orders ---------------------------------------------------------------------------------------------------------------------
    def submit(self, orders: list[Order]) -> None:
        """Orders the server handed out; they are done at the next turn, and their results go out in the next messages."""
        for order in orders[:4]:
            if order.id in self._done_ids or any(queued.id == order.id for queued in self._orders):
                continue
            self._orders.append(order)

    def _do_orders(self, now: int, info: dict) -> None:
        orders, self._orders = self._orders, []
        for order in orders:
            try:
                result = self._execute(order, info)
            except Exception as error:   # noqa: BLE001 - whatever an order does wrong is an answer, not the end of the node
                result = {"ok": False, "output": f"the order failed: {error}"[:200]}
            result.update({"id": order.id, "type": order.type, "finished_ms": self.io.now_ms()})
            if order.device_id:
                result["device_id"] = order.device_id
            if "output" in result:
                result["output"] = str(result["output"])[:OUTPUT_LIMIT]
            self._results.append(result)
            self._done_ids = (self._done_ids + [order.id])[-64:]
        self._results = self._results[-16:]
        self._next["publish"] = 0

    def _execute(self, order: Order, info: dict) -> dict:
        if order.type == "scan_now":
            self._next["scan"] = 0
            return {"ok": True, "output": "a sweep of the network was started"}
        network = cast(ipaddress.IPv4Network, ipaddress.ip_network(info["cidr"], strict=False))
        if order.type == "wake":
            if not order.mac:
                return {"ok": False, "output": "the device has no MAC address"}
            if order.ip and not target_allowed(order.ip, network, set(), info["ip"]):
                return {"ok": False, "output": "that address is not one of this network"}
            return {"ok": True, "output": self.io.wake(order.mac, str(network.broadcast_address))}
        if not target_allowed(order.ip, network, self.config.skip, info["ip"]):
            return {"ok": False, "output": "that address is not on the network this node watches (or it was told to leave it alone)"}
        assert order.ip is not None
        if order.type == "ping":
            answer = self.io.ping_many([order.ip]).get(order.ip)
            if answer is None:
                return {"ok": False, "output": f"{order.ip} did not answer"}
            return {"ok": True, "latency_ms": round(float(answer[0]), 2), "output": f"{order.ip} answered in {answer[0]:.1f} ms" + (f" (TTL {answer[1]})" if answer[1] else "")}
        if order.type == "traceroute":
            return {"ok": True, "output": self.io.traceroute(order.ip)}
        if order.type == "ports":
            found = self.io.scan_ports(order.ip, PROFILES["standard"])
            if found is None:
                return {"ok": False, "output": f"{order.ip} did not answer on any of the {len(PROFILES['standard'])} ports looked at"}
            ports = [{"port": port, "proto": "tcp", **({"service": service[:32]} if service else {}), **({"banner": banner[:80]} if banner else {})}
                     for port, (service, banner) in sorted(found.items())][:64]
            return {"ok": True, "ports": ports, "output": f"{len(ports)} open port(s) of the {len(PROFILES['standard'])} looked at"}
        if order.type == "http":
            return self.io.http_look(order.ip, order.port or 80)
        if order.type == "inspect":
            user, password, note = order.user, order.password, ""
            if order.login_withheld:
                note = "\nthe saved login was not used: it would travel to this node in the clear (use https to the server, or run the node on the server's machine)"
            elif user is not None:
                # The login goes only to the machine it belongs to: the address is answered now by the MAC of the device, and no conflict about it is open.
                seen = self.io.arp_table().get(order.ip)
                if order.mac and not seen:   # the system has not talked to it lately: an echo makes it ask who has that address
                    self.io.ping_many([order.ip])
                    seen = self.io.arp_table().get(order.ip)
                if order.mac and not seen:
                    user, password = None, None
                    note = f"\nthe saved login was not used: nothing says which machine answers at {order.ip}"
                elif order.mac and seen != order.mac:
                    user, password = None, None
                    note = f"\nthe saved login was not used: {order.ip} is answered by {seen}, not by the device it belongs to ({order.mac})"
                elif any(e.get("kind") == "arp_conflict" and e.get("at_ms", 0) >= self.io.now_ms() - 600_000 and order.ip in str(e.get("detail", "")) for e in self.log.events):
                    user, password = None, None
                    note = f"\nthe saved login was not used: two machines claimed {order.ip} a moment ago"
            result = self.io.inspect_web(order.ip, order.port, user, password)
            if note and "output" in result:
                result["output"] = str(result["output"]) + note
            return result
        return {"ok": False, "output": "unknown order"}

    def _scan(self, now: int, info: dict) -> list[dict]:
        started = self.io.now_ms()
        tick = self.io.monotonic_ms()
        hosts = self.io.all_hosts()
        self.io.poke(hosts)
        self.io.sleep(self.io.settle_s)
        arp = self.io.arp_table()
        own_ip, gateway = info["ip"], info.get("gateway")
        skip = self.config.skip
        known_online = {d.ip for d in self.inventory.devices.values() if d.online}
        targets = sorted({*arp, *known_online, *([gateway] if gateway else [])} - {own_ip} - skip)
        pings = self.io.ping_many(targets)
        observations: list[Observation] = []
        for ip in targets:
            if ip not in arp and ip not in pings:
                continue
            latency, ttl = pings.get(ip, (None, None))
            observations.append(Observation(ip=ip, mac=arp.get(ip), latency_ms=latency, ttl=ttl))
        own_name = self.io.own_name()
        observations.append(Observation(ip=own_ip, mac=info.get("mac"), latency_ms=0.0, hostname=own_name))
        names_left, ports_left = self.config.max_names_per_step, self.config.max_ports_per_step
        if self.config.router_login and gateway and tick >= self._next["router"]:
            self._next["router"] = tick + self.config.router_every_s * 1000
            asker = getattr(self.io, "router_names", None)
            listed = asker(gateway) if asker is not None else None
            if listed is not None:
                self._router_names = listed
        for obs in observations:
            note = self._announced.get(obs.ip)
            if note:
                obs.hostname = obs.hostname or note.get("hostname")
                obs.services = list(note.get("services", []))
            if not obs.hostname and self._router_names:
                obs.hostname = self._router_names.get(obs.ip)
            device = self.inventory.find_by_ip(obs.ip)
            if not obs.hostname and not (device and device.hostname) and names_left > 0 and obs.ip != own_ip and tick - self._names_tried.get(obs.ip, -10**15) > 3_600_000:
                names_left -= 1
                self._names_tried[obs.ip] = tick
                obs.hostname = self.io.resolve(obs.ip)
            if self.config.no_ports or obs.ip in skip or ports_left <= 0:
                continue
            never = (device is None or not device.ports_known) and obs.ip not in self._silent
            if never or tick - self._ports_at.get(obs.ip, -10**15) >= self.config.ports_every_s * 1000:
                ports_left -= 1
                self._ports_at[obs.ip] = tick
                found = self.io.scan_ports(obs.ip, PROFILES.get(self.config.profile, PROFILES["quick"]))
                if found is None and obs.latency_ms is not None:
                    found = {}   # it answers the echo, so it is there and none of those ports is open
                if found is None:
                    self._silent.add(obs.ip)   # asleep or filtered: what is known about its ports stays as it was
                else:
                    self._silent.discard(obs.ip)
                obs.ports = found
        events = self.inventory.observe(now, observations, gateway, mark_offline=self.monitor.gateway_ok is not False)
        self.inventory.forget_old(now)
        self._scan_info = {"last_ms": now, "hosts": min(len(hosts), 1024), "duration_ms": max(0, self.io.now_ms() - started)}
        return events

    def _findings(self, now: int, info: dict) -> list[dict]:
        """The risky ports that are open and the DHCP servers that should not be there, each told ONCE as an event while it lasts (a finding that goes and comes back is told again).
        A finding is a statement, never an action: nothing is closed or blocked."""
        rogue: list[dict] = []
        tick = self.io.monotonic_ms()
        if self.config.rogue_dhcp and tick >= self._next["dhcp"]:
            self._next["dhcp"] = tick + self.config.rogue_dhcp_every_s * 1000
            allowed = set(self.config.dhcp_allowed) | ({info["gateway"]} if info.get("gateway") else set())
            offers = self.io.dhcp_offers()
            if offers is None:   # it could not look: what was found before is neither confirmed nor withdrawn
                rogue = list(self._last_rogue)
                if not self._dhcp_unchecked:
                    print("ARMOR_NETWORK=DHCP_NOT_CHECKED the DHCP question could not be asked (the DHCP client port needs permission and may be in use)", file=sys.stderr)
            else:
                rogue = rogue_dhcp_findings(judge(offers, allowed))
            self._dhcp_unchecked = offers is None
            self._dhcp_checked = offers is not None
        elif self.config.rogue_dhcp:
            rogue = [f for f in self._last_rogue]
        self._last_rogue = rogue
        found = risky_port_findings(self.inventory.snapshot()) + rogue
        current = {f["id"] for f in found}
        events: list[dict] = []
        for finding in found:
            if finding["id"] in self.inventory.reported:
                continue
            if finding["kind"] == "risky_port":
                service = finding.get("service") or "port"
                events.append(self.log.add("risky_port", now, device_id=finding["device_id"], port=finding["port"], recommendation=finding["recommendation"], detail=f"{service} ({finding['port']}) is open"))
            else:
                events.append(self.log.add("rogue_dhcp", now, server=finding["server"], recommendation=finding["recommendation"], detail=f"{finding['server']} offers {finding.get('offered') or 'an address'}"))
        # a DHCP finding is only withdrawn by a look that happened: until the first one of this run, what was told before a restart stays told
        if self.config.rogue_dhcp and self._dhcp_checked is not True:
            current |= {item for item in self.inventory.reported if item.startswith("rogue")}
        self.inventory.reported = current
        return events

    def _traffic(self, now: int, info: dict | None = None) -> None:
        counters = None
        gateway = info.get("gateway") if info else None
        if gateway and self.config.router_igd:
            counters = self.io.igd_totals(gateway)
        source = "router"
        if counters is None:
            source = "system"
            counters = self.io.traffic()
        if counters is None:
            self._bps = None   # nothing to read: the last rate is not repeated as if it were still measured
            return
        if source != self._counted_by:
            self._counted_by, self._counters, self._bps = source, None, None
        if self._counters is not None:
            seconds = (now - self._counters[0]) / 1000
            if seconds >= 1 and counters[0] >= self._counters[1] and counters[1] >= self._counters[2]:
                self._bps = (int((counters[0] - self._counters[1]) * 8 / seconds), int((counters[1] - self._counters[2]) * 8 / seconds))
                self._counters = (now, counters[0], counters[1])
            elif seconds >= 1:
                # A counter that went DOWN (a 32-bit counter that wrapped, an interface that restarted): the old base is no use, so the reading becomes the new base and the rate is
                # unknown until the next one. Before, the base was never renewed and the rate stayed frozen at its last value for ever.
                self._bps = None
                self._counters = (now, counters[0], counters[1])
        else:
            self._counters = (now, counters[0], counters[1])

    # ---- the message -----------------------------------------------------------------------------------------------------------------------
    def build_message(self, now: int, info: dict | None = None) -> dict:
        """The state as ARMOR-COMMON's `network` schema has it."""
        info = info or self.io.interface()
        interface: dict = {"name": str(info["name"])[:64] or "lan", "ip": info["ip"], "cidr": info["cidr"]}
        if info.get("gateway"):
            interface["gateway"] = info["gateway"]
        if self._bps is not None:
            interface["rx_bps"], interface["tx_bps"] = self._bps
        message = {"kind": "network", "node_id": self.config.node_id, "contract": CONTRACT_VERSION, "timestamp_ms": now, "interface": interface, "internet": self.monitor.status(now),
                   "devices": self.inventory.snapshot(), "events": list(self.log.events)}
        if self.config.rogue_dhcp and self._dhcp_checked is not None:
            message["dhcp_check"] = "checked" if self._dhcp_checked else "not_checked"
        if self._scan_info is not None:
            message["scan"] = dict(self._scan_info)
        public = self._public.block() if self.config.public_info else None
        if public is not None:
            if self.config.dns_name and self._dns_addresses is not None:
                public["dns"] = {"name": self.config.dns_name, "addresses": list(self._dns_addresses), "matches": public["ip"] in self._dns_addresses}
            message["public"] = public
        # A result goes out in every message for two minutes, so one that is lost on the way is not lost (the server counts a result it reads twice once).
        recent = [r for r in self._results if now - r["finished_ms"] <= 120_000]
        if recent:
            message["results"] = recent[-16:]
        return message
