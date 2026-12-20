# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""The corners of the command line that the main tests do not reach: a router login that cannot be had says why, a password asked at the keyboard only when someone is there,
an address to allow that is not an address, a broker that does not take the message, and the contract that is not installed."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from armor_network import cli, config_file  # noqa: E402
from armor_network.mqtt_out import MqttError  # noqa: E402
from armor_network.sim_io import SimIO  # noqa: E402


def run_cli(*argv, env=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), mock.patch.dict(os.environ, env or {}), mock.patch.object(cli.time, "sleep"):
        os.environ.pop("ARMOR_INGEST_TOKEN", None)
        os.environ.pop("ARMOR_NETWORK_MQTT_PASSWORD", None)
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class ValidatorTests(unittest.TestCase):
    def test_without_the_contract_installed_there_is_no_validator(self):
        with mock.patch.dict(sys.modules, {"armor_common": None}):
            self.assertIsNone(cli._validator())

    def test_validate_without_the_contract_is_refused_before_anything_runs(self):
        with mock.patch.object(cli, "_validator", return_value=None), tempfile.TemporaryDirectory() as folder:
            code, _out, err = run_cli("demo", "--validate", "--data-dir", folder)
        self.assertEqual(code, 2)
        self.assertIn("--validate needs ARMOR-COMMON", err)


class SummaryTests(unittest.TestCase):
    def test_the_last_events_are_listed_with_their_detail(self):
        message = SimIO(tick_ms=2000)
        agent = cli.Agent(message, cli.Config(node_id="n-1", no_ports=True))
        found = None
        for _ in range(40):
            found = agent.step()
            if found is not None:
                break
        self.assertIsNotNone(found)
        found["events"] = [{"id": 7, "kind": "device_new", "detail": "a new device"}]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli._print_summary(found)
        self.assertIn("event    7 device_new      a new device", out.getvalue())


class PasswordTests(unittest.TestCase):
    def test_nobody_at_the_keyboard_is_no_password(self):
        with mock.patch.object(cli.sys, "stdin", None):
            self.assertEqual(cli._ask_password(), "")
        silent = mock.Mock()
        silent.isatty.return_value = False
        with mock.patch.object(cli.sys, "stdin", silent):
            self.assertEqual(cli._ask_password(), "")

    def test_someone_at_the_keyboard_is_asked_without_echo(self):
        typed = mock.Mock()
        typed.isatty.return_value = True
        with mock.patch.object(cli.sys, "stdin", typed), mock.patch("getpass.getpass", return_value="secret") as ask:
            self.assertEqual(cli._ask_password(), "secret")
        ask.assert_called_once_with("Router password: ")


class RouterSettingsTests(unittest.TestCase):
    def test_no_user_means_no_login_and_says_why(self):
        settings = config_file.FileSettings()
        self.assertIsNone(cli._router_from_settings(settings, ""))
        self.assertEqual(cli._router_login_problem(settings, False), "router_user is not set in the config file")

    def test_a_user_whose_password_cannot_be_had_gives_no_login_and_the_reason(self):
        settings = config_file.FileSettings(router_user="admin", router_url="https://router.local", router_credential="sealed")
        self.assertIsNone(cli._router_from_settings(settings, ""))
        self.assertIn("router_credential_sealed is empty", cli._router_login_problem(settings, False))
        settings.router_credential_sealed = "abc"
        self.assertIn("opens only with this node's token", cli._router_login_problem(settings, False))
        self.assertIn("does not open", cli._router_login_problem(settings, True))
        asked = config_file.FileSettings(router_user="admin", router_url="https://router.local")
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(cli, "_ask_password", return_value=""):
            self.assertIsNone(cli._router_from_settings(asked, ""))
        self.assertIn("router password is not stored", cli._router_login_problem(asked, False))

    def test_a_watch_asked_to_log_in_without_a_way_to_do_it_says_so_and_goes_on_without_names(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cli, "SystemIO", side_effect=lambda **kw: SimIO(tick_ms=2000)) as system, mock.patch.object(cli, "_run_loop", return_value=0):
            code, _out, err = run_cli("watch", "--router-login", "--data-dir", folder, "--no-public-info")
        self.assertEqual(code, 0)
        self.assertIn("router login: router_user is not set in the config file; the names are not asked of the router", err)
        self.assertNotIn("router", system.call_args.kwargs)

    def test_an_address_to_allow_that_is_not_an_address_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            code, _out, err = run_cli("watch", "--allow-dhcp", "not-an-address", "--data-dir", folder, "--no-public-info")
        self.assertEqual(code, 2)
        self.assertIn("--allow-dhcp 'not-an-address' is not an address", err)

    def test_a_config_file_that_is_wrong_is_a_message_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            bad = Path(folder) / "network.json"
            bad.write_text('{"nope": 1}', encoding="utf-8")
            code, _out, err = run_cli("watch", "--config", str(bad), "--data-dir", folder)
        self.assertEqual(code, 2)
        self.assertIn("config:", err)


class BrokerTests(unittest.TestCase):
    def test_a_broker_that_does_not_take_the_message_is_said_and_the_watch_goes_on(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cli, "mqtt_publish", side_effect=MqttError("refused")) as publish:
            code, out, err = run_cli("demo", "--count", "2", "--mqtt-url", "mqtt://127.0.0.1:1883", "--data-dir", folder, "--no-public-info")
        self.assertEqual(code, 0)
        self.assertEqual(publish.call_count, 2)
        self.assertEqual(err.count("ARMOR_NETWORK=MQTT_UNDELIVERED refused"), 2)
        self.assertEqual(out, "", "with a broker the message is not also printed")

    def test_a_good_broker_gets_the_message_on_the_topic_of_the_node(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cli, "mqtt_publish") as publish:
            code, _out, _err = run_cli("demo", "--count", "1", "--mqtt-url", "mqtt://127.0.0.1:1883", "--node-id", "net-9", "--data-dir", folder, "--no-public-info")
        self.assertEqual(code, 0)
        self.assertEqual(publish.call_args.args[1], "armor/network/net-9/state")
        self.assertEqual(json.loads(publish.call_args.args[2])["node_id"], "net-9")

    def test_a_node_name_the_topic_cannot_hold_is_refused_with_a_broker(self):
        code, _out, err = run_cli("demo", "--count", "1", "--mqtt-url", "mqtt://127.0.0.1:1883", "--node-id", "Bad Name")
        self.assertEqual(code, 2)
        self.assertIn("--node-id", err)


if __name__ == "__main__":
    unittest.main()
