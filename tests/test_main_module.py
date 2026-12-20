# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
"""`python -m armor_network` hands the command line to the same function as the installed command and exits with what it returns."""
import runpy
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from armor_network import cli  # noqa: E402


class MainModule(unittest.TestCase):
    def test_the_module_exits_with_the_code_of_the_command_line(self) -> None:
        for code in (0, 2):
            with self.subTest(code=code), mock.patch.object(cli, "main", return_value=code), self.assertRaises(SystemExit) as caught:
                runpy.run_module("armor_network", run_name="__main__")
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
