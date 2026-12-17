"""Print the UDID of the simulator Marcel is built, run and tested on, creating it first if it does not exist.

It is an iPhone called "Marcel Dev" on the newest iOS runtime the SDK can target. A simulator of its own, so
building and testing here never touches another project's simulator. Set MARCEL_SIMULATOR to use one with another
name, so that two sessions can use the app at the same time.

Usage: python3 simulator.py <sdk version, e.g. 27.2>
"""

import json
import os
import re
import subprocess
import sys

NAME = os.environ.get("MARCEL_SIMULATOR") or "Marcel Dev"
PREFERRED = "iPhone 17"


def simctl(*args: str) -> str:
    return subprocess.run(["xcrun", "simctl", *args], check=True, capture_output=True, text=True).stdout


def version(runtime: str) -> tuple[int, ...]:
    match = re.search(r"iOS-(\d+)-(\d+)", runtime)
    return tuple(int(part) for part in match.groups()) if match else ()


def device_type(runtime: dict) -> str:
    """The iPhone model to create: an iPhone 17 when the runtime has one, else its newest iPhone."""
    phones = [kind for kind in runtime.get("supportedDeviceTypes", []) if kind.get("productFamily") == "iPhone"]
    if not phones:
        sys.exit(f"The simulator runtime {runtime['name']} has no iPhone. Add one in Xcode > Settings > Components.")
    for phone in phones:
        if phone["name"] == PREFERRED:
            return phone["identifier"]
    return phones[-1]["identifier"]


def main() -> None:
    sdk = tuple(int(part) for part in sys.argv[1].split("."))
    devices = json.loads(simctl("list", "devices", "available", "-j"))["devices"]
    for listed in devices.values():
        for device in listed:
            if device["name"] == NAME:
                print(device["udid"])
                return
    runtimes = [
        runtime
        for runtime in json.loads(simctl("list", "runtimes", "available", "-j"))["runtimes"]
        if (18, 0) <= version(runtime["identifier"]) <= sdk
    ]
    if not runtimes:
        sys.exit("No iOS 18 or later simulator runtime. Add one in Xcode > Settings > Components.")
    newest = max(runtimes, key=lambda runtime: version(runtime["identifier"]))
    print(simctl("create", NAME, device_type(newest), newest["identifier"]).strip())


if __name__ == "__main__":
    main()
