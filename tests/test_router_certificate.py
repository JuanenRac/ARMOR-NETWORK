"""The login to the router over https: the certificate seen the first time is the only one accepted afterwards, and it can be turned off. Nothing here touches the network.
Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later."""
import contextlib
import io
import json
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from armor_network import config_file, orders, system_io  # noqa: E402
from armor_network.router_login import RouterLogin  # noqa: E402


class Opener:
    def __init__(self, error):
        self.error = error

    def open(self, request, timeout):
        raise self.error


class RouterCertificate(unittest.TestCase):
    def handlers_of(self, url, pin):
        seen = []

        def build(*handlers):
            seen.extend(handlers)
            return Opener(OSError("stop here"))

        with mock.patch.object(system_io, "build_opener", build):
            system_io._router_http(url, b"{}", {}, None, None, pin=pin)
        return seen

    def test_over_https_the_certificate_is_pinned_and_can_be_turned_off(self):
        handlers = self.handlers_of("https://192.168.1.1:8443/ubus", True)
        self.assertEqual([type(h) for h in handlers], [orders._PinnedHandler])
        self.assertEqual((handlers[0]._connection.pin_ip, handlers[0]._connection.pin_port), ("192.168.1.1", 8443))
        self.assertEqual(handlers[0]._context.verify_mode, ssl.CERT_NONE)
        self.assertEqual(self.handlers_of("https://192.168.1.1/ubus", False), [])
        self.assertEqual(self.handlers_of("http://192.168.1.1/ubus", True), [])

    def test_another_certificate_sends_nothing_and_says_why(self):
        errors = io.StringIO()
        with mock.patch.object(system_io, "build_opener", lambda *handlers: Opener(URLError(orders.PinChanged("ab" * 32)))), contextlib.redirect_stderr(errors):
            self.assertEqual(system_io._router_http("https://192.168.1.1/ubus", b"{}", {}, None, None, pin=True), (0, ""))
        self.assertIn("not the one seen the first time", errors.getvalue())

    def test_the_setting_is_on_unless_the_file_turns_it_off(self):
        self.assertTrue(config_file.FileSettings().router_pin_certificate)
        self.assertTrue(RouterLogin("openwrt", "https://192.168.1.1", "root").pin_certificate)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps({"router_pin_certificate": False}), encoding="utf-8")
            self.assertFalse(config_file.load(path, True).router_pin_certificate)


if __name__ == "__main__":
    unittest.main()
