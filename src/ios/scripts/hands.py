"""Hands for a session: start the Marcel app in the simulator, read the screen, tap, type, scroll, take pictures.

Everything here goes through AXe (`brew install cameroncooke/axe/axe`), which reads the screen the way VoiceOver
does and taps and types like a finger, and through `xcrun simctl`. It needs a simulator of its own, named in
MARCEL_SIMULATOR (an existing one, by name) or given by its id in SIM; never "Marcel Dev", the one `make run` uses, which may
be paired with the live Marcel. See docs/testing-the-app.md.

    python3 src/ios/scripts/hands.py launch [--fresh] [-- <app arguments>]   build, install and start the app
    python3 src/ios/scripts/hands.py screen [--json]       what VoiceOver reads on screen, one element a line, with where it is
    python3 src/ios/scripts/hands.py tap "<label>"         tap it; waits up to 10 s for it (--timeout <s>)
    python3 src/ios/scripts/hands.py type "<text>"         type into the field that has focus
    python3 src/ios/scripts/hands.py wait "<words>"        wait until the words are on screen (--timeout <s>, 10)
    python3 src/ios/scripts/hands.py scroll up|down        move the screen by about a quarter
    python3 src/ios/scripts/hands.py screenshot <path>     save a picture of the screen
    python3 src/ios/scripts/hands.py stop                  shut the simulator down
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time
from contextlib import redirect_stderr
from dataclasses import dataclass
from typing import Callable, List, Optional

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
IOS = os.path.dirname(SCRIPTS)
APP = os.path.join(IOS, ".build", "xcode", "Debug-iphonesimulator", "Marcel.app")
BUNDLE_ID = "com.shbunder.marcel"
DEVELOPER_DIR = "/Applications/Xcode.app/Contents/Developer"
EVERYDAY = "Marcel Dev"
"""The simulator `make run` uses. It may be paired with the live Marcel, so hands.py never uses it."""
NOT_OWN = (
    f'hands.py needs a simulator of its own, not "{EVERYDAY}", which may be paired with the live Marcel. '
    'Set one, for example: export MARCEL_SIMULATOR="Marcel App Test"\n'
)
LOOK_EVERY = 0.5
"""Seconds between two looks at the screen while waiting for something."""

# The keys of the on-screen keyboard that mark where it starts. Everything from there down is the keyboard.
KEYBOARD_MARKS = {"Typing Predictions", "shift", "Next keyboard"}
SCROLL_BARS = ("Vertical scroll bar", "Horizontal scroll bar")
APOSTROPHES = str.maketrans({"’": "'", "‘": "'"})

Run = Callable[[List[str]], str]
Pick = Callable[[List["Element"]], Optional["Element"]]


@dataclass(frozen=True)
class Element:
    kind: str
    label: str
    value: str
    x: int
    y: int
    top: float
    block: float
    """Where the part of the screen it is in starts: the top of its outermost container that does not start at the
    top of the screen. For a key, that is the top of the keyboard."""
    size: str = ""
    """"0 by 0" for an element with no size: a tap cannot reach it. Empty for one with a size."""
    left: float = 0.0
    width: float = 0.0
    height: float = 0.0

    def __str__(self) -> str:
        line = self.kind
        if self.label:
            line += f' "{self.label}"'
        if self.value:
            line += f' = "{self.value}"'
        line += f" ({self.x}, {self.y})"
        if self.size:
            line += f" [{self.size} points: a tap cannot reach it]"
        return line

    def called(self, words: str) -> bool:
        return same(words, self.label) or same(words, self.value)

    def says(self, words: str) -> bool:
        return plain(words) in plain(self.label) or plain(words) in plain(self.value)


def plain(text: str) -> str:
    return text.translate(APOSTROPHES)


def said(node: dict, key: str) -> str:
    """What an element says under `key` (AXLabel, AXValue) as words. Another app may give a number (Photos does): 0 is
    shown as "0". Missing or null is nothing."""
    found = node.get(key)
    return "" if found is None else str(found).strip()


def same(words: str, text: str) -> bool:
    return bool(text) and plain(words) == plain(text)


def flatten(tree: list) -> list[Element]:
    """Every element that says something, in the order a VoiceOver user would meet it."""
    found: list[Element] = []

    def visit(node: dict, block: Optional[float]) -> None:
        label = said(node, "AXLabel")
        value = said(node, "AXValue")
        frame = node["frame"]
        if block is None and frame["y"] > 0:
            block = frame["y"]
        # The app as a whole is labelled "Marcel" too: never something to tap or wait for.
        if (label or value) and node["type"] != "Application" and not label.startswith(SCROLL_BARS):
            x = int(frame["x"] + frame["width"] / 2)
            y = int(frame["y"] + frame["height"] / 2)
            size = f"{frame['width']:g} by {frame['height']:g}" if not (frame["width"] and frame["height"]) else ""
            found.append(Element(node["type"], label, value, x, y, frame["y"], frame["y"] if block is None else block,
                                 size, frame["x"], frame["width"], frame["height"]))
        for child in node.get("children") or []:
            visit(child, block)

    for root in tree:
        visit(root, None)
    return found


def visible(elements: list[Element]) -> tuple[list[Element], bool]:
    """The elements above the keyboard, and whether the keyboard is up."""
    marks = [element.block for element in elements if element.label in KEYBOARD_MARKS]
    if not marks:
        return elements, False
    keyboard = min(marks)
    return [element for element in elements if element.top < keyboard], True


class Phone:
    def __init__(self, run: Run, sleep: Callable[[float], None]) -> None:
        self.run = run
        self.sleep = sleep
        self._udid: Optional[str] = None

    @property
    def udid(self) -> str:
        """The simulator's id: SIM when set, otherwise the one the Makefile uses (scripts/simulator.py)."""
        if self._udid is None:
            self._udid = os.environ.get("SIM") or self._the_makefiles()
        return self._udid

    def _the_makefiles(self) -> str:
        sdk = self.run(["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"]).strip()
        return self.run([sys.executable, os.path.join(SCRIPTS, "simulator.py"), sdk]).strip()

    def axe(self, *args: str) -> str:
        return self.run(["axe", *args, "--udid", self.udid])

    def simctl(self, *args: str) -> str:
        return self.run(["xcrun", "simctl", *args])

    def tree(self) -> list:
        return json.loads(self.axe("describe-ui"))

    def screen(self) -> tuple[list[Element], bool]:
        return visible(flatten(self.tree()))

    def reading(self) -> tuple[list[Element], bool]:
        """What VoiceOver reads on the screen. AXe also lists what VoiceOver does not read (a table's hidden cells, a
        bullet marked hidden), so each element is tried with a touch at its middle: one that the touch does not find
        is left out. An element with no size is kept, so the fault shows."""
        elements, keyboard = self.screen()
        return [element for element in elements if element.size or self.touch_finds(element)], keyboard

    def touch_finds(self, element: Element) -> bool:
        """Whether a touch at the element's middle finds it, or the words it is in (a link in a line of words is found
        as the line). A mark inside a word, hidden from VoiceOver, is found as the word, so it is left out. Where AXe cannot touch (the status bar), it says so and the element is
        kept: it cannot be tested, so it is shown as it is."""
        try:
            with redirect_stderr(io.StringIO()):
                found = json.loads(self.axe("describe-ui", "--point", f"{element.x},{element.y}") or "{}")
        except SystemExit:
            return True
        theirs = f"{said(found, 'AXLabel')} {said(found, 'AXValue')}"
        mine = element.label or element.value
        return found.get("type") != "Application" and bool(mine) and plain(mine) in plain(theirs)

    def look_for(self, pick: Pick, timeout: float) -> Optional[Element]:
        """The element `pick` picks from the screen, looking again until `timeout` seconds have passed."""
        waited = 0.0
        while True:
            elements, _ = self.screen()
            found = pick(elements)
            if found is not None or waited >= timeout:
                return found
            self.sleep(LOOK_EVERY)
            waited += LOOK_EVERY


SHEET_STARTS = "dismiss popup"
"""What iOS puts in front of a sheet. AXe lists what lies under the sheet too; VoiceOver reads only what comes after it."""


def sheet(tree: list) -> Optional[dict]:
    """Where the sheet in front stands: the frame of what follows the last "dismiss popup" beside it. None without a
    sheet."""
    found: Optional[dict] = None

    def visit(nodes: list) -> None:
        nonlocal found
        for at, node in enumerate(nodes):
            if said(node, "AXLabel") == SHEET_STARTS and at + 1 < len(nodes):
                found = nodes[at + 1]["frame"]
            visit(node.get("children") or [])

    visit(tree)
    return found


def in_front(elements: list[Element]) -> list[Element]:
    """What VoiceOver can reach: with a sheet up, only what is on it."""
    starts = [at for at, element in enumerate(elements) if element.kind == "Group" and element.label == SHEET_STARTS]
    return elements[starts[-1] + 1:] if starts else elements


def by_name(elements: list[Element], words: str) -> Optional[Element]:
    """The element called exactly this (the last one, which is in front), or else the one element whose label or value
    contains it. With a sheet up, only what is on the sheet, as VoiceOver reads it."""
    elements = in_front(elements)
    exact = [element for element in elements if element.called(words)]
    if exact:
        # The last of two with the same name: a sheet is listed after what it covers, also when the keyboard is up and
        # iOS lists no "dismiss popup".
        return exact[-1]
    containing = [element for element in elements if element.says(words)]
    return containing[0] if len(containing) == 1 else None


def describe(elements: list[Element], keyboard: bool) -> str:
    lines = [str(element) for element in elements]
    if keyboard:
        lines.append("(the keyboard is up)")
    return "".join(line + "\n" for line in lines)


def not_found(phone: Phone, words: str, timeout: float) -> int:
    elements, keyboard = phone.screen()
    if len([element for element in elements if element.says(words)]) > 1:
        sys.stderr.write(f'"{words}" is in more than one thing on screen. Give the whole label. On screen now:\n')
    else:
        sys.stderr.write(f'Nothing called "{words}" on screen after {timeout:g} s. On screen now:\n')
    sys.stderr.write(describe(elements, keyboard))
    return 1


def launch(phone: Phone, fresh: bool, arguments: list[str]) -> int:
    phone.run(["make", "--no-print-directory", "-C", IOS, "app"])
    phone.simctl("bootstatus", phone.udid, "-b")
    if fresh:
        phone.simctl("uninstall", phone.udid, BUNDLE_ID)
    phone.simctl("install", phone.udid, APP)
    phone.simctl("launch", "--terminate-running-process", phone.udid, BUNDLE_ID, *arguments)
    return 0


def says(elements: list[Element], words: str) -> Optional[Element]:
    """The first element whose label or value contains the words."""
    return next((element for element in elements if element.says(words)), None)


def main(argv: list[str], run: Optional[Run] = None, sleep: Callable[[float], None] = time.sleep) -> int:
    parser = argparse.ArgumentParser(prog="hands.py", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("launch")
    start.add_argument("--fresh", action="store_true")
    start.add_argument("arguments", nargs=argparse.REMAINDER)
    show = commands.add_parser("screen")
    show.add_argument("--json", action="store_true")
    for name in ("tap", "wait"):
        command = commands.add_parser(name)
        command.add_argument("words")
        command.add_argument("--timeout", type=float, default=10.0)
    commands.add_parser("type").add_argument("text")
    commands.add_parser("scroll").add_argument("direction", choices=["up", "down"])
    commands.add_parser("screenshot").add_argument("path")
    commands.add_parser("stop")
    args = parser.parse_args(argv)
    if not os.environ.get("SIM") and os.environ.get("MARCEL_SIMULATOR", EVERYDAY) == EVERYDAY:
        sys.stderr.write(NOT_OWN)
        return 1
    phone = Phone(run or run_for_real, sleep)

    if args.command == "launch":
        arguments = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
        return launch(phone, args.fresh, arguments)
    if args.command == "screen":
        if args.json:
            print(json.dumps(phone.tree(), ensure_ascii=False, indent=2))
        else:
            sys.stdout.write(describe(*phone.reading()))
        return 0
    if args.command in ("tap", "wait"):
        pick = by_name if args.command == "tap" else says
        found = phone.look_for(lambda elements: pick(elements, args.words), args.timeout)
        if found is None:
            return not_found(phone, args.words, args.timeout)
        if args.command == "tap":
            phone.axe("tap", "-x", str(found.x), "-y", str(found.y))
            print(f"Tapped {found}")
        else:
            print(found)
        return 0
    if args.command == "type":
        phone.axe("type", args.text)
    elif args.command == "scroll":
        phone.axe("gesture", f"scroll-{args.direction}")
    elif args.command == "screenshot":
        phone.simctl("io", phone.udid, "screenshot", args.path)
        print(args.path)
    else:
        phone.simctl("shutdown", phone.udid)
    return 0


def run_for_real(command: list[str]) -> str:
    """Runs a command and returns what it printed. A command that fails stops hands.py with its own message."""
    env = {**os.environ, "DEVELOPER_DIR": os.environ.get("DEVELOPER_DIR", DEVELOPER_DIR)}
    done = subprocess.run(command, capture_output=True, text=True, env=env)
    if done.returncode != 0:
        sys.stderr.write(done.stderr or done.stdout)
        sys.exit(done.returncode)
    return done.stdout


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
