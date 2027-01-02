# Safety: what this program sends, and what it will not

A program that looks at a network is only welcome if what it sends is small, boring and on the owner's own network. This document says what ARMOR-NETWORK does about that, and where the rule is enforced.

## The rule that decides what may be probed

`ipnet.check_scan_range` is the one place. It refuses, for a scan, any network that is not entirely inside 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16, any range of more than 1,024 addresses (a /22) and any prefix longer than /30. Every function of `system_io.py` that talks to a device (`scan_ports`, `ping_many`, `resolve`, `poke`) refuses an address that is not private (`is_private_address`), whatever it was asked. When the network of the interface is larger than a /22 (an office /16), the default is the /24 the machine's own address is in; a network named with `--cidr` is never reduced, only checked. The tests check that a public address gets no probe and no port scan, and that `armor-network scan --cidr 8.8.8.0/24` exits with a refusal.

What leaves the private range is the internet check, four probes every few seconds (a TCP connection to `1.1.1.1:443`, one DNS question to `1.1.1.1` and one to `8.8.8.8`, and one web request to `connectivitycheck.gstatic.com`), and the public-address look-up described below.

## What is sent to a device, complete

An ICMP echo; a one-byte UDP datagram to port 9 (so the system resolves the address); a TCP connection to a list of ports (17, or 44), each closed as soon as what it says is read (at most a few hundred bytes; for a web port, a minimal `GET /`); the multicast questions of mDNS and SSDP and one request to the description a UPnP device publishes (a page of at most 16 kB, only from the address that announced it); a NetBIOS name request; a reverse DNS lookup. That is all a sweep sends: no password, no login, no exploit, no fuzzing, no attempt to change anything on a device.

Three things are added only when the owner turns them on: one DHCP question on the broadcast address every ten minutes (`--rogue-dhcp`), a read of the traffic counters of the router over UPnP with no login (`--router-igd`), and a login to the router, with the user and password the owner gave, that only reads the names of its devices (`--router-login`). Over https that login keeps the certificate the router shows the first time and sends nothing to another one (`router_pin_certificate`, on by default). A login to a device happens only in an `inspect` order, described below.

## What leaves the house, and what comes in

Besides the four probes of the internet check, one request leaves the house: every ten minutes the node asks a public service for the public address (by default `https://ipinfo.io/json`, an https address you can change with `--public-info-url`), and nothing about the house is in it. `--no-public-info` stops it. What is asked of a device on request (a ping, a traceroute, a wake-up packet, a look at the ports, one `GET /` of a web page, or the same look at its administration page with a login the operator kept for that device) is exactly what a person at the keyboard could do, and it only happens when an operator asks from Studio: the order arrives in the **answer** to the node's own message (the node never listens), it is one of seven kinds, and its address must be private, on the network the node watches, not the node's own and not one it was told to skip (`--skip`); a wake-up goes to the broadcast address of that network and nowhere else. Nothing is run through a shell, and an order that does not pass is answered with the reason instead of being done. An `inspect` sends its login only when the system's neighbour table says that the machine answering at that address is the one the login belongs to (an echo is sent first when the table does not know it; if it still does not, the login is not used and the answer says so). It tries that one login, once (Basic or Digest), changes nothing on the device, never goes through a list of passwords to guess one, and only says whether the login was accepted, whether it is a factory login that should be changed, and what the page says about the device (server, title, model, firmware, serial number). The server keeps those logins encrypted and hands one over only inside the answer to the node that must use it.

## Being gentle

* Twelve connections at a time at most, to one device; at most four devices have their ports looked at in one turn, a new one at once and the others every quarter of an hour.
* `--skip ADDRESS` (repeatable) keeps a device out of every probe, for a piece of equipment that must not be poked.
* A name lookup that takes too long is left behind (`bounded`): the system's lookup ignores timeouts, and one of them took sixteen seconds for a phone that did not answer.
* The program is quiet on the network between turns: a sweep every minute, the internet every five seconds.

## What it keeps

The inventory (`inventory.json`) and the outages (`internet.json`) in `--data-dir`, written atomically; they hold MAC addresses, addresses and names of the devices of the house. They are as private as the network, and the server keeps its own copy of the names an administrator gives. The MAC of a device is not a secret (anyone on the network sees it), but it identifies devices, so keep the folder off shared places.

## What a finding is and is not

Everything the program reports is a finding about the network: the kind of a device, its system and its maker are guesses; an address or a MAC can be lied about by whoever owns the device (an `arp_conflict` is a reason to look, not a verdict); a device that does not appear may be asleep. The server raises alarms from these findings and says so.
