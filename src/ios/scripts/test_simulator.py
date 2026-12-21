"""Which simulator simulator.py prints: the one named in MARCEL_SIMULATOR, else "Marcel Dev"; a name that does not
exist is refused, and nothing is created for it.

simctl is replaced by a fake, so no simulator is touched.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import unittest
from unittest import mock

import simulator

DEVICES = {"devices": {"iOS 27.0": [{"name": "Marcel Dev", "udid": "DEV-UDID"}, {"name": "Marcel Test", "udid": "TEST-UDID"}]}}
RUNTIMES = {
    "runtimes": [
        {
            "identifier": "com.apple.CoreSimulator.SimRuntime.iOS-27-0",
            "name": "iOS 27.0",
            "supportedDeviceTypes": [{"name": "iPhone 17", "identifier": "iphone17", "productFamily": "iPhone"}],
        }
    ]
}


def choose(name: str | None, devices: dict = DEVICES) -> tuple[str, list[tuple], int | None]:
    """Runs simulator.py's main with MARCEL_SIMULATOR set to `name` (or unset). Returns what it printed, the simctl
    calls it made, and the exit code if it stopped with one."""
    calls: list[tuple] = []

    def fake_simctl(*args: str) -> str:
        calls.append(args)
        if args[:3] == ("list", "devices", "available"):
            return json.dumps(devices)
        if args[:3] == ("list", "runtimes", "available"):
            return json.dumps(RUNTIMES)
        if args[0] == "create":
            return "NEW-UDID\n"
        raise AssertionError(f"unexpected simctl call: {args}")

    env = {k: v for k, v in os.environ.items() if k != "MARCEL_SIMULATOR"}
    if name is not None:
        env["MARCEL_SIMULATOR"] = name
    out = io.StringIO()
    exit_code = None
    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(simulator, "simctl", fake_simctl), \
            mock.patch.object(sys, "argv", ["simulator.py", "27.2"]), contextlib.redirect_stdout(out):
        try:
            simulator.main()
        except SystemExit as stop:
            exit_code = stop.code
    return out.getvalue().strip(), calls, exit_code


class WhichSimulatorIsPrinted(unittest.TestCase):
    def test_a_name_given_is_found_and_its_id_printed(self):
        out, calls, code = choose("Marcel Test")
        self.assertEqual((out, code), ("TEST-UDID", None))
        self.assertFalse(any(call[0] == "create" for call in calls))

    def test_nothing_given_uses_marcel_dev(self):
        out, _, code = choose(None)
        self.assertEqual((out, code), ("DEV-UDID", None))

    def test_an_empty_name_counts_as_nothing_given(self):
        out, _, code = choose("")
        self.assertEqual((out, code), ("DEV-UDID", None))

    def test_marcel_dev_is_made_when_nothing_is_given_and_it_is_missing(self):
        without_dev = {"devices": {"iOS 27.0": [{"name": "Marcel Test", "udid": "TEST-UDID"}]}}
        out, calls, code = choose(None, without_dev)
        self.assertEqual((out, code), ("NEW-UDID", None))
        self.assertIn(("create", "Marcel Dev", "iphone17", "com.apple.CoreSimulator.SimRuntime.iOS-27-0"), calls)


class AnUnknownNameIsRefused(unittest.TestCase):
    def test_an_unknown_name_stops_with_one_sentence_naming_it(self):
        out, calls, code = choose("Marcel Nope")
        self.assertNotEqual(code, None)
        self.assertIn("Marcel Nope", str(code))
        self.assertNotIn("create", [call[0] for call in calls])
        self.assertEqual(out, "")

    def test_an_unknown_name_is_not_replaced_by_marcel_dev(self):
        out, _, code = choose("Marcel Nope")
        self.assertNotEqual(out, "DEV-UDID")
        self.assertNotEqual(code, None)


if __name__ == "__main__":
    unittest.main()
