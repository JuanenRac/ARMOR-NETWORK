# Changelog

All notable changes to this project are documented here.

## [Unreleased]

## [0.2.4] - Network checks and fixes

- The login to the router keeps the certificate shown the first time over https and refuses another one before anything is sent, so a router with a certificate of its own can be used without plain http (`router_pin_certificate`, on by default).
- A saved state file that is not what was written no longer stops the start; losing the inventory is said in the log.
- What was already told about a risky port or a second DHCP server is not told again after a restart.
- A message sent by MQTT is acknowledged by the broker (QoS 1); a port out of range is refused at start, and a password sent without TLS is warned about.
- `ping` is read in every language; reading a slow router stops after 30 seconds, and a router address that stopped answering is looked up again.
- After a failed delivery the next try is at most a minute away.
- The network message says when the second DHCP server could not be looked for (`dhcp_check`).
- README: the network message has 98 conformance vectors, read from the contract.
- A saved login is not sent when nothing says which machine answers at the address: the node sends an echo first, and says so when it still does not know.
- The web check of the internet counts only the empty `204` answer of that page: a router with no line that shows its own notice is now an outage.
- A machine that answers at two addresses no longer raises `ip_changed` at every sweep; a change is told when the address shown stops answering.
- A device that answers neither the echo nor any port keeps what was known about its ports, so falling asleep is not "ports closed" and waking up is not "ports opened".
- A second DHCP server check that could not be made is no longer taken as "no server": what had been found stays and the log says `DHCP_NOT_CHECKED`.
- The watch keeps going when the time of day is set back: what is due is counted with the monotonic clock.
- Documentation and README: what is sent and what leaves the house, MQTT, the router options, the number of vectors and the claim about factory logins (none are tried) now match the program.
- The test counts and figures of the README match what runs now.

## [0.2.3] - Camera certificates and order PIN kept on real installations

### Fixed

- **The certificate of each camera is remembered on a real installation:** it is kept in the data folder of the node (`https-pins.json`), and when it cannot be read or written the login is not sent and the answer says why. A damaged file is left as it is.
- **Sample data:** the tests and examples use invented names and addresses.
- **Sample data:** the demonstration and the examples use invented addresses, hardware addresses and device names, and the demonstration no longer reads the name of the computer it runs on.
- **Screenshots in the README:** pictures of this repository running on made-up sample data, with a caption in each of the eight languages.
- **What has been proven on real hardware:** the manifest says bench evidence: it runs on the CM5 test bench; test counts are no longer typed in the manifest notes.
- The test count in the READMEs matches the tests that run now.

## [0.2.2] - A device no longer listed twice and more tests of the watch

### Added

- **Tests for the last uncovered edges of the watch:** a neighbour line with an address and no hardware address, a DHCP offer that stops without an end marker or names its server with the wrong length, a router and an internet that come back together after a local outage, a saved history that cannot be read, a router that refuses one entry of its list, leases that are not a list, an order of an unknown kind, a page that needs no login or whose refusal is cut short, and the made-up network's own web pages. No behaviour changes.

### Changed

- The name and e-mail of the author are now in the file headers and at the start of the README.

- The generated README files (eight languages) are regenerated from the current sources, so the figures they state (tests, routes) match the code.

- **A device seen first by its address alone is no longer listed twice:** when its hardware address turned out to be one the node already knew from another address, the entry made from the address stayed beside it and was later reported as gone offline. The two are now one, keeping the earlier first sight. Regression test added, with tests of a disk that cannot be read or written.

- **No workflow runs on a timer any more:** the scheduled triggers (and the notice sent to the central dashboard, where there was one) are removed, so GitHub Actions only works on the software of this repository when it changes or when a person starts it.

## [0.2.1] - More tests of the system layer and the command line

- The README says that no measurement record of the run on the test bench is kept, as its manifest does.
- The CI fetches the sibling repositories from the server and the owner it runs on, so it also works on a copy of the ecosystem hosted somewhere else.
- **Tests for the system layer when the network or the router misbehaves:** every failing check of the internet is a result and not an exception, a gateway is alive when it answers a ping or refuses a port, a router that does not answer or has no login gives no totals or names, and the DHCP question is never asked from an address that is not private.
- **Tests for the corners of the command line:** a router login that cannot be had says why and the watch goes on without names, a password is asked at the keyboard only when someone is there, an address to allow that is not an address is refused, a broker that does not take the message is said without stopping the watch, and a missing contract refuses `--validate`. No behaviour changes.

## [0.2.0] - Traffic rate with separate router counters, tougher watch on cut answers

- **The traffic rate no longer mixes two sets of counters:** with `router_igd` on, a router that missed one answer made the counters of this machine be subtracted from those of the router, which put a false spike in the traffic chart; a change of source now starts again from a new base. When no counter can be read the last rate is no longer repeated.
- **The shared tools read the output of processes as UTF-8:** `tools/status_lights.py`, `tools/sync_manifests.py` and `tools/universal_readme_check.py` are the current copies; on Windows a character outside the code page no longer breaks a check.
- **An answer cut in the middle, or that is not HTTP, no longer ends the watch:** a server answer is treated like an unreachable server and sent again, and a device, a router or the public address service that answers garbage counts as no answer.
- **The shared project tool is the current one:** the copy follows the shared repository, which now knows the new solar panel node.
- **The copy of the shared validator is current:** `tools/armor_ci_validate.py` now also checks with `node --check` that the scripts served to a browser parse, in a repository that has them under `panel/` or `public/`.

## [0.1.9] - An optional TLS requirement, no redirects on delivery, simulator evidence and generated file trees

- **The structure generator can write a figure read from the code:** `tools/make_structure.py` resolves `{{fact:NAME|LAST}}` in the descriptions of `docs/structure.json` where the documentation tools are next to the repository, and writes LAST (the figure it had when last written) everywhere else, so a repository still builds on its own.
- **The test counts of the repository structure are read from the code:** the tests, test modules, JSON Schemas and conformance payloads that `docs/structure.json` states are `{{fact:...}}` markers now, so the tree and the picture follow the tests instead of a number typed by hand.
- **The Security and Updates lights of the Project status table follow the evidence ceiling:** they cannot be above what the Hardware row may show for the evidence of the manifest, and Security is never green; the rows that were higher are now orange in the eight READMEs, and `tools/status_lights.py` is the new shared copy.
- **The file tree of the README is drawn from the structure source:** the text tree in the eight READMEs is generated from `docs/structure.json`, the file that also draws the picture, so the two cannot disagree; it states the current count of 334 tests.
- **The Architecture picture rounds its coordinates to two decimals:** the legend positions no longer carry floating-point noise such as 399.9999999999999, so `make_architecture.py --check` gives the same answer on every machine; the shared tool is the one of ARMOR-COMMON.
- **The shared tools of the manifest and the status lights gain an opt-in strict check of the evidence:** `sync_manifests.py` and `status_lights.py` take `--strict-evidence` (off by default; `ARMOR_STRICT_EVIDENCE=1` switches it on for `armor_ci_validate.py`).
- **The manifest says simulator evidence until the record of a test on real hardware is kept:** it said bench with no record, so the Hardware and Integration lights go down to orange in the eight READMEs (a person raises them again with the record).
- **The node can refuse to talk to another machine over plain http:** `--require-tls` (or `ARMOR_NETWORK_REQUIRE_TLS=1`) turns the warning about a server reached over plain `http://` on another machine into an error at start (exit code 2). It is off by default, when only the warning is given; `https://` and a server on this same machine are always accepted. Tests for each case.
- **The delivery to the server no longer follows a redirect:** the token travels in the request, so an answer that sends it to another address ends the delivery with a clear error instead of passing the token on. The server never redirects this route, so nothing changes for a normal installation. A test with a local server that answers 302 and a second server that must not be called.

## [0.1.8] - Router names, findings of the network, safer DHCP question and wider tests

- **The DHCP question only ever ties its socket to a parsed private address:** the address of the interface is parsed before the socket is bound, so an empty or malformed text can never mean every interface of the machine; nothing changes for a normal network, and the question stays off unless `--rogue-dhcp` is given.
- **The router login keeps the password out of every message:** the reason shown when no password could be had is worked out from the settings alone, and the sealed text of `router-seal` is written to the output without passing through `print`. The test stand-in of the router no longer hashes a password and reads the digest header without a backtracking pattern.
- **The names of the devices can be read from the router with a login (TR-064 or OpenWrt), off by default:** `router_login` in the config file (with `router_kind`, `router_user` and, if wanted, `router_url`) or `--router-login`. It reads only the table of devices (the questions are a short list of read-only ones, only to a private address) and uses the names for the devices that have none. The password is never kept in clear text: by default it is not stored at all (it comes from `ARMOR_ROUTER_PASSWORD` or is typed at each start), or, with `router_credential` set to `sealed`, it is kept in the file sealed with the token of the node, made with the new `router-seal` command. The OpenWrt login, which sends the password, needs https unless `router_allow_plain_http` is set; the TR-064 digest login never sends it. Tried only against stand-ins, not on a real router.
- **The checks that are off by default can be set in a file:** `config.json` in the data directory (or the file given with `--config`) holds `rogue_dhcp`, `allow_dhcp`, `router_igd` and `dhcp_interface` (the private address the DHCP question is bound to, the same as `--dhcp-interface`); everything is off when the file says nothing, a broken file stops the start and says which key, and a flag on the command line wins over the file. An example is in `docs/config.example.json`.
- **The DHCP question is no longer bound to every interface of the machine:** `--rogue-dhcp` listens for the offers only on the interface it looks from. On Linux the socket is tied to the device (`SO_BINDTODEVICE`) and listens on the broadcast address alone, since a server answers a client without an address to the broadcast; on other systems it is bound to the address of that interface. `--dhcp-interface IP` chooses the (private) address of this machine to look from; by default it is the address of the interface the default route leaves by. A machine with no private address asks nothing. Tests with a stand-in socket for each way of binding and for the new flag.
- **The findings are wired into the node and its message:** an open risky port becomes a `risky_port` event and a second DHCP server a `rogue_dhcp` event (each told once while it lasts, with a recommendation key, never an action). `--rogue-dhcp` (off by default) sends one DHCP question to the broadcast address every ten minutes through the DHCP client port, never answers an offer, and treats the router and the servers named with `--allow-dhcp` as the ones that belong; without permission to use that port it finds nothing instead of failing. `--router-igd` (off by default) reads the traffic counters of the router over UPnP for the rates in the message, falling back to the system counters.
- **Building blocks for the findings of the network, a second DHCP server and the router's counters, all off by default:** `findings.py` (the open risky ports and the rogue servers as findings with a stable id, a severity and a recommendation key), `rogue_dhcp.py` (the DHCPDISCOVER to send once and the reading of the offers, no address taken, and the judgement of which servers are not allowed) and `igd.py` (the two read-only counters of a UPnP gateway with no login, the address checked to be private and on the host that answered, and the rate between two readings); packets and answers are built and read without a socket. Not yet joined to the message of the node: that needs the finding kinds in the shared contract and their text in the server and Studio.
- **The manual orders and the traffic counters of the system layer are tried on both systems:** the commands asked for a traceroute (traceroute then tracepath on Linux, tracert on Windows, the answer when no tool prints anything), where the traffic is read from (netstat on Windows, the counters of its own interface on Linux, nothing when the file is missing) and that each manual order reaches its function with the arguments as given. Six new tests.
- **The look at a device's web page, the agent's orders and the text parsers are tried on their odd paths:** the connection that checks the certificate before the login is sent (same, new, changed and unreadable certificates), the login that is not sent (Basic over plain HTTP, a certificate that changed, an address that changed hands), refused and broken logins, a file of certificates that cannot be made private, an order that breaks, a ping nobody answers, a counter that went down, and route, NetBIOS and service-type texts that are cut short. The total coverage goes from 96% to 97% (`orders.py` 94% to 99%, `agent.py` 94% to 98%, `parsers.py` 94% to 99%).
- **The usage guide points to the installer:** `docs/USAGE.md` says that on a CM5 bench the unit, the token file and the user of the network monitor are created by `scripts/install_cm5.sh --with-network` of ARMOR-DEVOPS, and keeps the unit for a manual installation.
- **Tests for the edges of what comes from the network:** a DNS message cut short, with a forward or looping pointer, an unknown label type or too many records is refused and each kind of record is read; a sealed login with a good tag over bytes that are not text opens to nothing; the MQTT sender reports a cut connection, a wrong answer and a refused login and wraps a secure connection in TLS 1.2 or later; the delivery to the server stops at a 4xx, tries a 5xx again and reads an answer with no body; a login travels only over https or to this machine; the vendor table and the guess of a device kind keep their edge cases. The floor rises with them.
- **A floor for the test coverage:** the workflow `coverage-floor.yml` runs the Python tests under coverage and fails when the lines or the branches fall below `docs/coverage_threshold.json`. Floor of src/armor_network: lines 95.9, branches 92.9 (measured 96.44 and 93.44). Raising it is a change of that file, made with a figure measured by the workflow.
- **Tests for the discovery of what devices announce:** the reading of mDNS and SSDP answers through a stand-in socket (the services and the host name kept for the address that sent them, answers from outside the private ranges and unreadable ones ignored, a UPnP description fetched only from the address that announced it, a name given by mDNS not replaced).

## [0.1.7] - The launchers find the shared repository through ARMORCOMMONDIR: build, build-test, test and run (.sh and .bat) use the folder named by that variable when it is set and the sibling ARMOR-COMMON folder otherwise, so a checkout... (and 1 more changes)

- **The launchers find the shared repository through `ARMOR_COMMON_DIR`:** `build`, `build-test`, `test` and `run` (`.sh` and `.bat`) use the folder named by that variable when it is set and the sibling `ARMOR-COMMON` folder otherwise, so a checkout with another layout builds without changing a file.
- **The examples of `watch --server-url` point at port 18080:** the server listens on 18080 in every way of running A.R.M.O.R. (the Docker stack used 8080).

## [0.1.6] - Sources that pass the type checker and the type check in the documentation

- **The sources pass the type checker:** the scan guard, the order parser and the vendor tables are annotated so `mypy` (configured in `pyproject.toml`) reports nothing, with tests that fix the behaviour they keep.
- **The documentation covers the type check:** the README (eight languages) says the sources pass `python -m mypy`, lists `test_typing_behaviour.py` and counts 187 tests in 9 modules.

## [0.1.5] - The lights of Project status follow the evidence of the manifest, the universal README in the eight languages and the pictures from shared tools

- **The lights of Project status follow the evidence of the manifest:** the manifest says how far the repository has been shown to work (`evidence`: `host-test`, `simulator`, `bench` or `field`) and the validator fails when a light is above what that evidence and the maturity allow (`tools/status_lights.py`), so a green that never ran on real hardware cannot come back.
- **The README follows the universal layout in the eight languages:** a threat and defence table with the real limits, the commands and the message, the flags with their defaults, the tests by file, troubleshooting, the Architecture picture drawn from `docs/architecture.json` and the Repository Structure drawn from `docs/structure.json`; the figure of conformance vectors of the network messages is now the real one (111).
- **The layout of the README is checked in the CI:** the validator runs the shared `tools/universal_readme_check.py` and fails when the README differs from the universal layout.
- **The pictures of the README come from shared tools:** `tools/make_architecture.py` draws `images/architecture.svg` from `docs/architecture.json` and `tools/make_structure.py` draws the Repository Structure (the text tree and the animated picture) from `docs/structure.json`; both measure every text, and `--check` fails when a picture, its description or the code it points to disagree. They are vendored from ARMOR-COMMON like the shared CI checks.

## [0.1.4] - Every message says which version of the contract the node speaks and the state can also go to an MQTT broker

- **Every message says which version of the contract the node speaks:** the network message carries `contract` (1 today, `CONTRACT_VERSION`), so that the server can tell a node that is older than itself from a current one.

- **The state can also go to an MQTT broker:** `--mqtt-url` (`mqtt://` or `mqtts://`) and `--mqtt-user`, with the password in `ARMOR_NETWORK_MQTT_PASSWORD`, publish every message on `armor/network/<node>/state` (MQTT 3.1.1, QoS 0, a small client of its own, no new dependency). It can be used with the server's route or alone; the manual orders only travel in the answer of the server's route.
- **The name the house is reached by can be checked:** `--dns-name NAME` resolves the dynamic DNS name each time the public address is asked for, and the message carries `public.dns` (the name, the addresses and whether one is the public address), so the server can warn when the address changed and the name did not follow. Off unless given.
- The repository has a security policy, a code of conduct, a contributing guide and a support file.
- The banner follows the animated style of the ecosystem banners, with the name, the kind and the technologies of the project.
- Looking at the web page of a device closes the answer of a refusal once it has been read, and the test of the login that is not sent to a device whose certificate changed no longer leaves one open; the whole suite passes with unclosed resources treated as errors.

## [0.1.3] - A large network is looked at as the /24 of this machine, and a down server is retried less often

- On a network larger than a /22 (an office /16, a home mesh) the node no longer refuses to start: it looks at the /24 its own address is in, and the `internet` command works there. A network named with `--cidr` is still checked as before.
- When the server cannot be reached the node waits longer between tries (10 s, then 20, 40, 80, 160 and at most 5 minutes) and says in the log when the next one is; one success goes back to the normal pace.

## [0.1.2] - A broken saved file, a name that only looks like this machine and a bad address no longer end in a traceback

- A saved public-address file that holds valid JSON that is not an object (a list, a number) no longer stops the watcher at start: it is forgotten like any damaged file.
- A server address that starts with `127.` but is a name (`127.evil.example`) was taken for this machine, so the warning about plain HTTP across the network was skipped for it; only a real loopback address counts now.
- A bad `--server-url` (a login or a path in it) or a bad `--public-info-url` is said as a message with exit code 2 instead of a Python traceback.
- The real system layer, the manual orders and the command line have tests of their own (the probes are replaced, nothing touches a network): 167 tests.

## [0.1.1] - Logins that are never opened in the clear, and a service that keeps up with its network

- **A saved login is not opened over plain HTTP across the network:** the seal is keyed with the token the node sends in clear, so anyone who saw one request could open it. The node now opens a login only when the server is `https://` or on the same machine; otherwise the `inspect` says the login was not used. USAGE explains the node's own token and a hardened unit with its own environment file.
- **The certificate is checked in the same connection that carries the login** (after the handshake, before any header): a certificate that is not the kept one, or that cannot be read, sends nothing. Before, it was read in one connection and the login sent in another, and an unreadable certificate let the login go.
- **The login goes only to the machine it belongs to:** if the address is answered by another MAC than the device's, or two machines claimed it in the last ten minutes, the saved login is not used.
- **Redirects:** the web look at a device (`http`) and the UPnP description are followed only to private addresses; 8883 (MQTT over TLS) is no longer fetched as a web page.
- **The interface is read again every minute** (a renewed lease, a moved cable or a changed router no longer leave the node on the old address until a restart); a moment without a route keeps the last one.
- **The disk:** the internet history and the inventory are written once a minute unless something happened (not every 5 and 10 seconds, which wears a memory card), and a disk that cannot be written no longer stops the program. A damaged inventory is kept aside as `inventory.json.corrupt-<time>`.
- **The first three sweeps only learn** (the first one often sees only part of the network, and the rest came out as new devices).
- A default route without a gateway (`default dev wwan0`) is accepted, and with several the lowest metric wins; `--node-id` is validated (the server refused every message of a bad one); makers are matched by whole words ("zte" is no longer "Aztech") and generic city names no longer make a device an IoT thing; `tools/fetch_oui.py` does not overwrite the table with an incomplete download.
- The documents say what is true (89 to 93 tests, no MQTT client, the node's own token, who writes the unit). Tests: 93 (4 new: the plain-HTTP rule, the MAC and conflict rule, routes, whole-word makers; the certificate test follows the new check).

## [0.1.0] - The login goes only to the device it was first sent to

- When a device is looked at over HTTPS with a login, the certificate it shows is kept the first time (trust on first use) in a private file (`~/.armor-network/https-pins.json`, or the path in `ARMOR_NETWORK_PINS`).
- If the certificate of that address later is another one (another device, or someone in the path pretending to be it), the login is not sent and the result says so; removing the line from the file accepts the new certificate.
- Tests cover the store (new, same, changed, damaged file) and that the login reaches only the device first seen.

## [0.0.9] - The login of an inspection arrives sealed

- The node opens the login of an inspection order with its own token (`auth_sealed`); one that does not open, or a message for another node, leaves the order without a login.
- A test checks the format against a vector produced by the server.

## [0.0.8] - Basic authentication only over HTTPS, and an agent that does not repeat finished orders

- The agent sends Basic credentials only over HTTPS unless a flag allows plain HTTP, and the command line warns when the address is not local.
- An order that already finished is not run again after the agent restarts.
- Tests cover both.

## [0.0.7] - Sturdier agent, inventory and orders

- Hardening of the agent, the inventory, the system access and the orders, with tests.

## [0.0.6] - Look at a device's web login

- **`inspect` order:** with the login the person gave for that one order, the node opens the device's web administration (Basic or Digest), says whether it asks for a login, whether the login is accepted, whether it is a factory login that should be changed, and what the page says about the device (server, title, model, firmware, serial number). One login, tried once; nothing is changed on the device, and the password never appears in any output, log or printout.
- Tests for the order, the parsing and the simulated device.
- Documentation: the seven READMEs describe the orders on request, and the message and safety documents describe `inspect`.
- **The calls that were too slow cannot pile up:** at most 32 of them are left running at once (a name server that never answers no longer accumulates threads), and the count falls as they end.
- **Tests for the real system layer** (`tests/test_system_io.py`): a quick call, one that fails, one that is too slow and counted until it ends, the cap, and the tools that are missing, too slow or print.

## [0.0.5] - The public address, and orders from Studio

- **The public address of the connection** (`public` in the message): every ten minutes the node asks a public service (`https://ipinfo.io/json` by default, `--public-info-url` to change it, `--no-public-info` to stop) and reports the address, the provider and the city, and when the address was seen to change. The answer is reduced to a real address and short plain texts; it is the one request this program makes that leaves the house, and nothing about the house is in it.
- **Manual orders** (`results` in the message): an operator can ask from Studio for a sweep right now, a ping, a traceroute, a wake-up packet, a look at the ports of a device or at its web page. The orders arrive in the answer to the node's own message (the node never listens), at most four at a time, and each is checked before anything is done: one of six kinds, an address that is private, on the network the node watches, not its own and not one it was told to skip; a wake-up goes to the broadcast of that network only; nothing runs through a shell; an order that does not pass is answered with the reason. Results go out in every message for two minutes.
- 13 new tests (66 in all); `docs/SAFETY.md`, `docs/MESSAGES.md`, `docs/USAGE.md` and the seven READMEs say what leaves the house and what comes in.

## [0.0.4] - A healthy line no longer looks slow

- The latency of the line is what a ping, a connection and a DNS answer take. The web-page probe (a TLS handshake, a redirect, the other end's own load) is often a few hundred ms on a perfectly good line and was counted in the median, which made a healthy connection look degraded (32 'slow or lossy' alarms in three days on a line that was fine). It is still checked for being reachable, just not timed as the line.

## [0.0.3] - Running it for good, as a systemd service

- `docs/USAGE.md` now shows a working systemd unit and the one limit that matters in it: a sweep runs up to 32 `ping` workers, each starting a `ping` process of its own, plus 12 port workers, so a unit with a small `TasksMax` (32 is common) dies at the first sweep with `can't start new thread`; 256 is enough. Found for real the first time it was installed on the CM5.
- The MAC of the interface is read from `/sys/class/net/<interface>/address` with the file closed again (it was left to the garbage collector, a `ResourceWarning` in every test run on Linux).

## [0.0.2]

- A GitHub Actions CI baseline (`.github/workflows/ci.yml`): validates the manifest, the version, CHANGELOG.md's heading, the seven README translations' structure and its own local Markdown links, then runs this project's real build/test through `tools/armor_project_tool.py build-test .` (vendored from ARMOR-COMMON, alongside `tools/armor_ci_validate.py` and `tools/_armor_readme_parity.py`, which do the manifest/docs checking).

## [0.0.1] - The local network, watched

- **A program that looks at the network it is on** (Python 3.11, standard library only): the devices (the system's neighbour table filled by a poke of every address, an echo to each device found, a TCP look at 17 or 44 ports twelve at a time, and what devices announce about themselves by mDNS, UPnP and NetBIOS), the maker of each from the IEEE register of 40,250 blocks (`tools/fetch_oui.py` refreshes it), a guess of what it is (kind and system) and when it was first and last seen.
- **The inventory and what changes:** a device that appears (the first scan of a new inventory only learns), goes quiet or returns, changes its address, a port that opens or closes, and two machines answering for one address (the router's above all). Events keep ids that never repeat, across restarts. While the router does not answer nobody is called offline.
- **The internet check:** an echo to the router, a TCP connection, two DNS questions to chosen resolvers and a web page every few seconds; a state (`up`, `degraded`, `down` for the provider's side, `lan_down` for this side), latency and loss, and the outages, dated from their first failed round, kept between runs, with the totals of the last 24 hours.
- **The guard:** it refuses any address that is not private and any range larger than a /22; `--skip` keeps it from touching what is fragile; a slow name lookup is left behind. Nothing is sent to a device that is not an echo, a connection to a port, a multicast question or a name request.
- **The message `armor/network/{node}/state`** of ARMOR-COMMON 0.2.5, checked against the shared vectors; `scan` prints the network, `watch` tells ARMOR-SERVER (over HTTP with the ingest token), `demo` plays a made-up house without touching any network, `oui` says who made a card.
- 53 tests: the parsers against real samples (`ipconfig`, `route print`, `arp -a` in Spanish and English, `ping` in several languages, `netstat`, `/proc`), the DNS reader against hostile messages, the guard, the inventory and its events, the internet state machine, the whole agent against a scripted house (every message accepted by ARMOR-COMMON), the publisher against a stand-in server and the command line.
- **Not yet:** the router's counters (traffic per device), packet capture, controlling anything, and weeks on a real network.
