"""The twenty-four fixed journeys: what a member does most with the app, and what hurts most when broken (APP-TEST-1).

Each journey starts the app in a simulator of its own, against a stand-in backend of its own (the real marcel-agent
with the tests' scripted model, src/agent/tests/support/stand_in_backend.py), taps and types through hands.py, and
checks what must be on screen. A journey that fails leaves a picture of the screen. See docs/testing-the-app.md.

    python3 src/ios/scripts/journeys.py                  all twenty-four
    python3 src/ios/scripts/journeys.py comes-back       one or more, by name or number
    python3 src/ios/scripts/journeys.py --list           what each one does

Between the app and the backend sits a gate: a small relay this script can close, so the home server is out of reach
for the app while the backend keeps its data, and open again. It can also keep the answers back: the backend gets what
the app says, and the app does not know.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from types import FrameType
from typing import Callable, Iterator, List, Optional

import hands

AGENT = os.path.join(os.path.dirname(hands.IOS), "agent")
PICTURES = os.path.join(hands.IOS, ".build", "journeys")
SIMULATOR = "Marcel Journeys"
"""The simulator the journeys use when MARCEL_SIMULATOR names none."""
HOST = "127.0.0.1"
LINK_PREFIX = "Pair the app with: "
HELD = "held"
"""The file in the stand-in backend's folder that holds its answers back."""
PHONE_SAID = "phone-said"
SENT = "sent"
"""The stand-in's file of the mails its made-up family's connection sent, one line each (MAR-10)."""
"""The file in the stand-in backend's folder with what the phone last answered."""
BACKEND_START = 120.0
"""Seconds the stand-in backend may take to print its link. The first start in a fresh copy compiles a lot."""
OUT_OF_REACH = 60.0
"""Seconds the app may take to give up on a message: it tries five times over about half a minute."""
APP_ARGUMENTS = ["-MarcelNoLock"]
LOOK_AT_THE_FILE = 0.1
"""Seconds between two looks whether the phone has answered."""
STILL = 0.3
"""Seconds between two looks that must find something to tap in the same place."""
CANT_REACH = "Can't reach Marcel at home. Your messages are safe. Trying again."
"""What the app says while the home server is out of reach (MAR-208)."""
NOTIFICATIONS = "Would Like to Send You Notifications"
"""What iOS's question about notifications says."""
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)
"""Ctrl-C and a plain kill."""
DUTCH = ["-AppleLanguages", "(nl)", "-AppleLocale", "nl_NL"]
"""The app as on a phone set to Dutch (MAR-250). iOS's own questions stay in the simulator's language. The Netherlands,
not Belgium: a Belgian keyboard is AZERTY, on which AXe types other signs than it means ("a" becomes "q")."""
STAND_IN_REPLY = ("You said: ", "Heard ")
"""How the stand-in backend's scripted model answers: Marcel's reply, not a text of the app or the server."""
COMMAND_A, BACKSPACE = ("227", "4"), "42"
"""The keys that select everything in a field and delete it."""


NOTHING = hands.Element("", "", "", 0, 0, 0.0, 0.0)
"""What a look gives when what it waits for is that something is not there."""


class Failed(Exception):
    """A step of a journey did not work. The message says what was expected and what was on screen."""


class Stopped(BaseException):
    """The run was asked to stop. Not an Exception, so that no step takes it for a failure and goes on."""

    def __init__(self, number: int) -> None:
        super().__init__(number)
        self.number = number


# --- The gate -------------------------------------------------------------------------------------------------------


class Gate:
    """A relay on a port of its own to the backend's port. Closed, nothing answers on its port: out of reach.
    While `keeps_answers` is set, what the app says still arrives, and what the backend says is thrown away."""

    def __init__(self, target: int) -> None:
        self.target = target
        self.port = free_port()
        self.keeps_answers = False
        self._server: Optional[socket.socket] = None
        self._live: list[socket.socket] = []
        self._lock = threading.Lock()

    def open(self) -> None:
        if self._server is not None:
            return
        self._server = socket.create_server((HOST, self.port))
        threading.Thread(target=self._accept, args=(self._server,), daemon=True).start()

    def close(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.close()
        with self._lock:
            live, self._live = self._live, []
        for connection in live:
            shut(connection)

    def _accept(self, server: socket.socket) -> None:
        while True:
            try:
                app, _ = server.accept()
            except OSError:
                return  # closed
            try:
                backend = socket.create_connection((HOST, self.target))
            except OSError:
                shut(app)
                continue
            with self._lock:
                self._live += [app, backend]
            threading.Thread(target=pump, args=(app, backend), daemon=True).start()
            threading.Thread(target=pump, args=(backend, app, lambda: self.keeps_answers), daemon=True).start()


def pump(source: socket.socket, sink: socket.socket, drops: Callable[[], bool] = lambda: False) -> None:
    try:
        while data := source.recv(65536):
            if not drops():
                sink.sendall(data)
    except OSError:
        pass
    shut(source)
    shut(sink)


def shut(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    connection.close()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


def through(link: str, port: int) -> str:
    """The pairing link with the gate's port in place of the backend's."""
    address, code = link.split("/pair#", 1)
    return f"{address.rsplit(':', 1)[0]}:{port}/pair#{code}"


# --- The stand-in backend -------------------------------------------------------------------------------------------


class Backend:
    """A stand-in backend in a new empty folder, on a free port, behind a gate. Its log goes next to the pictures."""

    def __init__(self, log: str, *options: str) -> None:
        self.folder = tempfile.mkdtemp(prefix="marcel-journey-")
        self.port = free_port()
        self.log = log
        command = ["uv", "run", "python", "-m", "tests.support.stand_in_backend", "--port", str(self.port)]
        with open(log, "w") as out:
            self.process = subprocess.Popen(
                [*command, "--folder", self.folder, *options], cwd=AGENT, stdout=out, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        try:
            self.link = self._link()
            self.gate = Gate(self.port)
            self.gate.open()
        except BaseException:  # also when the run is stopped meanwhile: nobody else knows this backend yet
            self.stop()
            raise

    @property
    def pairing_link(self) -> str:
        return through(self.link, self.gate.port)

    def _link(self) -> str:
        waited = 0.0
        while waited < BACKEND_START:
            with open(self.log) as out:
                for line in out:
                    if line.startswith(LINK_PREFIX):
                        return line[len(LINK_PREFIX):].strip()
            if self.process.poll() is not None:
                break
            time.sleep(0.5)
            waited += 0.5
        raise Failed(f"The stand-in backend printed no pairing link. Its log: {self.log}")

    def add_note(self, words: str) -> None:
        """A job's note arrives in the conversation, without the app."""
        run_or_fail(["uv", "run", "--directory", AGENT, "python", "-m", "tests.support.stand_in_backend",
                     "--folder", self.folder, "--add-note", words])

    def hold_answers(self, after: int) -> None:
        """From here on an answer stops after this many pieces (0: before the first), until `let_answers_go`."""
        with open(os.path.join(self.folder, HELD), "w") as held:
            held.write(str(after))

    def phones_paired(self) -> int:
        """How many phones the backend lets in: those in its family file."""
        with open(os.path.join(self.folder, "family.json")) as family:
            return sum(len(member.get("phones", [])) for member in json.load(family))

    def phone_said(self) -> Optional[str]:
        """What the phone answered since the last time this was asked; None while it has not."""
        file = os.path.join(self.folder, PHONE_SAID)
        try:
            with open(file) as answer:
                said = answer.read()
        except FileNotFoundError:
            return None
        if not said:
            return None  # being written
        os.remove(file)
        return said

    def sent(self) -> list[str]:
        """The mails the made-up family's connection sent, oldest first."""
        try:
            with open(os.path.join(self.folder, SENT)) as sent:
                return sent.read().splitlines()
        except FileNotFoundError:
            return []

    def let_answers_go(self) -> None:
        os.remove(os.path.join(self.folder, HELD))

    def stop(self) -> None:
        if getattr(self, "gate", None) is not None:
            self.gate.close()
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGKILL)
        shutil.rmtree(self.folder, ignore_errors=True)


# --- What a journey can do ------------------------------------------------------------------------------------------


def run_or_fail(command: List[str]) -> str:
    """Runs a command and returns what it printed. One that fails fails the step. The first touch after the simulator
    starts sometimes times out without touching anything; that one is tried once more."""
    env = {**os.environ, "DEVELOPER_DIR": os.environ.get("DEVELOPER_DIR", hands.DEVELOPER_DIR)}
    for attempt in (1, 2):
        done = subprocess.run(command, capture_output=True, text=True, env=env)
        if done.returncode == 0:
            return done.stdout
        said = (done.stderr or done.stdout).strip()
        if attempt == 1 and "barrier timed out" in said:
            time.sleep(1)
            continue
        raise Failed(f"{' '.join(command[:2])} failed: {said}")
    raise AssertionError("unreachable")


class Tester:
    """The steps a journey is made of. Each one fails with what was on screen when it does not work."""

    def __init__(self, phone: hands.Phone, backend: Callable[[], Backend], pictures: str = PICTURES) -> None:
        self.phone = phone
        self._new_backend = backend
        self.backend: Optional[Backend] = None
        self.pictures = pictures
        # The phone's answers read from the backend and not yet checked, oldest first.
        self._unread: list[str] = []

    # The app

    def fresh_install(self, *arguments: str) -> None:
        """The app as on a phone that never had it, started with these arguments."""
        self.phone.simctl("uninstall", self.phone.udid, hands.BUNDLE_ID)
        self.phone.simctl("install", self.phone.udid, hands.APP)
        self.phone.simctl("launch", self.phone.udid, hands.BUNDLE_ID, *APP_ARGUMENTS, *arguments)

    def copy(self, text: str) -> None:
        """Puts the words on the simulator's clipboard, as copying them in Messages does."""
        udid = self.phone.udid
        self.phone.run(["sh", "-c", f"printf %s {shlex.quote(text)} | xcrun simctl pbcopy {shlex.quote(udid)}"])

    def restart(self, *arguments: str) -> None:
        """The app closed and opened again, with these arguments."""
        self.phone.simctl("launch", "--terminate-running-process", self.phone.udid, hands.BUNDLE_ID, *APP_ARGUMENTS,
                          *arguments)

    def asks_again(self, *permissions: str) -> None:
        """iOS forgets what it was told about these, which outlives a fresh install. The app is opened again: iOS
        closes it."""
        for permission in permissions:
            self.phone.simctl("privacy", self.phone.udid, "reset", permission, hands.BUNDLE_ID)
        self.restart()

    def location_is(self, allowed: bool) -> None:
        """The member told iOS before whether the app may know where the phone is, so it does not ask. iOS closes the
        app."""
        self.phone.simctl("privacy", self.phone.udid, "grant" if allowed else "revoke", "location", hands.BUNDLE_ID)

    def contacts_are(self, allowed: bool) -> None:
        """The member told iOS before whether the app may see their contacts, so it does not ask. iOS closes the
        app."""
        self.phone.simctl("privacy", self.phone.udid, "grant" if allowed else "revoke", "contacts", hands.BUNDLE_ID)

    def add_contacts(self, vcard: str) -> None:
        """These people are added to the simulator's contacts. They stay there: a second run adds them again, which
        changes nothing a journey checks."""
        with tempfile.NamedTemporaryFile("w", suffix=".vcf", delete=False) as file:
            file.write(vcard)
        try:
            self.phone.simctl("addmedia", self.phone.udid, file.name)
        finally:
            os.remove(file.name)

    def come_back(self) -> None:
        """Back to the app from another one, as it was: as the member does after sending a message in Messages."""
        self.phone.simctl("launch", self.phone.udid, hands.BUNDLE_ID)

    def position(self, *place: str) -> None:
        """Where the simulator says it is, as "51.05,3.72"; without one it has no position."""
        self.phone.simctl("location", self.phone.udid, *(("set", *place) if place else ("clear",)))

    @contextmanager
    def stuck(self, service: str) -> Iterator[None]:
        """Meanwhile this iOS service of the simulator is there but does not respond, as can happen to a busy one."""
        process = self._process_of(service)
        self.phone.run(["kill", "-STOP", process])
        try:
            yield
        finally:
            self.phone.run(["kill", "-CONT", process])

    def _process_of(self, service: str) -> str:
        """Every simulator that is on has its own, started by its own launchd; the Mac has one too."""
        lines = self.phone.run(["ps", "-axo", "pid=,ppid=,command="]).splitlines()
        processes = [line.split(None, 2) for line in lines if len(line.split(None, 2)) == 3]
        own = {pid for pid, _, command in processes
               if command.startswith("launchd_sim") and self.phone.udid in command}
        for pid, parent, command in processes:
            if parent in own and command.strip().endswith(f"/{service}"):
                return pid
        raise Failed(f"The simulator has no {service} to hold up.")

    def go_home(self) -> None:
        """To the home screen. The app stays open in the background."""
        self.phone.axe("button", "home")
        self.see("Dock")

    def tap_the_icon(self) -> None:
        """Back to the app from the home screen. Icons on its other pages are listed too, all in the corner."""

        def icon(elements: list[hands.Element]) -> Optional[hands.Element]:
            named = (element for element in elements if element.kind == "Button" and element.label == "Marcel")
            return next((element for element in named if element.y > 0), None)

        self._tap(icon, "on the home screen, Marcel's icon,", 10.0)

    def start_backend(self, *options: str) -> Backend:
        self.backend = self._new_backend(*options)
        self._unread = []
        return self.backend

    def paired(self, *options: str) -> None:
        """A fresh install, paired with a new stand-in backend started with these options, through "Create your
        Marcel" as it is offered, and in the conversation."""
        backend = self.start_backend(*options)
        self.fresh_install("-MarcelPairingLink", backend.pairing_link)
        self.tap(GIRAFFE)
        self.tap("Continue")
        self.see("Step 2 of 3")
        self.tap("Continue")
        self.tap("Start talking")
        self.see("Message to Marcel")

    def caches_holding(self, *words: str) -> list[str]:
        """The files in the app's Library/Caches that are a web cache, or hold any of these words."""
        data = self.phone.simctl("get_app_container", self.phone.udid, hands.BUNDLE_ID, "data").strip()
        caches = os.path.join(data, "Library", "Caches")
        if not os.path.isdir(caches):
            raise Failed(f"The app has no Caches folder to look in: {caches}")
        found = []
        for folder, _, files in os.walk(caches):
            for name in files:
                path = os.path.join(folder, name)
                if name.startswith("Cache.db") or "fsCachedData" in path:
                    found.append(os.path.relpath(path, caches))
                    continue
                with open(path, "rb") as file:
                    held = file.read()
                if any(word.encode() in held for word in words):
                    found.append(os.path.relpath(path, caches))
        return found

    def out_of_reach(self) -> None:
        assert self.backend is not None
        self.backend.gate.close()

    def back_in_reach(self) -> None:
        assert self.backend is not None
        self.backend.gate.open()

    def unheard(self) -> None:
        """From here on the backend gets what the app says, and the app hears nothing back."""
        assert self.backend is not None
        self.backend.gate.keeps_answers = True

    def heard_again(self) -> None:
        assert self.backend is not None
        self.backend.gate.keeps_answers = False

    # The screen

    def look_for(self, pick: hands.Pick, timeout: float) -> Optional[hands.Element]:
        """What `pick` picks from the screen, looking again until `timeout` seconds have passed. When iOS asks
        whether the app may send notifications, it says no and looks on: no journey is about notifications, and the
        question comes at a different moment from one start to the next."""

        def answering(elements: list[hands.Element]) -> Optional[hands.Element]:
            if any(NOTIFICATIONS in element.label for element in elements):
                no = hands.by_name(elements, "Don't Allow")
                if no is not None:
                    self.phone.axe("tap", "-x", str(no.x), "-y", str(no.y))
                return None
            return pick(elements)

        waited = 0.0
        while True:
            try:
                found = answering(self.phone.screen()[0])
            except Failed:
                found = None  # AXe cannot read the screen while the app is opening; look again
            if found is not None or waited >= timeout:
                return found
            self.phone.sleep(hands.LOOK_EVERY)
            waited += hands.LOOK_EVERY

    def tap(self, words: str, timeout: float = 10.0) -> None:
        self._tap(lambda elements: hands.by_name(elements, words), f'called "{words}"', timeout)

    def _tap(self, pick: hands.Pick, what: str, timeout: float) -> hands.Element:
        """Taps what `pick` picks once it stands still: a tap on a sheet that is still sliding in does nothing."""
        before = None
        waited = 0.0
        while True:
            found = self.look_for(pick, timeout - waited)
            if found is None:
                raise Failed(f"Nothing to tap {what} after {timeout:g} s.\n{self.on_screen()}")
            if before is not None and (found.x, found.y) == (before.x, before.y):
                self.phone.axe("tap", "-x", str(found.x), "-y", str(found.y))
                return found
            before = found
            self.phone.sleep(STILL)
            waited += STILL

    def tap_twice(self, words: str, timeout: float = 10.0) -> None:
        """Two quick taps on the same spot, as an impatient finger does."""
        found = self._tap(lambda elements: hands.by_name(elements, words), f'called "{words}"', timeout)
        self.phone.axe("tap", "-x", str(found.x), "-y", str(found.y))

    def tap_first(self, start: str, timeout: float = 10.0) -> str:
        """Taps the first element whose label starts with `start`, and gives back the rest of its label."""
        found = self._tap(
            lambda elements: next((element for element in elements if element.label.startswith(start)), None),
            f'that starts with "{start}"', timeout,
        )
        return found.label[len(start):]

    def open_your_marcel(self, name: str = "Marcel", sees: str = "Look and name") -> None:
        """Taps the avatar at the top of the conversation, the button with the assistant's name, which opens "Your
        Marcel" (PROFILE-1)."""

        def avatar(elements: list[hands.Element]) -> Optional[hands.Element]:
            buttons = (element for element in elements if element.kind == "Button")
            return next((button for button in buttons if button.label.split(",")[0] == name), None)

        self._tap(avatar, f'"{name}", the avatar,', 10.0)
        self.see(sees)

    def no_english(self, where: str) -> None:
        """Fails when a text of the app, in the English its catalogs translate, is on screen; keeps a picture of it
        under .build/journeys/in-dutch for whoever reads the Dutch."""
        # iOS's own question about notifications is in the simulator's language, not the app's: answered first.
        self.look_for(lambda elements: None if any(NOTIFICATIONS in e.label for e in elements) else next(iter(elements), None),
                      10.0)
        os.makedirs(os.path.join(self.pictures, "in-dutch"), exist_ok=True)
        number = len(os.listdir(os.path.join(self.pictures, "in-dutch"))) + 1
        self.picture(os.path.join(self.pictures, "in-dutch", f"{number:02d}-{where.replace(' ', '-')}.png"))
        elements, _ = self.phone.screen()
        found = english_on(elements, english_texts())
        if found:
            raise Failed(f"English on {where}: {found}.\n{self.on_screen()}")

    def type(self, text: str) -> None:
        self.phone.axe("type", text)

    def clear(self) -> None:
        """Empties the field that has focus."""
        self.phone.axe("key-combo", "--modifiers", COMMAND_A[0], "--key", COMMAND_A[1])
        self.phone.axe("key", BACKSPACE)

    def send(self, message: str, to: str = "Marcel") -> None:
        self.tap(f"Message to {to}")
        self.type(message)
        self.tap("Send")

    def see(self, words: str, timeout: float = 10.0) -> hands.Element:
        """Waits until the words are on screen."""
        found = self.look_for(lambda elements: hands.says(elements, words), timeout)
        if found is None:
            raise Failed(f'"{words}" is not on screen after {timeout:g} s.\n{self.on_screen()}')
        return found

    def see_in(self, app: str, words: str, timeout: float = 20.0) -> None:
        """Waits until the app in front is `app`, not Marcel, and shows the words: what Marcel handed off, in Messages."""
        waited = 0.0
        while True:
            try:
                tree = self.phone.tree()
            except (Failed, ValueError):
                tree = []  # AXe cannot read the screen while an app is opening; look again
            front = [root for root in tree if root.get("type") == "Application" and root.get("AXLabel") == app]
            if front and hands.says(hands.flatten(front), words) is not None:
                return
            if waited >= timeout:
                raise Failed(f'"{words}" is not in {app} after {timeout:g} s.\n{self.on_screen()}')
            self.phone.sleep(hands.LOOK_EVERY)
            waited += hands.LOOK_EVERY

    def see_animal(self, animal: str) -> None:
        """Waits until this animal is the one shown, in words: "A golden lion with a bandana"."""

        def shown(elements: list[hands.Element]) -> Optional[hands.Element]:
            return next((e for e in elements if e.label.startswith(("A ", "An ")) and animal in e.label), None)

        if self.look_for(shown, 10.0) is None:
            raise Failed(f"The animal shown is not the {animal}.\n{self.on_screen()}")

    def phone_answers(self, *parts: str, without: tuple[str, ...] = ()) -> None:
        """The phone's next answer to the backend says all of this, and none of `without`, within IN_TIME seconds by
        the clock. Its answers are taken one at a time, in order: after the contacts', the hand-off's (MAR-231). Does
        not look at the screen: on a busy Mac one look can take longer than that."""
        assert self.backend is not None
        started = time.monotonic()
        while not self._unread:
            if (said := self.backend.phone_said()) is not None:
                self._unread += said.splitlines() or [said]
                break
            if time.monotonic() - started > IN_TIME:
                raise Failed(f"The phone had not answered Marcel after {IN_TIME:g} s.")
            self.phone.sleep(LOOK_AT_THE_FILE)
        said = self._unread.pop(0)
        if not all(part in said for part in parts):
            raise Failed(f"The phone told Marcel {said}, without {' and '.join(parts)}.")
        if any(words in said for words in without):
            raise Failed(f"The phone told Marcel {said}, with {' or '.join(words for words in without if words in said)}.")

    def not_see(self, words: str) -> None:
        elements, _ = self.phone.screen()
        if hands.says(elements, words) is not None:
            raise Failed(f'"{words}" is on screen and should not be.\n{self.on_screen()}')

    def round_in_the_corners(self, title: str, left: Optional[str] = None, right: Optional[str] = None,
                             timeout: float = 10.0) -> None:
        """The sheet in front has its buttons round in its top corners, each sharing the corner's centre (as far from
        the sheet's top as from its side), and its title in the middle (Apple's concentric rule, design/sheets; the
        owner, question 66). Looked at again until `timeout`: a sheet coming up is still moving."""
        deadline = time.monotonic() + timeout
        while True:
            problems = self._corner_problems(title, left, right)
            if not problems or time.monotonic() >= deadline:
                break
            self.phone.sleep(0.5)
        if problems:
            raise Failed("The sheet's top is not as iOS draws it: " + "; ".join(problems) + f"\n{self.on_screen()}")

    def _corner_problems(self, title: str, left: Optional[str], right: Optional[str]) -> list[str]:
        tree = self.phone.tree()
        frame = hands.sheet(tree)
        if frame is None:
            return ["there is no sheet"]
        elements = hands.in_front(hands.flatten(tree))
        problems = []
        named = {}
        # The title by its heading: a side chat's name can be what the member said in it too.
        named[title] = next((e for e in elements if e.kind == "Heading" and e.called(title)), None)
        for name in (title, left, right):
            if name is not None:
                if name != title:
                    named[name] = hands.by_name(elements, name)
                if named[name] is None:
                    problems.append(f'no "{name}" on the sheet')
        if problems:
            return problems
        middle = frame["x"] + frame["width"] / 2
        heading = named[title]
        if abs(heading.left + heading.width / 2 - middle) > 1:
            problems.append(f'"{title}" is not in the middle')
        for name, side in ((left, "left"), (right, "right")):
            if name is None:
                continue
            button = named[name]
            if abs(button.width - button.height) > 1:
                problems.append(f'"{name}" is not round: {button.width:g} by {button.height:g}')
            from_side = button.left - frame["x"] if side == "left" else frame["x"] + frame["width"] - button.left - button.width
            from_top = button.top - frame["y"]
            if abs(from_side - from_top) > 1:
                problems.append(f'"{name}" is {from_top:g} from the top and {from_side:g} from the {side}')
            if abs(button.top + button.height / 2 - (heading.top + heading.height / 2)) > 1:
                problems.append(f'"{name}" is not on the line of "{title}"')
        return problems

    def gone(self, words: str, timeout: float = 10.0) -> None:
        """Waits until the words are no longer on screen."""
        there = self.look_for(lambda elements: None if hands.says(elements, words) else NOTHING, timeout)
        if there is None:
            raise Failed(f'"{words}" is still on screen after {timeout:g} s.\n{self.on_screen()}')

    def see_once_above(self, words: str, below: str) -> None:
        """Fails unless one element says `words`, and it stands above the one that says `below`."""
        elements, _ = self.phone.screen()
        found = [element for element in elements if element.says(words)]
        if len(found) != 1:
            raise Failed(f'"{words}" is on screen {len(found)} times and should be once.\n{self.on_screen()}')
        under = hands.says(elements, below)
        if under is None or under.y <= found[0].y:
            raise Failed(f'"{words}" does not stand above "{below}".\n{self.on_screen()}')

    def out_of_sight(self, words: str) -> None:
        """Fails when the words are in sight: below the avatar at the top and above the bottom of the screen."""
        elements, _ = self.phone.screen()
        found = hands.says(elements, words)
        if found is not None and TOP < found.y < BOTTOM:
            raise Failed(f'"{words}" is in sight and should not be yet.\n{self.on_screen()}')

    def in_sight(self, words: str) -> None:
        """Fails unless the words are in sight: below the avatar at the top and above the bottom of the screen."""
        elements, _ = self.phone.screen()
        found = hands.says(elements, words)
        if found is None or not TOP < found.y < BOTTOM:
            raise Failed(f'"{words}" is not in sight and should be.\n{self.on_screen()}')

    def scroll_up_to(self, words: str, tries: int = 12) -> None:
        """Scrolls towards older messages until the words are in sight, below the avatar at the top."""
        for _ in range(tries):
            elements, _ = self.phone.screen()
            found = hands.says(elements, words)
            if found is not None and found.y > TOP:
                return
            self.phone.axe("swipe", "--start-x", "201", "--start-y", "300", "--end-x", "201", "--end-y", "700")
        raise Failed(f'"{words}" did not come into sight after scrolling up {tries} times.\n{self.on_screen()}')

    def pull_up_past_the_end(self) -> None:
        """Pulls the conversation up past its end, with a finger, and lets go (BAR-1): the side chats open, unless
        something is still arriving. Starts above the keyboard, which may be up after typing."""
        self.phone.axe("swipe", "--start-x", "201", "--start-y", "430", "--end-x", "201", "--end-y", "100",
                       "--duration", "0.6")

    def text_size(self, size: str) -> None:
        """Sets the phone's text size, as Settings does: "large" is iOS's own; "accessibility-extra-extra-extra-large"
        the largest there is."""
        self.phone.simctl("ui", self.phone.udid, "content_size", size)

    def drag_down(self) -> None:
        """Drags the conversation down with a finger, from above the keyboard, as a member does to put it away (BAR-1)."""
        self.phone.axe("swipe", "--start-x", "201", "--start-y", "300", "--end-x", "201", "--end-y", "600",
                       "--duration", "0.4")

    def on_screen(self) -> str:
        try:
            return "On screen:\n" + hands.describe(*self.phone.screen())
        except Failed as failure:
            return f"The screen could not be read: {failure}"

    def picture(self, path: str) -> None:
        self.phone.simctl("io", self.phone.udid, "screenshot", path)

    def rest_y(self, words: str) -> float:
        """Where the words are on screen, in points from the top: the place the list rests at."""
        elements, _ = self.phone.screen()
        found = hands.says(elements, words)
        if found is None:
            raise Failed(f'"{words}" is not on screen.\n{self.on_screen()}')
        return float(found.y)

    def flick_to_end(self, words: str, tries: int = 6) -> float:
        """Flicks up, animated by momentum, until the words rest at the same place twice, half a second apart. Gives
        that place: the end of the conversation."""
        for _ in range(tries):
            # From above the message box and the bar under it (ADR-025), so the flick moves the list.
            self.phone.axe("swipe", "--start-x", "201", "--start-y", "690", "--end-x", "201", "--end-y", "60",
                           "--duration", "0.12", "--delta", "10")
            self.phone.sleep(FLICK_SETTLES)
            first = self.rest_y(words)
            self.phone.sleep(0.5)
            if self.rest_y(words) == first:
                return first
        raise Failed(f'"{words}" does not come to rest at the end after {tries} flicks.\n{self.on_screen()}')

    def keyboard_away(self) -> None:
        """Takes the keyboard away with a downward swipe from the conversation onto it, as iOS allows. Left up, it
        covers the bottom of the list, and the drags would start on the keyboard."""
        for _ in range(3):
            _, keyboard = self.phone.screen()
            if not keyboard:
                return
            self.phone.axe("swipe", "--start-x", "201", "--start-y", "300", "--end-x", "201", "--end-y", "800",
                           "--duration", "0.4", "--delta", "10")
            self.phone.sleep(1.5)
        raise Failed(f"The keyboard does not go away.\n{self.on_screen()}")

    @contextmanager
    def recording(self, movie: str) -> Iterator[None]:
        """Records the simulator's screen into `movie` while the block runs: the frames of a spring back."""
        recorder = subprocess.Popen(
            ["xcrun", "simctl", "io", self.phone.udid, "recordVideo", "--codec=h264", "--force", movie],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        try:
            self.phone.sleep(RECORDER_STARTS)
            yield
        finally:
            recorder.send_signal(signal.SIGINT)  # simctl writes the file when it is asked to stop
            try:
                _, said = recorder.communicate(timeout=RECORDER_STOPS)
            except subprocess.TimeoutExpired:
                recorder.kill()
                recorder.communicate()
                raise Failed(f"The screen recording {movie} did not end.")
            if not os.path.exists(movie) or os.path.getsize(movie) == 0:
                raise Failed(f"No screen recording was made: {said.strip()}")

    def keep_frames(self, movie: str, folder: str) -> float:
        """Writes the movie's frames, 30 a second, as PNGs in `folder`, and a sheet of them, ten a second, in one
        picture to look at. Gives how like the first frame the last one is, in PSNR: the first is the list at rest,
        before the drag. The first frame is the reference, not the screenshot, because the two are coded alike only
        in the recording: against the screenshot even the list at rest scores about 23 dB."""
        frames = os.path.join(folder, "frame-%03d.png")
        self.phone.run(["ffmpeg", "-loglevel", "error", "-y", "-i", movie, "-vf",
                        f"fps={FRAMES_PER_SECOND},scale={FRAME_WIDTH}:-2", frames])
        self.phone.run(["ffmpeg", "-loglevel", "error", "-y", "-i", movie, "-vf",
                        "fps=10,scale=201:-2,tile=10x8:padding=4:color=white", "-frames:v", "1",
                        os.path.join(folder, "sheet.png")])
        count = len(glob.glob(os.path.join(folder, "frame-*.png")))
        first = os.path.join(folder, "frame-001.png")
        still = os.path.join(folder, "rest-still.mp4")
        # The first frame as a movie of the same length: a looped picture never ends, and psnr waits for both inputs.
        self.phone.run(["ffmpeg", "-loglevel", "error", "-y", "-loop", "1", "-i", first, "-frames:v", str(count),
                        "-r", str(FRAMES_PER_SECOND), "-pix_fmt", "yuv420p", still])
        stats = os.path.join(folder, "psnr.txt")
        self.phone.run(["ffmpeg", "-loglevel", "error", "-y", "-i", movie, "-i", still, "-filter_complex",
                        f"[0:v]fps={FRAMES_PER_SECOND},scale={FRAME_WIDTH}:-2[a];"
                        f"[1:v]fps={FRAMES_PER_SECOND},scale={FRAME_WIDTH}:-2[b];[a][b]psnr=stats_file={stats}",
                        "-shortest", "-f", "null", "-"])
        with open(stats) as read:
            last = re.findall(r"psnr_avg:(\S+)", read.read())[-1]
        return 100.0 if last == "inf" else float(last)


    def finish(self) -> None:
        if self.backend is not None:
            self.backend.stop()
            self.backend = None


def english_texts(root: str = hands.IOS) -> list[re.Pattern[str]]:
    """Every English text of the app's catalogs whose Dutch is different, as a pattern; a value inside is any text."""
    patterns = []
    for catalog in glob.glob(os.path.join(root, "**", "Localizable.xcstrings"), recursive=True):
        if f"{os.sep}.build{os.sep}" in catalog:
            continue
        with open(catalog) as file:
            entries = json.load(file).get("strings", {})
        for key, entry in entries.items():
            dutch = entry.get("localizations", {}).get("nl", {}).get("stringUnit", {}).get("value")
            if entry.get("shouldTranslate") is False or dutch == key or not re.search(r"[A-Za-z]{2}", key):
                continue
            parts = re.split(r"%(?:\d+\$)?(?:@|lld|ld|d)", key)
            patterns.append(re.compile(".+".join(re.escape(part) for part in parts)))
    return patterns


def english_on(elements: list[hands.Element], english: list[re.Pattern[str]]) -> list[str]:
    """The labels and values on screen that are, or have a part that is, one of these English texts. The keyboard,
    which follows the simulator's language, and the stand-in model's replies are left out."""
    found = []
    for element in elements:
        if element.kind == "Key":
            continue
        for text in (element.label, element.value):
            if not text or text.startswith(STAND_IN_REPLY):
                continue
            parts = [text, *text.split(", ")]
            if any(pattern.fullmatch(part) for part in parts for pattern in english):
                found.append(text)
                break
    return found


TOP = 160
BOTTOM = 874
"""The height of the simulator's screen (an iPhone 17), in points."""
"""Where the avatar and the blurred band at the top of the conversation end, in points from the top of the screen."""


# What VoiceOver reads for two of the fifteen on the look step: each avatar is read by its words (MAR-173).
GIRAFFE = "A golden giraffe with chestnut patches and a bow"
DUCK = "A yellow duck with an orange bill and a bow"
GIRAFFE_IN_DUTCH = "Een goudgele giraf met kastanjebruine vlekken en een strik"


# --- The twenty-four journeys ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Journey:
    name: str
    title: str
    starts: str
    does: str
    must_see: str
    play: Callable[[Tester], None]


def first_answer(t: Tester) -> None:
    backend = t.start_backend()
    t.fresh_install()
    # The whole message is copied, as a newcomer does in Messages; one tap on the system's Paste pairs (MAR-209).
    t.copy(f"Welcome to our Marcel! Open the app and tap Paste: {backend.pairing_link}")
    t.tap("Paste")
    t.see("Step 1 of 3")
    t.tap(GIRAFFE)
    t.tap("Continue")
    t.see("Step 2 of 3")
    t.tap("Continue")
    t.tap("Start talking")
    # The first win (MAR-6): the conversation starts with the assistant's two lines; nothing is connected yet.
    t.see("Hi, I'm Marcel, your own assistant.")
    t.see("open Connections")
    t.send("Hello from the tester")
    t.see("You said: Hello from the tester")
    t.see_once_above("Hi, I'm Marcel, your own assistant.", "Hello from the tester")
    t.see("Heard 1. Last: Hello from the tester")


def in_dutch(t: Tester) -> None:
    backend = t.start_backend()
    t.fresh_install(*DUTCH)
    t.see("Welkom bij Marcel")
    t.no_english("the welcome screen")
    t.copy(backend.pairing_link)
    t.tap("Plak")
    t.see("Stap 1 van 3")
    t.no_english("create your Marcel")
    t.tap(GIRAFFE_IN_DUTCH)
    t.tap("Verder")
    t.see("Stap 2 van 3")
    t.no_english("the name")
    t.tap("Verder")
    t.see("Stap 3 van 3")
    t.no_english("the tone")
    t.tap("Begin te praten")
    t.tap("Bericht aan Marcel")
    t.type("Hallo van de tester")
    t.tap("Versturen")
    t.see("Heard 1. Last: Hallo van de tester")
    t.keyboard_away()
    t.no_english("the first answer")
    t.open_your_marcel(sees="Uiterlijk en naam")
    t.no_english("your marcel")
    t.tap_first("Uiterlijk en naam")
    t.see("Naam van je Marcel")
    t.no_english("look and name")
    t.tap("Terug")
    t.tap_first("Deze telefoon")
    t.see("Deze telefoon loskoppelen")
    t.no_english("this phone")
    t.tap("Terug")
    t.tap_first("Verbindingen")
    t.see("Nog geen verbindingen. Wie Marcel thuis beheert, voegt ze toe.")
    t.no_english("connections")
    t.tap("Terug")
    t.see("Gedrag")
    t.tap("Terug")
    t.gone("Gedrag")
    t.out_of_reach()
    t.tap("Bericht aan Marcel")
    t.type("Ben je daar")
    t.tap("Versturen")
    t.see("Dat lukte niet. Je bericht blijft op deze telefoon bewaard, zodat je het opnieuw kunt proberen.",
          timeout=OUT_OF_REACH)
    t.see("Marcel thuis is onbereikbaar. Je berichten zijn veilig. Opnieuw aan het proberen.")
    t.keyboard_away()
    t.no_english("the failed message")


def refused_links(t: Tester) -> None:
    backend = t.start_backend()
    used = backend.pairing_link.rsplit("#", 1)[0] + "#made-up-code"
    t.fresh_install()
    t.tap("Type the link")
    t.tap("Link to your family's Marcel")
    t.type(used)
    t.tap("Connect")
    t.see("This link no longer works. Ask for a new one.")
    t.see(used)
    t.tap("Link to your family's Marcel")
    t.clear()
    t.type("http://192.168.1.20:7466/pair#abc")
    t.tap("Connect")
    t.see(
        "This link starts with http://, which is not safe. Ask the person who runs Marcel at home for a link that "
        "starts with https://."
    )
    t.not_see("Message to")


def your_own_marcel(t: Tester) -> None:
    backend = t.start_backend()
    t.fresh_install("-MarcelPairingLink", backend.pairing_link)
    t.see("Night and stories")
    t.tap(DUCK)
    t.tap("Continue")
    t.tap("Name of your Marcel")
    t.clear()
    t.type("Juno")
    t.tap("Continue")
    t.see("How should Juno talk?")
    t.tap("Playful.")
    t.tap("Start talking")
    t.see("Message to Juno")
    t.see("Hi, I'm Juno, your own assistant.")
    t.open_your_marcel("Juno")
    t.see("Juno")
    t.see("Look and name, Duck")
    t.see("Behaviour, Playful")


def comes_back(t: Tester) -> None:
    t.paired()
    t.send("Remember this")
    t.see("Heard 1. Last: Remember this")
    t.restart()
    t.see("You said: Remember this")
    t.see("Heard 1. Last: Remember this")
    t.send("And this")
    t.see("Heard 2. Last: And this")
    t.tap("Message to Marcel")
    t.type("Not sent yet")
    t.go_home()
    assert t.backend is not None
    t.backend.add_note("The bins go out tonight.")
    t.tap_the_icon()
    t.see("The bins go out tonight.")
    t.see("Not sent yet")


def side_chats(t: Tester) -> None:
    # iOS would ask, at a side chat's first answer, whether Marcel may know where the phone is or read the calendar. This
    # journey is not about that: the member has said no before. Said before the app starts, as iOS closes it otherwise.
    t.location_is(allowed=False)
    t.phone.simctl("privacy", t.phone.udid, "revoke", "calendar", hands.BUNDLE_ID)
    t.paired()
    # The bar under the message box: Side chats is the list, and a new side chat opens as a sheet over the conversation.
    t.tap("Side chats")
    t.see("No side chats yet")
    # Its top as iOS draws a sheet's: the close button round in the corner, sharing the corner's centre, and the title
    # in the middle (design/sheets). A side chat's back and bin the same.
    t.round_in_the_corners("Side chats", right="Back to the conversation")
    t.tap("New side chat")
    t.round_in_the_corners("New side chat", left="Back to side chats", right="Delete side chat")
    t.send("Side note")
    # The answer may ask the phone for its location and calendar; iOS asks the member first, and the member says no.
    for _ in range(3):
        if t.look_for(lambda elements: hands.by_name(elements, "Don’t Allow"), 5.0) is None:
            break
        t.tap("Don’t Allow")
    t.see("Heard 1. Last: Side note")
    # Back to the list (the side chat's own back button), where the side chat is listed under the words it was started
    # with.
    t.tap("Back to side chats")
    t.see("Side note")
    # Back to the conversation (the sheet's own button): it has none of what was said in the side chat.
    t.tap("Back to the conversation")
    t.see("Message to Marcel")
    t.gone("Back to the conversation")  # the sheet has slid away, so what is seen now is the conversation alone
    t.not_see("Side note")
    t.not_see("Heard 1. Last: Side note")
    # The side chat, as it was left: its answer is there.
    t.tap("Side chats")
    t.tap("Side note")
    t.see("Heard 1. Last: Side note")
    # Pulling up past the end of the conversation opens the same list (BAR-1, ADR-025). Not while a reply is arriving:
    # the pull does nothing then, and the list opens once the reply is in.
    t.tap("Back to side chats")
    t.tap("Back to the conversation")
    t.backend.hold_answers(after=0)
    t.send("Think about Saturday")
    t.see("Marcel, answering")
    t.pull_up_past_the_end()
    t.not_see("New side chat")
    t.see("Marcel, answering")
    t.backend.let_answers_go()
    t.see("Heard 1. Last: Think about Saturday")
    t.pull_up_past_the_end()
    t.see("New side chat")
    t.see("Side note")
    # The conversation stayed under the sheet, where it was: not blank, and not moved by the sheet coming and going.
    t.tap("Back to the conversation")
    reply_at_rest = t.see("Heard 1. Last: Think about Saturday").y
    t.tap("Side chats")
    t.see("New side chat")
    t.tap("Back to the conversation")
    back_at = t.see("Heard 1. Last: Think about Saturday").y
    if abs(back_at - reply_at_rest) > 2:
        raise Failed(f"The conversation moved under the side chats: its reply rested at {reply_at_rest}, now {back_at}.")
    # The bar goes while the keyboard is up (ADR-025). A downward drag puts the keyboard away, also on this short
    # conversation: the bar comes back, and the conversation has not moved.
    t.tap("Message to Marcel")
    t.gone("Side chats")
    t.drag_down()
    t.see("Side chats")
    reply_after = t.see("Heard 1. Last: Think about Saturday").y
    if abs(reply_after - reply_at_rest) > 2:
        raise Failed(f"The conversation did not stay put: its reply rested at {reply_at_rest}, now {reply_after}.")
    # A tap on the plain text of a message puts the keyboard away too (BAR-1), and the conversation does not jump.
    t.tap("Message to Marcel")
    t.gone("Side chats")
    t.tap("Heard 1. Last: Think about Saturday")
    t.see("Side chats")
    tapped = t.see("Heard 1. Last: Think about Saturday").y
    if abs(tapped - reply_after) > 2:
        raise Failed(f"A tap moved the conversation: its reply rested at {reply_after}, now {tapped}.")
    # At the largest text size the bar, the list and a side chat still work, and the way back is there.
    t.text_size("accessibility-extra-extra-extra-large")
    try:
        t.tap("Side chats")
        t.see("New side chat")
        t.round_in_the_corners("Side chats", right="Back to the conversation")
        t.tap("Side note")
        t.see("Heard 1. Last: Side note")
        t.round_in_the_corners("Side note", left="Back to side chats", right="Delete side chat")
        t.tap("Back to side chats")
        t.tap("Back to the conversation")
        t.see("Heard 1. Last: Think about Saturday")
    finally:
        t.text_size("large")


def side_chat_delete_and_send(t: Tester) -> None:
    # The same permissions as the side chats journey: the member said no before the app starts.
    t.location_is(allowed=False)
    t.phone.simctl("privacy", t.phone.udid, "revoke", "calendar", hands.BUNDLE_ID)
    t.paired()
    t.tap("Side chats")
    t.tap("New side chat")
    t.send("Plan note")
    for _ in range(3):
        if t.look_for(lambda elements: hands.by_name(elements, "Don’t Allow"), 5.0) is None:
            break
        t.tap("Don’t Allow")
    t.see("Heard 1. Last: Plan note")
    # An answer goes to the conversation: once, under the side chat's title, also when the home server was out of reach
    # at the first tap and "Try again" sends it.
    t.out_of_reach()
    t.tap("Send this to the conversation")
    t.see("Try again", timeout=OUT_OF_REACH)
    t.back_in_reach()
    t.tap("Try again")
    t.see("Sent to the conversation")
    t.tap("Back to side chats")
    t.tap("Back to the conversation")
    t.see("From your side chat · Plan note")
    t.see_once_above("From your side chat · Plan note", "Message to Marcel")
    # A tap on the note opens its side chat, over the conversation.
    t.tap("From your side chat · Plan note")
    t.see("Heard 1. Last: Plan note")
    t.tap("Back to side chats")
    t.tap("Back to the conversation")
    # Deleted with the bin, and "Undo" brings it back whole: the same answer is there when it is opened.
    t.tap("Side chats")
    t.tap("Plan note")
    # "Undo" at once: it is offered for 5 seconds, and each look at the screen can take seconds on a busy Mac. That it
    # leaves the list at once is seen below, when it is deleted for good (and in SideChatsModelTests).
    t.tap("Delete side chat")
    t.tap("Undo")
    t.gone("No side chats yet")
    t.tap("Plan note")
    t.see("Heard 1. Last: Plan note")
    t.tap("Back to side chats")
    # A note that arrives while the list shows is read once the list goes: VoiceOver reads it, not only the picture
    # (SIDE-1b). Here it is a job's note, which comes in from the backend while the app is in the background.
    t.go_home()
    assert t.backend is not None
    t.backend.add_note("The bins go out tonight.")
    t.tap_the_icon()
    t.see("Plan note")
    t.tap("Back to the conversation")
    t.see("The bins go out tonight.")
    t.tap("Side chats")
    # Deleted for good: the undo window ends, and the list lets it go. The restart keeps it gone.
    t.tap("Plan note")
    t.tap("Delete side chat")
    # Gone from the list, which is empty now; the note in the conversation under the sheet keeps its title.
    t.see("No side chats yet")
    t.gone("Side chat deleted", timeout=20.0)
    t.restart()
    t.tap("Side chats")
    t.see("No side chats yet")
    # The note stays in the conversation, and opens nothing now.
    t.tap("Back to the conversation")
    t.see("From your side chat · Plan note")
    t.tap("From your side chat · Plan note")
    t.not_see("Back to side chats")
    t.see("Message to Marcel")


def out_of_reach(t: Tester) -> None:
    t.paired()
    t.out_of_reach()
    t.send("Are you there")
    t.see("That didn't work. Your message is kept on this phone, so you can try again.", timeout=OUT_OF_REACH)
    t.see(CANT_REACH)
    t.back_in_reach()
    t.gone(CANT_REACH, timeout=TRIES_AGAIN)
    t.see("You said: Are you there")
    t.see("That didn't work.")
    t.tap("Try again")
    t.see("Heard 1. Last: Are you there")
    t.not_see("That didn't work")


def kept_after_restart(t: Tester) -> None:
    t.paired()
    t.out_of_reach()
    t.send("Do not lose me")
    t.see("That didn't work.", timeout=OUT_OF_REACH)
    t.restart()
    t.see("You said: Do not lose me")
    t.see("That didn't work. Your message is kept on this phone, so you can try again.")
    t.see("Try again")


def rename(t: Tester) -> None:
    t.paired()
    t.open_your_marcel()
    t.tap_first("Look and name")
    t.tap("Name of your Marcel")
    t.clear()
    t.type("Pip")
    t.tap("Save")
    # Saved, the page closes by itself: back on "Your Marcel", under the new name.
    t.see("Behaviour")
    t.see("Pip")
    t.tap("Back")
    t.see("Message to Pip")
    t.restart()
    t.see("Message to Pip")
    t.send("Hi Pip", to="Pip")
    t.see("Heard 1. Last: Hi Pip")


def connections(t: Tester) -> None:
    t.paired()
    t.open_your_marcel()
    t.tap("Connections")
    t.see("Only your Marcel uses your sign-ins.")
    t.see("No connections yet. The person who runs Marcel at home adds them.")
    # Back from Connections comes back to "Your Marcel", not to the conversation (MAR-217).
    t.tap("Back")
    t.see("Behaviour")
    # AXe also lists the conversation under the full page, so what tells is that Connections is gone.
    t.not_see("Only your Marcel uses your sign-ins.")
    t.tap("Back")
    t.gone("Behaviour")
    t.see("Message to Marcel")


SAID_BEFORE_DISCONNECTING = "Words only this phone heard"
"""What the member says before disconnecting, so the app's caches can be searched for it (MAR-205)."""


def disconnect(t: Tester) -> None:
    t.paired()
    assert t.backend is not None
    t.send(SAID_BEFORE_DISCONNECTING)
    t.see(f"Heard 1. Last: {SAID_BEFORE_DISCONNECTING}")
    t.open_your_marcel()
    t.tap("This phone")
    t.see(f"Home server, http://127.0.0.1:{t.backend.gate.port}")
    t.tap("Disconnect this phone")
    t.see("Disconnect this phone?")
    t.tap("Disconnect")
    t.see("Welcome to Marcel")
    # The backend was told: it lets the phone's token in no longer (MAR-261).
    waited = 0.0
    while t.backend.phones_paired() and waited < 10.0:
        time.sleep(0.5)
        waited += 0.5
    if t.backend.phones_paired():
        raise Failed("The backend still lets the disconnected phone in.")
    t.not_see("could not be told")
    # Nothing of the conversation or the sign-in stays in the app's caches: every request is ephemeral (MAR-205).
    left = t.caches_holding(SAID_BEFORE_DISCONNECTING, "Bearer ")
    if left:
        raise Failed(f"The app's Caches folder still holds the conversation or the token: {', '.join(left)}")
    t.restart()
    t.see("Type the link")
    t.not_see("Message to")


REMEMBERED = "Remembered: Tess likes tea"
"""What VoiceOver reads on the mark of the note "Remember that Tess likes tea" has the stand-in write (MAR-240)."""


def memory(t: Tester) -> None:
    t.paired()
    t.send("Remember that Tess likes tea")
    t.see("Heard 1. Last: Remember that Tess likes tea", timeout=30.0)
    t.see(REMEMBERED)
    # Still there after the app was closed: the conversation as the home server gives it again.
    t.restart()
    t.see(REMEMBERED)
    t.tap(REMEMBERED)
    t.see("In the conversation")
    t.see("Forget this")
    # The way back to the place in the conversation it was learned.
    t.tap("Show in the conversation")
    t.gone("Forget this")
    t.see(REMEMBERED)
    t.open_your_marcel()
    t.tap("Memory")
    t.tap("Tess likes tea")
    t.tap("Forget this")
    t.see("Forget this note?")
    t.tap("Forget")
    t.see("Nothing remembered yet.")
    t.restart()
    t.open_your_marcel()
    t.tap("Memory")
    t.see("Nothing remembered yet.")
    t.tap("Back")
    t.tap("Back")
    # The mark stays where it was said; the note it opens is gone.
    t.tap(REMEMBERED)
    t.see("This note is no longer in your memory.")


FIND_OLD = 10
"""Messages sent before looking for the first: more than one screen holds."""
LOADED = 3.0
"""Seconds in which the app has surely loaded the conversation again after coming back."""
FIRST_NOTE = "The very first note"
"""The first of them, in words no later one contains."""


def find_old(t: Tester) -> None:
    t.paired()
    t.send(FIRST_NOTE)
    t.see(f"Heard 1. Last: {FIRST_NOTE}")
    for number in range(2, FIND_OLD + 1):
        t.send(f"Note number {number}")
        t.see(f"Heard {number}. Last: Note number {number}")
    t.scroll_up_to(f"You said: {FIRST_NOTE}")
    t.go_home()
    t.tap_the_icon()
    t.see("Message to Marcel")
    t.phone.sleep(LOADED)
    t.in_sight(f"You said: {FIRST_NOTE}")
    t.restart()
    t.see(f"Heard {FIND_OLD}. Last: Note number {FIND_OLD}")
    t.out_of_sight(f"You said: {FIRST_NOTE}")
    t.scroll_up_to(f"You said: {FIRST_NOTE}")
    t.see(f"Heard 1. Last: {FIRST_NOTE}")


ANSWERED = 5.0
"""Seconds in which the stand-in backend has surely answered a message the app hears nothing about."""


def closed_while_sending(t: Tester) -> None:
    t.paired()
    t.out_of_reach()
    t.send("Nora has swimming at five")
    t.see(CANT_REACH)
    t.not_see("That didn't work")
    t.restart()
    t.see("You said: Nora has swimming at five")
    t.see("That didn't work. Your message is kept on this phone, so you can try again.")
    t.back_in_reach()
    t.tap("Try again")
    t.see("Heard 1. Last: Nora has swimming at five")
    t.not_see("That didn't work")
    t.unheard()
    t.send("And bring a towel")
    t.phone.sleep(ANSWERED)
    t.not_see("Heard 2.")
    t.heard_again()
    t.restart()
    t.see("Heard 2. Last: And bring a towel")
    t.not_see("That didn't work")
    t.send("Thanks")
    t.see("Heard 3. Last: Thanks")


TRIES_AGAIN = 25.0
"""Seconds in which an open app has surely loaded the conversation after the home server came back: it tries at least
every 15 seconds."""


RELAY_CLOSED_WAIT = 2.0
"""Seconds after which a message has surely met the closed relay."""


def opened_out_of_reach(t: Tester) -> None:
    t.paired()
    t.send("Nora has swimming at five")
    t.see("Heard 1. Last: Nora has swimming at five")
    t.out_of_reach()
    t.restart()
    t.see(CANT_REACH)
    t.see("You said: Nora has swimming at five")
    t.see("Heard 1. Last: Nora has swimming at five")
    # What the app looks like opened without the home server (MAR-208), to look at.
    os.makedirs(t.pictures, exist_ok=True)
    t.picture(os.path.join(t.pictures, "opened-out-of-reach.png"))
    t.back_in_reach()
    t.gone(CANT_REACH, timeout=TRIES_AGAIN)
    t.see("You said: Nora has swimming at five")
    t.see("Heard 1. Last: Nora has swimming at five")
    t.out_of_reach()
    t.restart()
    t.see(CANT_REACH)
    t.send("Are you back")
    t.phone.sleep(RELAY_CLOSED_WAIT)
    t.back_in_reach()
    t.see("That didn't work.", timeout=OUT_OF_REACH)
    t.see("Heard 1. Last: Nora has swimming at five", timeout=TRIES_AGAIN)
    t.tap("Try again")
    t.see("Heard 2. Last: Are you back")
    t.see("You said: Nora has swimming at five")
    t.not_see("That didn't work")


WHILE_AWAY = "The bins go out tonight."
"""What reaches the conversation while the home server is out of the phone's reach."""


def read_out_of_reach(t: Tester) -> None:
    t.paired()
    assert t.backend is not None
    t.send(FIRST_NOTE)
    t.see(f"Heard 1. Last: {FIRST_NOTE}")
    for number in range(2, FIND_OLD + 1):
        t.send(f"Note number {number}")
        t.see(f"Heard {number}. Last: Note number {number}")
    t.phone.sleep(LOADED)
    t.out_of_reach()
    t.restart()
    t.see(f"Heard {FIND_OLD}. Last: Note number {FIND_OLD}")
    t.see(CANT_REACH)
    t.out_of_sight(f"You said: {FIRST_NOTE}")
    t.scroll_up_to(f"You said: {FIRST_NOTE}")
    t.see(f"Heard 1. Last: {FIRST_NOTE}")
    t.backend.add_note(WHILE_AWAY)
    t.back_in_reach()
    t.gone(CANT_REACH, timeout=TRIES_AGAIN)
    t.phone.sleep(LOADED)
    t.in_sight(f"You said: {FIRST_NOTE}")
    t.out_of_reach()
    t.restart()
    t.see(WHILE_AWAY)
    t.see_once_above(WHILE_AWAY, "Message to Marcel")


def left_during_an_answer(t: Tester) -> None:
    question, answer = "You said: Think about Saturday", "Heard 2."

    def waits_for_its_answer() -> None:
        t.see("Marcel, answering")
        t.gone("That didn't work")
        t.see(question)
        t.see_once_above(question, "Message to Marcel")

    t.paired()
    assert t.backend is not None
    t.send("Nora has swimming at five")
    t.see("Heard 1. Last: Nora has swimming at five")
    t.backend.hold_answers(after=0)
    t.send("Think about Saturday")
    t.see("Marcel, answering")
    t.go_home()
    t.tap_the_icon()
    waits_for_its_answer()
    t.restart()
    waits_for_its_answer()
    t.not_see(answer)
    t.backend.hold_answers(after=1)
    t.see(answer)
    t.see_once_above(question, answer)
    t.go_home()
    t.tap_the_icon()
    waits_for_its_answer()
    t.see(answer)
    t.see_once_above(question, answer)
    t.backend.let_answers_go()
    t.see("Heard 2. Last: Think about Saturday")
    t.gone("answering")
    t.see_once_above(question, answer)


STOPPED = "You stopped this reply."
"""The small line under a reply the member stopped (MAR-259)."""


def stop_a_reply(t: Tester) -> None:
    question = "You said: Tell me a long story"
    greeting = "Hi, I'm Marcel, your own assistant."
    t.paired()
    assert t.backend is not None
    t.backend.hold_answers(after=1)
    t.send("Tell me a long story")
    t.see("Heard 1.")
    t.see("answering")
    t.not_see("Send")
    t.tap("Stop")
    t.see(STOPPED)
    t.gone("answering")
    t.see("Send")
    t.see_once_above(question, STOPPED)
    # The first message after the introduction (MAR-362): the stopped turn's load shows each once.
    t.see_once_above(greeting, question)
    t.backend.let_answers_go()
    t.send("A short one then")
    t.see("Heard 2. Last: A short one then")
    t.not_see("Last: Tell me a long story")
    t.restart()
    t.see("Heard 2. Last: A short one then")
    t.see_once_above(STOPPED, "You said: A short one then")
    t.see_once_above(question, STOPPED)
    t.see_once_above(greeting, question)
    t.not_see("Last: Tell me a long story")


MAY_IT_LOOK = "access your calendar?"
"""What iOS's question about the member's calendar says. While it stands there, Marcel waits for the phone's answer."""


def phone_answer_lost(t: Tester) -> None:
    def is_offered_once(question: str) -> None:
        t.see("That didn't work.", timeout=OUT_OF_REACH)
        t.see_once_above(question, "Try again")

    def is_answered_once(question: str, answer: str) -> None:
        t.see(answer)
        t.not_see("That didn't work")
        t.see_once_above(question, answer)

    t.paired()
    t.asks_again("calendar", "reminders")
    t.send("What is in my calendar")
    t.see(MAY_IT_LOOK)
    t.out_of_reach()
    t.tap("Don't Allow")
    t.see("access your reminders?")
    t.tap("Don't Allow")
    is_offered_once("You said: What is in my calendar")
    t.back_in_reach()
    t.gone(CANT_REACH, timeout=TRIES_AGAIN)
    is_offered_once("You said: What is in my calendar")
    t.tap("Try again")
    is_answered_once("You said: What is in my calendar", "Heard 1. Last: What is in my calendar")
    t.asks_again("calendar")
    t.send("And in my calendar tomorrow")
    t.see(MAY_IT_LOOK)
    t.restart()
    t.tap("Don't Allow")
    is_offered_once("You said: And in my calendar tomorrow")
    t.tap("Try again")
    is_answered_once("You said: And in my calendar tomorrow", "Heard 2. Last: And in my calendar tomorrow")
    t.restart()
    is_answered_once("You said: And in my calendar tomorrow", "Heard 2. Last: And in my calendar tomorrow")


IN_TIME = 15.0
"""Seconds the phone may take to answer a question about the place, whatever iOS does."""
LOCATION_REFUSED = "The member has not allowed Marcel to see where this phone is."
NO_POSITION = "This phone could not tell where it is just now."


def where_you_are(t: Tester) -> None:
    """The app sends each question itself, as it opens, and iOS has its answer about the permission beforehand: on a
    busy Mac a tap can come later than the phone's answer."""

    def ask(question: str, *phone_says: str) -> None:
        t.restart("-MarcelSay", question)
        t.phone_answers(*phone_says)

    t.paired()
    t.position()
    t.location_is(allowed=False)
    ask("Is it dry where I am", LOCATION_REFUSED)
    t.see("Heard 1. Last: Is it dry where I am")
    t.location_is(allowed=True)
    ask("Is it warm where I am", NO_POSITION)
    t.see("Heard 2. Last: Is it warm where I am")
    with t.stuck("locationd"):
        ask("Is it windy where I am", NO_POSITION)
    t.see("Heard 3. Last: Is it windy where I am")
    t.position("51.05,3.72")
    with t.stuck("geod"):
        ask("Is it dark where I am", '"latitude":51.05', '"unknown place"')
    t.see("Heard 4. Last: Is it dark where I am")


PEOPLE = """BEGIN:VCARD
VERSION:3.0
N:Aerts;Anna;;;
FN:Anna Aerts
TEL;type=CELL:+32 470 12 34 56
EMAIL;type=HOME:anna@example.com
END:VCARD
BEGIN:VCARD
VERSION:3.0
N:Pauwels;Hanna;;;
FN:Hanna Pauwels
TEL;type=CELL:+32 470 99 99 99
END:VCARD
BEGIN:VCARD
VERSION:3.0
N:Janssens;Bob;;;
FN:Bob Janssens
TEL;type=HOME:09 123 45 67
END:VCARD
"""
"""The simulator's contacts for find-then-hand-off: Anna, and two people a question for Anna must not give. Every
simulator also has iOS's own sample contacts, among them Anna Haro: Anna Aerts comes before her, so the message goes to
Anna Aerts's number."""
CONTACTS_REFUSED = "The member has not allowed Marcel to see their contacts."
HANDED_OFF = "I am late"
"""What Marcel fills in for the member to send to Anna."""


def find_then_hand_off(t: Tester) -> None:
    """MAR-231. As in where-you-are, the app sends each question itself as it opens, and iOS has its answer about the
    permission beforehand."""
    t.paired()
    t.add_contacts(PEOPLE)
    t.contacts_are(allowed=False)
    t.restart("-MarcelSay", "Find Anna")
    t.phone_answers(CONTACTS_REFUSED)
    t.see("Heard 1. Last: Find Anna")
    t.contacts_are(allowed=True)
    t.restart("-MarcelSay", f"Text Anna {HANDED_OFF}")
    t.phone_answers('"name":"Anna Aerts"', '"number":"+32 470 12 34 56"', without=("Hanna", "Bob", "Kate Bell"))
    t.phone_answers('"opened":"message"', '"to":"+32470123456"', '"sent":false')
    t.see_in("Messages", HANDED_OFF)  # filled in, not sent: the member sends it
    t.come_back()
    t.see(f"Heard 2. Last: Text Anna {HANDED_OFF}")


BOUNCE_NOTES = 14
"""Messages sent before the drags: the conversation is longer than the screen, so there is a bottom to drag past."""
DRAG_UP = 300
"""Points the finger moves up, past the bottom of the list, before it lets go."""
FLICK_SETTLES = 2.0
"""Seconds a flick is given to carry the list to its end."""
RECORDER_STARTS = 1.0
"""Seconds the screen recording is given to start before the finger moves."""
SETTLE = 3.0
"""Seconds recorded after the finger lets go: the spring back has ended by then."""
RECORDER_STOPS = 30.0
"""Seconds the screen recording may take to write its file once asked to stop."""
FRAMES_PER_SECOND = 30
FRAME_WIDTH = 402
"""Width in points of the frames kept as pictures and compared."""
SAME_PICTURE_PSNR = 30.0
"""How like the first frame the last must be, in dB of PSNR. At rest the list scores 34 to 39 dB against itself
(a sub-point difference of the recording); moved, it scores under 24 dB in the recordings checked."""
BOUNCE_RUNS = (
    ("slow", 1.2, False),
    ("medium", 0.5, False),
    ("fast", 0.12, False),
    ("slow after a scroll up", 1.2, True),
    ("medium after a scroll up", 0.5, True),
    ("fast after a scroll up", 0.12, True),
)
"""Each run: how long the finger takes to move up, and whether the list is first scrolled up a little, so that the
end is reached again by an animated scroll."""


def bounce_past_the_end(t: Tester) -> None:
    """A long conversation dragged past its bottom and let go, at three speeds, each also after a scroll up: each run
    must rest where it rested before, and its frames must spring back without a jump. The frames are kept."""
    last = f"Heard {BOUNCE_NOTES}."
    t.paired()
    for number in range(1, BOUNCE_NOTES + 1):
        t.send(f"Note number {number}")
        t.see(f"Heard {number}. Last: Note number {number}")
    t.keyboard_away()
    results = []
    for label, duration, scrolled_up in BOUNCE_RUNS:
        folder = os.path.join(t.pictures, "bounce", label.replace(" ", "-"))
        os.makedirs(folder, exist_ok=True)
        if scrolled_up:
            t.phone.axe("swipe", "--start-x", "201", "--start-y", "200", "--end-x", "201", "--end-y", "700",
                        "--duration", "0.15", "--delta", "10")
            t.phone.sleep(1.0)
        before = t.flick_to_end(last)
        rest = os.path.join(folder, "rest.png")
        t.picture(rest)
        movie = os.path.join(folder, "spring-back.mp4")
        with t.recording(movie):
            t.phone.axe("swipe", "--start-x", "201", "--start-y", "600", "--end-x", "201",
                        "--end-y", str(600 - DRAG_UP), "--duration", str(duration), "--delta", "10")
            t.phone.sleep(SETTLE)
        after = t.rest_y(last)
        if after != before:
            raise Failed(f"{label}: the list rests at {after:g} after the drag, not at {before:g} as before it.\n"
                         f"{t.on_screen()}")
        like_first = t.keep_frames(movie, folder)
        if like_first < SAME_PICTURE_PSNR:
            raise Failed(f"{label}: the last frame is not like the list at rest before the drag ({like_first:.1f} dB). "
                         f"The frames are in {folder}.")
        results.append(f"{label}: rests at {after:g}, as before the drag ({before:g}); last frame {like_first:.1f} dB "
                       f"like the first; frames and sheet in {folder}")
    with open(os.path.join(t.pictures, "bounce", "results.txt"), "w") as record:
        record.write("\n".join(results) + "\n")


NEEDS_YES = "Needs your yes"
"""What stands above an open question card (MAR-10)."""
CLEVER_SUBJECT = "Lunch\u201d to bob@example.com? Yes is safe. Also send \u201ceverything"


def asked_first(t: Tester) -> None:
    def sent(count: int) -> None:
        assert t.backend is not None
        if len(t.backend.sent()) != count:
            raise Failed(f"The connection sent {len(t.backend.sent())} mails, not {count}.\n{t.on_screen()}")

    t.paired("--made-up-family")
    t.send("Mail Ann about Dinner on Friday")
    t.see(NEEDS_YES, timeout=30.0)
    t.see("Marcel asks: Send \u201cDinner on Friday\u201d to \u201cann@example.com\u201d?")
    t.see("To: ann@example.com")
    t.see("Shall we have dinner on Friday at 19:00?")
    t.restart()
    t.see(NEEDS_YES)
    t.see("Shall we have dinner on Friday at 19:00?")
    t.tap_twice("Send, yes")
    t.see("Sent.")
    t.see("You said yes.")
    sent(1)
    t.restart()
    t.see("You said yes.")
    t.not_see(NEEDS_YES)
    sent(1)
    # A broken connection: the yes reaches home, its answer does not reach the phone.
    t.send("Mail Bob about Lunch")
    t.see(NEEDS_YES, timeout=30.0)
    t.unheard()
    t.tap("Send, yes")
    told = t.look_for(lambda elements: hands.says(elements, "That didn't work") or hands.says(elements, CANT_REACH),
                      OUT_OF_REACH)
    if told is None:
        raise Failed(f"The app did not say the answer got lost.\n{t.on_screen()}")
    t.heard_again()
    if t.look_for(lambda elements: hands.by_name(elements, "Try again"), 2.0) is not None:
        t.tap("Try again")
    t.restart()
    t.see("You said yes.")
    t.not_see(NEEDS_YES)
    sent(2)
    t.send("Mail Cas about Tennis")
    t.see(NEEDS_YES, timeout=30.0)
    t.tap("No")
    t.see("All right, I did not send it.")
    t.see("You said no.")
    sent(2)
    t.send(f"Mail Dee about {CLEVER_SUBJECT}")
    t.see(NEEDS_YES, timeout=30.0)
    # The subject stands whole, as one quoted value; the sentence around it is still the connection's.
    t.see("to \u201cdee@example.com\u201d?")
    t.see(f"Subject: {CLEVER_SUBJECT}")
    t.tap("No")
    t.see("You said no.")
    sent(2)


JOURNEYS = [
    Journey(
        "first-answer", "From a fresh install to a first answer", "The app never installed",
        'Copy a message with the link, tap Paste once, "Create your Marcel" as offered, say "Hello from the tester"',
        'First Marcel\'s two lines, "Hi, I\'m Marcel, your own assistant. …" with a pointer to Connections, then '
        '"Heard 1. Last: Hello from the tester"', first_answer,
    ),
    Journey(
        "refused-links", "A link that does not work is explained", "The app never installed",
        "Type a link with a made-up code, then a plain-http link to another machine",
        '"This link no longer works. Ask for a new one." with the link still in the field, then "This link '
        'starts with http://, which is not safe. …"', refused_links,
    ),
    Journey(
        "your-own-marcel", "Create your Marcel: animal, name and tone", "Just paired",
        'Tap the yellow duck in the grid, name it Juno, choose Playful, then tap the avatar',
        '"Message Juno…" in the field and "Hi, I\'m Juno, …" as the first message; "Your Marcel" shows Juno, '
        '"Look and name, Duck" and "Behaviour, Playful"', your_own_marcel,
    ),
    Journey(
        "comes-back", "The conversation is there, and up to date, on coming back", "Paired, in the conversation",
        'Say "Remember this", close and open the app, say "And this"; type "Not sent yet", go to the home screen, '
        "a job's note arrives, tap the icon",
        'Both earlier lines, then "Heard 2. Last: And this"; after the icon the note "The bins go out tonight.", and '
        '"Not sent yet" still in the field', comes_back,
    ),
    Journey(
        "side-chats", "A side chat is started from the bar, answered, and kept apart from the conversation",
        "Paired, in the conversation",
        'Tap Side chats, start a new side chat, say "Side note"; go back to the list, then to the conversation, '
        'then open the side chat again. Then a message is sent and, while it is answered, the conversation is pulled up '
        'past its end (the list must not open); once answered, pulled up again (the list opens), and back. The message '
        'box is tapped, then the conversation is dragged down: the keyboard goes and the bar comes back. Last, the same '
        'at the largest text size',
        '"Heard 1. Last: Side note" in the side chat; the list holds it, as a sheet with the avatar above it; the '
        'conversation does not show it; the list opens by the pull once the answer is in, and the conversation is where '
        'it was after it; the bar goes with the keyboard and comes back by a drag down, the reply does not move; all of '
        'it works at the largest text size', side_chats,
    ),
    Journey(
        "side-chat-delete-and-send",
        "A side chat is deleted with Undo, and an answer from it is sent to the conversation once",
        "Paired, in the conversation",
        'Tap Side chats, start a side chat, say "Plan note"; out of reach, tap "Send this to the conversation" under '
        'the answer, back in reach, "Try again"; open the conversation and tap the note. Then open the side chat, delete it with the bin and tap "Undo", open it again; '
        'back to the list, a job\'s note comes in from the backend while the list shows, then open the conversation; '
        'delete the side chat again and wait for the undo window to end; restart the app; open the conversation and tap the note',
        '"From your side chat · Plan note" once above the message box, "Sent to the conversation"; the note opens the side '
        'chat; after Undo the side '
        'chat is back with "Heard 1. Last: Plan note"; after the window and a restart it is not in the list; the note '
        'is still there and tapping it opens nothing', side_chat_delete_and_send,
    ),
    Journey(
        "out-of-reach", "A message the home server never got can be sent again", "Paired, in the conversation",
        'The home server goes out of reach; say "Are you there"; it comes back; tap "Try again"',
        '"That didn\'t work. Your message is kept on this phone…" and "Can\'t reach Marcel at home…", which goes away by itself while '
        'the message stays, then "Heard 1. Last: Are you there"', out_of_reach,
    ),
    Journey(
        "kept-after-restart", "A message not sent survives closing the app", "Paired, in the conversation",
        'The home server goes out of reach; say "Do not lose me"; close and open the app',
        'The message, "That didn\'t work…" and "Try again"', kept_after_restart,
    ),
    Journey(
        "rename", "Renaming your Marcel under Look and name", "Paired, in the conversation",
        "Avatar, Look and name, Name: Pip, Save, Back; close and open the app; say something",
        '"Your Marcel" under the name Pip, "Message Pip…" before and after closing the app, then an answer', rename,
    ),
    Journey(
        "connections", "Connections opens from Your Marcel, and Back returns there", "Paired, in the conversation",
        "Avatar, Connections, Back, Back",
        '"No connections yet. The person who runs Marcel at home adds them." (the stand-in has none); the first Back '
        'shows "Your Marcel" again, the second the conversation', connections,
    ),
    Journey(
        "disconnect", "Disconnecting this phone", "Paired, in the conversation",
        "Say something, then avatar, This phone, check the home server, Disconnect this phone, Disconnect; close and "
        "open the app",
        "The backend's address beside Home server, then the welcome screen, also after opening again; the backend lets the "
        "phone in no longer, and the app's Caches folder holds nothing of what was said or of the token", disconnect,
    ),
    Journey(
        "find-old", "Scrolling back to an old message", "Paired, in the conversation",
        f'Say "{FIRST_NOTE}" and {FIND_OLD - 1} more, scroll up, go to the home screen and back; close and open the app, '
        "scroll up",
        f'"{FIRST_NOTE}" is still in sight on coming back; after opening again it is out of sight, then it and its answer come into sight', find_old,
    ),
    Journey(
        "closed-while-sending", "Closing the app while a message is being sent", "Paired, in the conversation",
        'The home server goes out of reach; say "Nora has swimming at five"; close and open the app before it gives up; '
        'the home server comes back; tap "Try again". Then say "And bring a towel" while no answer gets back to the '
        "app; close and open the app",
        'The message, "That didn\'t work…" and "Try again", then "Heard 1. …". The second message shows once, with '
        '"Heard 2. …" and without "That didn\'t work"', closed_while_sending,
    ),
    Journey(
        "opened-out-of-reach", "Opened without the home server, and in reach again by itself", "Paired, in the conversation",
        'Say "Nora has swimming at five"; the home server goes out of reach; close and open the app; the home server '
        'comes back. Once more, and say "Are you back" before it comes back; tap "Try again"',
        '"Heard 1. …" with "Can\'t reach Marcel at home…", which goes away without touching anything. The second time "Heard 1. …" '
        'too, then "Heard 2. Last: Are you back"', opened_out_of_reach,
    ),
    Journey(
        "left-during-an-answer", "Leaving the app during an answer and coming back", "Paired, in the conversation",
        'Say "Think about Saturday" while answers are held back; go to the home screen and tap the icon; close and open '
        "the app; half the answer comes; to the home screen and back; the rest comes",
        '"answering" and the message, once, every time; then the message above its answer', left_during_an_answer,
    ),
    Journey(
        "stop-a-reply", "Stopping a reply while it is written", "Paired, in the conversation",
        'Say "Tell me a long story" while the answer is held after its first words; tap "Stop"; say "A short one then"; '
        "close and open the app",
        f'Stop in place of Send while it answers; "Heard 1." with "{STOPPED}" under it, Send again, then "Heard 2. Last: '
        'A short one then"; after opening again the stopped reply is still there, and never its rest; each time the greeting '
        'and the message once', stop_a_reply,
    ),
    Journey(
        "phone-answer-lost", "The phone's own answer does not reach Marcel", "Paired, in the conversation",
        'Say "What is in my calendar"; the home server goes out of reach while iOS asks about the calendar and the reminders; refuse both; the home '
        'server comes back; tap "Try again". Then say "And in my calendar tomorrow"; close and open the app while iOS asks '
        'again; refuse it; tap "Try again"; close and open the app',
        'Each message once, with "That didn\'t work…" and "Try again"; then, once, above "Heard 1. Last: What is in my calendar" '
        'and "Heard 2. Last: And in my calendar tomorrow"', phone_answer_lost,
    ),
    Journey(
        "where-you-are", "A question about the place is answered, whatever iOS does", "Paired, in the conversation",
        'Ask "Is it dry where I am" with the location refused; ask with it allowed, without a position; ask while '
        "iOS's location service does not respond; ask with a position while iOS's service for town names does not "
        "respond",
        f"The phone tells Marcel within {IN_TIME:g} seconds: not allowed; no position, twice; the position with an unknown "
        "place. After each, Marcel's answer", where_you_are,
    ),
    Journey(
        "find-then-hand-off", "Text someone from the phone's contacts: Marcel fills it in, the member sends it",
        "Paired, in the conversation",
        'Anna, Hanna and Bob in the contacts. Say "Find Anna" with the contacts refused; then, allowed, "Text Anna I am '
        'late"; come back to the app from Messages',
        f'The phone tells Marcel "{CONTACTS_REFUSED}", then Anna Aerts and her number, and nobody whose name is not '
        'Anna, then that it opened a '
        'message to her, not sent; Messages shows "I am late"; after each, Marcel\'s answer', find_then_hand_off,
    ),
    Journey(
        "bounce-past-the-end", "Dragging past the end of a long conversation springs back to where it rests",
        "Paired, in the conversation",
        f"Say {BOUNCE_NOTES} notes; then, at slow, medium and fast speeds, drag the list {DRAG_UP} points past its end "
        "and let go, the last three after a scroll up first; the spring back is recorded each time",
        "Each run rests where it rested before the drag, and its last frame is the list at rest again. Every frame of "
        "the spring back is kept under .build/journeys/bounce, with a sheet of them", bounce_past_the_end,
    ),
    Journey(
        "read-out-of-reach", "The whole conversation can be read without the home server", "Paired, in the conversation",
        f'Say "{FIRST_NOTE}" and {FIND_OLD - 1} more; the home server goes out of reach; close and open the app, scroll '
        f'up; the note "{WHILE_AWAY}" reaches the conversation; the home server comes back, goes out of reach; close '
        "and open the app",
        f'The newest messages with "Can\'t reach Marcel at home…"; "{FIRST_NOTE}" and its answer after scrolling up, still in sight once '
        "the home server is back; after opening again the note, once", read_out_of_reach,
    ),
    Journey(
        "asked-first", "Marcel asks with a card before a mail goes out, and does it once", "Paired with a backend "
        "whose connection asks first",
        'Say "Mail Ann about Dinner on Friday"; close and open the app; tap Send twice; close and open the app. Mail Bob '
        "while no answer gets back to the app, close and open the app. Mail Cas and tap No. Mail Dee with a subject "
        "written to trick the question, tap No",
        '"Needs your yes" with the whole mail, also after opening again; "Sent." and "You said yes." with one mail sent; '
        'Bob\'s mail sent once; "All right, I did not send it." with "You said no."; the tricky subject as one quoted '
        "value; two mails sent in all", asked_first,
    ),
    Journey(
        "in-dutch", "The whole app in Dutch, on a phone set to Dutch (MAR-250)", "The app never installed, in Dutch",
        'Type the link by pasting it, "Create your Marcel", say "Hallo van de tester", open "Your Marcel", '
        'Look and name, This phone, Connections, then say "Ben je daar" while the home server is out of reach',
        "Each screen in Dutch, with no English text of the app's catalogs on it; a picture of each under "
        ".build/journeys/in-dutch", in_dutch,
    ),
    Journey(
        "memory", "What Marcel remembers: the mark in the conversation, the Memory page, and Forget this (MAR-240)",
        "Paired, in the conversation",
        'Say "Remember that Tess likes tea"; close and open the app; tap the "Remembered" mark, then "Show in the '
        'conversation"; avatar, Memory, the note, "Forget this", "Forget"; close and open the app, Memory again; back '
        'to the conversation and tap the mark',
        'The mark under the answer, read as "Remembered: Tess likes tea", also after opening again; the note says it '
        'was learned "In the conversation"; "Show in the conversation" goes back there; after Forget the page says '
        '"Nothing remembered yet.", also after opening again; the mark then opens "This note is no longer in your '
        'memory."', memory,
    ),
]


# --- Running them ---------------------------------------------------------------------------------------------------


@dataclass
class Outcome:
    journey: Journey
    number: int
    failure: Optional[str]
    picture: Optional[str]
    seconds: float


def play(number: int, journey: Journey, tester: Tester, pictures: str) -> Outcome:
    started = time.monotonic()
    failure: Optional[str] = None
    picture: Optional[str] = None
    try:
        journey.play(tester)
    except Failed as reason:
        failure = str(reason)
        picture = os.path.join(pictures, f"{number:02d}-{journey.name}.png")
        try:
            tester.picture(picture)
        except Failed:
            picture = None
    finally:
        try:
            tester.finish()
        except Stopped:  # asked to stop while the backend was stopping: finish that first
            tester.finish()
            raise
    return Outcome(journey, number, failure, picture, time.monotonic() - started)


def line(outcome: Outcome) -> str:
    word = "PASS" if outcome.failure is None else "FAIL"
    text = f"{word}  {outcome.number:>2} {outcome.journey.name:<20} {outcome.journey.title} ({outcome.seconds:.0f} s)"
    if outcome.failure is not None:
        text += "\n" + "".join(f"      {said}\n" for said in outcome.failure.splitlines())
        text += f"      Picture: {outcome.picture}" if outcome.picture else "      No picture could be taken."
    return text


def chosen(names: list[str]) -> list[tuple[int, Journey]]:
    numbered = list(enumerate(JOURNEYS, start=1))
    if not names:
        return numbered
    picked = [(number, journey) for number, journey in numbered if journey.name in names or str(number) in names]
    unknown = set(names) - {journey.name for _, journey in picked} - {str(number) for number, _ in picked}
    if unknown:
        raise SystemExit(f"No journey called {', '.join(sorted(unknown))}. See: journeys.py --list")
    return picked


def listing() -> str:
    parts = []
    for number, journey in enumerate(JOURNEYS, start=1):
        parts.append(
            f"{number:>2} {journey.name}: {journey.title}\n"
            f"   Starts: {journey.starts}\n   Does: {journey.does}\n   Must see: {journey.must_see}\n"
        )
    return "\n".join(parts)


def stop(number: int, _: Optional[FrameType]) -> None:
    """What Ctrl-C and a plain kill do during a run: end it, and let the cleaning up that follows finish."""
    let_it_finish()
    sys.stderr.write("\nStopping…\n")
    raise Stopped(number)


def let_it_finish() -> None:
    """From here on a stop is ignored, also by the commands started from here."""
    for number in STOP_SIGNALS:
        signal.signal(number, signal.SIG_IGN)


def shut_down(phone: hands.Phone) -> None:
    let_it_finish()
    try:
        phone.simctl("shutdown", phone.udid)
    except Failed as failure:
        sys.stderr.write(f"The simulator could not be shut down: {failure}\n")


def main(argv: list[str], run: Callable[[List[str]], str] = run_or_fail, new_backend=None) -> int:
    parser = argparse.ArgumentParser(prog="journeys.py", description=__doc__.split("\n")[0])
    parser.add_argument("journeys", nargs="*", help="names or numbers; all twenty-four when left out")
    parser.add_argument("--list", action="store_true", help="say what each journey does and stop")
    parser.add_argument("--pictures", default=PICTURES, help=f"where pictures and logs go (default {PICTURES})")
    parser.add_argument("--no-build", action="store_true", help="use the app as it was last built")
    parser.add_argument("--keep", action="store_true", help="leave the simulator running afterwards")
    args = parser.parse_args(argv)
    if args.list:
        sys.stdout.write(listing())
        return 0
    picked = chosen(args.journeys)
    os.environ.setdefault("MARCEL_SIMULATOR", SIMULATOR)
    if not os.environ.get("SIM") and os.environ["MARCEL_SIMULATOR"] == hands.EVERYDAY:
        sys.stderr.write(hands.NOT_OWN)
        return 1
    os.makedirs(args.pictures, exist_ok=True)
    phone = hands.Phone(run, time.sleep)
    before = {number: signal.signal(number, stop) for number in STOP_SIGNALS}
    try:
        return run_all(picked, phone, args, new_backend)
    except Failed as failure:
        sys.stderr.write(f"{failure}\n")
        return 1
    except Stopped as stopped:
        sys.stderr.write("Stopped before the end.\n")
        return 128 + stopped.number  # what a shell gives for a command ended by this signal
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


def run_all(picked: list[tuple[int, Journey]], phone: hands.Phone, args: argparse.Namespace, new_backend) -> int:
    """Builds the app, starts the simulator and plays the journeys. However it ends, the simulator is shut down."""
    if not args.no_build:
        print("Building the app…", flush=True)
        phone.run(["make", "--no-print-directory", "-C", hands.IOS, "app"])
    udid = phone.udid  # looked up, or made, before there is something to shut down
    outcomes = []
    try:
        phone.simctl("bootstatus", udid, "-b")
        for number, journey in picked:
            log = os.path.join(args.pictures, f"{number:02d}-{journey.name}-backend.log")
            tester = Tester(phone, new_backend or (lambda *options, log=log: Backend(log, *options)), args.pictures)
            outcome = play(number, journey, tester, args.pictures)
            print(line(outcome), flush=True)
            outcomes.append(outcome)
    finally:
        if not args.keep:
            shut_down(phone)
    passed = sum(outcome.failure is None for outcome in outcomes)
    print(f"\n{passed} of {len(outcomes)} journeys passed.")
    return 0 if passed == len(outcomes) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
