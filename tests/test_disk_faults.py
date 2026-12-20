# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""A disk that fails and a device that shows its hardware address late: the node goes on, says nothing it does not know and writes over nothing it could not read."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from armor_network import config_file  # noqa: E402
from armor_network.internet import InternetMonitor  # noqa: E402
from armor_network.inventory import Inventory, Observation  # noqa: E402

MAC = "a4:5e:60:11:22:33"


class DiskFaultTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_a_settings_file_that_cannot_be_read_is_said_not_taken_as_the_defaults(self):
        with self.assertRaisesRegex(config_file.ConfigFileError, "cannot be read"):
            config_file.load(self.folder, required=False)   # a folder where the file should be

    def test_an_inventory_and_a_history_that_cannot_be_written_say_so_and_leave_nothing_half_written(self):
        inventory = Inventory(self.folder / "inventory.json")
        inventory.observe(1_000, [Observation("192.168.1.5", MAC)])
        monitor = InternetMonitor(self.folder / "internet.json")
        with mock.patch("os.replace", side_effect=OSError("the card is read-only")):
            self.assertFalse(inventory.save())
            self.assertFalse(monitor.save())
        self.assertFalse((self.folder / "inventory.json").exists())
        self.assertFalse((self.folder / "internet.json").exists())
        self.assertTrue(inventory.save())
        self.assertTrue(monitor.save())

    def test_a_damaged_inventory_that_cannot_be_set_aside_starts_again_without_a_crash(self):
        path = self.folder / "inventory.json"
        path.write_text("{", encoding="utf-8")
        with mock.patch.object(Path, "replace", side_effect=OSError("busy")):
            inventory = Inventory(path)
        self.assertEqual((inventory.devices, inventory.baseline_done), ({}, False))
        self.assertEqual(path.read_text(encoding="utf-8"), "{")


class LateAddressTests(unittest.TestCase):
    def test_a_device_known_by_its_address_keeps_its_history_when_it_shows_its_mac(self):
        inventory = Inventory()
        inventory.observe(1_000, [Observation("192.168.1.5")])
        inventory.observe(2_000, [Observation("192.168.1.5", MAC)])
        self.assertEqual(list(inventory.devices), [MAC])
        self.assertEqual(inventory.devices[MAC].first_seen_ms, 1_000)

    def test_a_mac_already_known_takes_the_address_and_the_older_first_sight(self):
        inventory = Inventory(baseline_rounds=1)
        inventory.observe(1_000, [Observation("192.168.1.9")])
        inventory.observe(2_000, [Observation("192.168.1.5", MAC)])
        events = inventory.observe(3_000, [Observation("192.168.1.9", MAC)])
        self.assertEqual(list(inventory.devices), [MAC])
        self.assertEqual((inventory.devices[MAC].ip, inventory.devices[MAC].first_seen_ms), ("192.168.1.9", 1_000))
        self.assertIn("ip_changed", [event["kind"] for event in events])
        json.dumps(inventory.snapshot())


if __name__ == "__main__":
    unittest.main()
