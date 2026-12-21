"""Which simulator the Makefile uses, when it is told one from outside, and that the tests refuse to run without one.

Runs `make` on a copy of the Makefile, with scripts/simulator.py replaced by a stand-in that only prints a name and
leaves a mark that it was asked. No simulator is touched.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

IOS = Path(__file__).resolve().parents[1]

STAND_IN = (
    "import os\n"
    "open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'called'), 'w').close()\n"
    "print('stand-in:' + (os.environ.get('MARCEL_SIMULATOR') or 'Marcel Dev').replace(' ', '_'))\n"
)


@contextmanager
def copy_of_the_makefile():
    """A folder with a copy of the Makefile and the stand-in in place of scripts/simulator.py."""
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(IOS / "Makefile", folder)
        shutil.copytree(IOS / "Tools", os.path.join(folder, "Tools"))
        os.mkdir(os.path.join(folder, "scripts"))
        Path(folder, "scripts", "simulator.py").write_text(STAND_IN)
        yield folder


def environment(env: dict[str, str] | None) -> dict[str, str]:
    """The environment without any simulator choice, plus what the test adds."""
    # MAKEFLAGS carries a SIM given on the command line of an outer make into this one: it must go too.
    drop = ("SIM", "MARCEL_SIMULATOR", "MAKEFLAGS", "MFLAGS")
    clean = {name: value for name, value in os.environ.items() if name not in drop}
    return {**clean, **(env or {})}


def used_simulator(*make_arguments: str, target: str = "boot", env: dict[str, str] | None = None) -> str:
    """The simulator name `make -n <target>` would put in its command, using the stand-in."""
    with copy_of_the_makefile() as folder:
        result = subprocess.run(
            ["make", "-n", "-C", folder, target, *make_arguments],
            env=environment(env),
            capture_output=True,
            text=True,
            check=True,
        )
    line = next(line for line in result.stdout.splitlines() if "udid=" in line)
    return line.split("udid=", 1)[1].split(" ", 1)[0].strip('"')


def command_lines(*make_arguments: str, target: str, env: dict[str, str] | None = None) -> str:
    """What `make -n <target>` would run, as text."""
    with copy_of_the_makefile() as folder:
        result = subprocess.run(
            ["make", "-n", "-C", folder, target, *make_arguments],
            env=environment(env),
            capture_output=True,
            text=True,
            check=True,
        )
    return result.stdout


def refused(target: str, *make_arguments: str, env: dict[str, str] | None = None) -> tuple[int, str, bool]:
    """Runs `make <target>` for real, with nothing chosen. Returns the exit code, the output, and whether the
    stand-in was asked for a simulator (it must not be)."""
    with copy_of_the_makefile() as folder:
        result = subprocess.run(
            ["make", "-C", folder, target, *make_arguments],
            env=environment(env),
            capture_output=True,
            text=True,
        )
        asked = os.path.exists(os.path.join(folder, "scripts", "called"))
    return result.returncode, result.stdout + result.stderr, asked


class WhichSimulator(unittest.TestCase):
    def test_a_simulator_exported_in_the_shell_is_used(self):
        self.assertEqual(used_simulator(env={"SIM": "from-shell"}), "from-shell")

    def test_a_simulator_given_on_the_command_line_is_used(self):
        self.assertEqual(used_simulator("SIM=from-command-line"), "from-command-line")

    def test_a_name_given_in_the_shell_is_used(self):
        self.assertEqual(used_simulator(env={"MARCEL_SIMULATOR": "Marcel App Test"}), "stand-in:Marcel_App_Test")

    def test_a_name_given_on_the_command_line_is_used(self):
        self.assertEqual(used_simulator("MARCEL_SIMULATOR=Marcel Test"), "stand-in:Marcel_Test")

    def test_run_with_nothing_given_still_uses_the_everyday_simulator(self):
        self.assertEqual(used_simulator(target="run"), "stand-in:Marcel_Dev")


class TestsNeedAChoice(unittest.TestCase):
    def assert_refused(self, target: str):
        code, output, asked = refused(target)
        self.assertNotEqual(code, 0, f"make {target} should stop")
        self.assertIn("No simulator chosen", output)
        self.assertIn("SIM=", output)
        self.assertFalse(asked, f"make {target} must not ask for a simulator")

    def test_make_test_stops_with_nothing_chosen(self):
        self.assert_refused("test")

    def test_one_package_test_stops_with_nothing_chosen(self):
        self.assert_refused("test-MarcelCore")

    def test_boot_stops_with_nothing_chosen(self):
        self.assert_refused("boot")

    def test_check_stops_before_it_builds_anything(self):
        self.assert_refused("check")

    def test_a_simulator_chosen_in_the_shell_lets_the_tests_run(self):
        out = command_lines(target="test-MarcelCore", env={"SIM": "from-shell"})
        self.assertIn("simctl spawn from-shell", out)

    def test_a_name_chosen_in_the_shell_lets_the_tests_run(self):
        out = command_lines(target="test-MarcelCore", env={"MARCEL_SIMULATOR": "Marcel App Test"})
        self.assertIn("simctl spawn stand-in:Marcel_App_Test", out)

    def test_a_simulator_chosen_on_the_command_line_lets_the_tests_run(self):
        out = command_lines("SIM=from-command-line", target="test-MarcelCore")
        self.assertIn("simctl spawn from-command-line", out)

    def test_a_name_chosen_on_the_command_line_lets_the_tests_run(self):
        out = command_lines("MARCEL_SIMULATOR=Marcel Test", target="test-MarcelCore")
        self.assertIn("simctl spawn stand-in:Marcel_Test", out)


if __name__ == "__main__":
    unittest.main()
