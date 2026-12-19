"""Which simulator the Makefile uses, when it is told one from outside.

Runs `make -n boot` on a copy of the Makefile, with scripts/simulator.py replaced by a stand-in that only prints a
name. No simulator is touched. `make -n` prints the command with the simulator filled in.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

IOS = Path(__file__).resolve().parents[1]

STAND_IN = (
    "import os\n"
    "print('stand-in:' + (os.environ.get('MARCEL_SIMULATOR') or 'Marcel Dev').replace(' ', '_'))\n"
)


def used_simulator(*make_arguments: str, env: dict[str, str] | None = None) -> str:
    """The simulator name `make -n boot` would put in its command, using the stand-in."""
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(IOS / "Makefile", folder)
        os.mkdir(os.path.join(folder, "scripts"))
        Path(folder, "scripts", "simulator.py").write_text(STAND_IN)
        # MAKEFLAGS carries a SIM given on the command line of an outer make into this one: it must go too.
        drop = ("SIM", "MARCEL_SIMULATOR", "MAKEFLAGS", "MFLAGS")
        clean = {name: value for name, value in os.environ.items() if name not in drop}
        result = subprocess.run(
            ["make", "-n", "-C", folder, "boot", *make_arguments],
            env={**clean, **(env or {})},
            capture_output=True,
            text=True,
            check=True,
        )
    line = next(line for line in result.stdout.splitlines() if "udid=" in line)
    return line.split("udid=", 1)[1].split(" ", 1)[0].strip('"')


class WhichSimulator(unittest.TestCase):
    def test_a_simulator_exported_in_the_shell_is_used(self):
        self.assertEqual(used_simulator(env={"SIM": "from-shell"}), "from-shell")

    def test_a_simulator_given_on_the_command_line_is_used(self):
        self.assertEqual(used_simulator("SIM=from-command-line"), "from-command-line")

    def test_a_name_given_in_the_shell_is_used(self):
        self.assertEqual(used_simulator(env={"MARCEL_SIMULATOR": "Marcel App Test"}), "stand-in:Marcel_App_Test")

    def test_with_nothing_given_the_everyday_simulator_is_used(self):
        self.assertEqual(used_simulator(), "stand-in:Marcel_Dev")


if __name__ == "__main__":
    unittest.main()
