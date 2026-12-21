"""The sixteen fixed journeys: what a member does most with the app, and what would hurt most when broken (APP-TEST-1).

Each journey starts the app in a simulator of its own, against a stand-in backend of its own (the real marcel-agent
with the tests' scripted model, src/agent/tests/support/stand_in_backend.py), taps and types through hands.py, and
checks what must be on screen. A journey that fails leaves a picture of the screen. See docs/testing-the-app.md.

    python3 src/ios/scripts/journeys.py                  all sixteen
    python3 src/ios/scripts/journeys.py comes-back       one or more, by name or number
    python3 src/ios/scripts/journeys.py --list           what each one does

Between the app and the backend sits a gate: a small relay this script can close, so the home server is out of reach
for the app while the backend keeps its data, and open again. It can also keep the answers back: the backend gets what
the app says, and the app does not know.
"""

from __future__ import annotations

import argparse
import os
import shutil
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
NOTIFICATIONS = "Would Like to Send You Notifications"
"""What iOS's question about notifications says."""
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)
"""Ctrl-C and a plain kill."""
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

    def __init__(self, log: str) -> None:
        self.folder = tempfile.mkdtemp(prefix="marcel-journey-")
        self.port = free_port()
        self.log = log
        command = ["uv", "run", "python", "-m", "tests.support.stand_in_backend", "--port", str(self.port)]
        with open(log, "w") as out:
            self.process = subprocess.Popen(
                [*command, "--folder", self.folder], cwd=AGENT, stdout=out, stderr=subprocess.STDOUT,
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

    def __init__(self, phone: hands.Phone, backend: Callable[[], Backend]) -> None:
        self.phone = phone
        self._new_backend = backend
        self.backend: Optional[Backend] = None

    # The app

    def fresh_install(self, *arguments: str) -> None:
        """The app as on a phone that never had it, started with these arguments."""
        self.phone.simctl("uninstall", self.phone.udid, hands.BUNDLE_ID)
        self.phone.simctl("install", self.phone.udid, hands.APP)
        self.phone.simctl("launch", self.phone.udid, hands.BUNDLE_ID, *APP_ARGUMENTS, *arguments)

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

    def start_backend(self) -> Backend:
        self.backend = self._new_backend()
        return self.backend

    def paired(self) -> None:
        """A fresh install, paired with a new stand-in backend, through "Create your Marcel" as it is offered, and
        in the conversation."""
        backend = self.start_backend()
        self.fresh_install("-MarcelPairingLink", backend.pairing_link)
        self.tap("This is my Marcel")
        self.tap("Continue")
        self.tap("Start talking")
        self.see("Message to Marcel")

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

    def tap_first(self, start: str, timeout: float = 10.0) -> str:
        """Taps the first element whose label starts with `start`, and gives back the rest of its label."""
        found = self._tap(
            lambda elements: next((element for element in elements if element.label.startswith(start)), None),
            f'that starts with "{start}"', timeout,
        )
        return found.label[len(start):]

    def open_sheet(self, name: str = "Marcel") -> None:
        """Taps the avatar at the top of the conversation: the button with the assistant's name."""

        def avatar(elements: list[hands.Element]) -> Optional[hands.Element]:
            buttons = (element for element in elements if element.kind == "Button")
            return next((button for button in buttons if button.label.split(",")[0] == name), None)

        self._tap(avatar, f'"{name}", the avatar,', 10.0)
        self.see("Disconnect this phone")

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

    def phone_answers(self, *parts: str) -> None:
        """The phone tells the backend all of this, within IN_TIME seconds by the clock. Does not look at the screen:
        on a busy Mac one look can take longer than that."""
        assert self.backend is not None
        started = time.monotonic()
        while (said := self.backend.phone_said()) is None:
            if time.monotonic() - started > IN_TIME:
                raise Failed(f"The phone had not answered Marcel after {IN_TIME:g} s.")
            self.phone.sleep(LOOK_AT_THE_FILE)
        if not all(part in said for part in parts):
            raise Failed(f"The phone told Marcel {said}, without {' and '.join(parts)}.")

    def not_see(self, words: str) -> None:
        elements, _ = self.phone.screen()
        if hands.says(elements, words) is not None:
            raise Failed(f'"{words}" is on screen and should not be.\n{self.on_screen()}')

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

    def finish(self) -> None:
        if self.backend is not None:
            self.backend.stop()
            self.backend = None


TOP = 160
BOTTOM = 874
"""The height of the simulator's screen (an iPhone 17), in points."""
"""Where the avatar and the blurred band at the top of the conversation end, in points from the top of the screen."""


# --- The fifteen journeys -------------------------------------------------------------------------------------------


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
    t.tap("Paste the link")
    t.tap("Link to your family's Marcel")
    t.type(backend.pairing_link)
    t.tap("Connect")
    t.see("Step 1 of 3")
    t.tap("This is my Marcel")
    t.tap("Continue")
    t.tap("Start talking")
    t.send("Hello from the tester")
    t.see("You said: Hello from the tester")
    t.see("Heard 1. Last: Hello from the tester")


def refused_links(t: Tester) -> None:
    backend = t.start_backend()
    used = backend.pairing_link.rsplit("#", 1)[0] + "#made-up-code"
    t.fresh_install()
    t.tap("Paste the link")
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
    animal = t.tap_first("Take the ")
    t.see(f"A {animal}")
    t.tap("This is my Marcel")
    t.tap("Name of your Marcel")
    t.clear()
    t.type("Juno")
    t.tap("Continue")
    t.see("How should Juno talk?")
    t.tap("Playful.")
    t.tap("Start talking")
    t.see("Message to Juno")
    t.open_sheet("Juno")
    t.tap("Settings, Avatar, name and tone")
    t.see(f"Avatar, {animal.capitalize()}")
    t.see("Name, Juno")
    t.see("Tone, Playful")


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
    t.tap("New side chat")
    t.send("Side note")
    # The answer may ask the phone for its location and calendar; iOS asks the member first, and the member says no.
    for _ in range(3):
        if t.look_for(lambda elements: hands.by_name(elements, "Don’t Allow"), 5.0) is None:
            break
        t.tap("Don’t Allow")
    t.see("Heard 1. Last: Side note")
    # Back to the list (the sheet's own back button), where the side chat is listed under the words it was started with.
    t.tap("Back to side chats")
    t.see("Side note")
    # The conversation is where it was left, and has none of what was said in the side chat.
    t.tap("Conversation")
    t.see("Message to Marcel")
    t.not_see("Side note")
    t.not_see("Heard 1. Last: Side note")
    # The side chat, as it was left: its answer is there.
    t.tap("Side chats")
    t.tap("Side note")
    t.see("Heard 1. Last: Side note")
    # Pulling up past the end of the conversation opens the same list (BAR-1, ADR-025). Not while a reply is arriving:
    # the pull does nothing then, and the list opens once the reply is in.
    t.tap("Back to side chats")
    t.tap("Conversation")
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
    # The bar goes while the keyboard is up (ADR-025). A downward drag puts the keyboard away, also on this short
    # conversation: the bar comes back, and the conversation has not moved.
    t.tap("Conversation")
    reply_at_rest = t.see("Heard 1. Last: Think about Saturday").y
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
    # An answer goes to the conversation: once, under the side chat's title.
    t.tap("Send this to the conversation")
    t.see("Sent to the conversation")
    t.tap("Back to side chats")
    t.tap("Conversation")
    t.see("From your side chat · Plan note")
    t.see_once_above("From your side chat · Plan note", "Message to Marcel")
    # Deleted with the bin, and "Undo" brings it back whole: the same answer is there when it is opened.
    t.tap("Side chats")
    t.tap("Plan note")
    t.tap("Delete side chat")
    t.gone("Plan note")
    t.see("Side chat deleted")
    t.tap("Undo")
    t.see("Plan note")
    t.tap("Plan note")
    t.see("Heard 1. Last: Plan note")
    t.tap("Back to side chats")
    # A note that arrives while the list shows is read once the conversation shows again: VoiceOver reads it, not only
    # the picture (SIDE-1b). Here it is a job's note, which comes in from the backend while the app is in the background.
    t.go_home()
    assert t.backend is not None
    t.backend.add_note("The bins go out tonight.")
    t.tap_the_icon()
    t.see("Plan note")
    t.tap("Conversation")
    t.see("The bins go out tonight.")
    t.tap("Side chats")
    # Deleted for good: the undo window ends, and the list lets it go. The restart keeps it gone.
    t.tap("Plan note")
    t.tap("Delete side chat")
    t.gone("Side chat deleted", timeout=20.0)
    t.restart()
    t.tap("Side chats")
    t.gone("Plan note")
    # The note stays in the conversation, and opens nothing now.
    t.tap("Conversation")
    t.see("From your side chat · Plan note")
    t.tap("From your side chat · Plan note")
    t.not_see("Back to side chats")
    t.see("Message to Marcel")


def out_of_reach(t: Tester) -> None:
    t.paired()
    t.out_of_reach()
    t.send("Are you there")
    t.see("That didn't work. Your message is kept on this phone, so you can try again.", timeout=OUT_OF_REACH)
    t.see("Marcel, out of reach")
    t.back_in_reach()
    t.gone("out of reach", timeout=TRIES_AGAIN)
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


def rename_in_settings(t: Tester) -> None:
    t.paired()
    t.open_sheet()
    t.tap("Settings, Avatar, name and tone")
    t.tap("Name, Marcel")
    t.tap("Name of your Marcel")
    t.clear()
    t.type("Pip")
    t.tap("Save")
    t.see("Name, Pip")
    t.tap("Back")
    t.see("Message to Pip")
    t.restart()
    t.see("Message to Pip")
    t.send("Hi Pip", to="Pip")
    t.see("Heard 1. Last: Hi Pip")


def connections(t: Tester) -> None:
    t.paired()
    t.open_sheet()
    t.see("Connections, Your sign-ins")
    t.tap("Connections, Your sign-ins")
    t.see("Only your Marcel uses your sign-ins.")
    t.see("No connections yet. The person who runs Marcel at home adds them.")
    t.tap("Back")
    t.see("Message to Marcel")


def disconnect(t: Tester) -> None:
    t.paired()
    assert t.backend is not None
    t.open_sheet()
    t.see(f"This phone, http://127.0.0.1:{t.backend.gate.port}")
    t.tap("Disconnect this phone, You need a new link to connect again")
    t.see("Disconnect this phone?")
    t.tap("Disconnect")
    t.see("Welcome to Marcel")
    t.restart()
    t.see("Paste the link")
    t.not_see("Message to")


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
    t.see("Marcel, out of reach")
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
    t.see("Marcel, out of reach")
    t.back_in_reach()
    t.see("You said: Nora has swimming at five", timeout=TRIES_AGAIN)
    t.see("Heard 1. Last: Nora has swimming at five")
    t.not_see("out of reach")
    t.out_of_reach()
    t.restart()
    t.see("Marcel, out of reach")
    t.send("Are you back")
    t.phone.sleep(RELAY_CLOSED_WAIT)
    t.back_in_reach()
    t.see("That didn't work.", timeout=OUT_OF_REACH)
    t.see("Heard 1. Last: Nora has swimming at five", timeout=TRIES_AGAIN)
    t.tap("Try again")
    t.see("Heard 2. Last: Are you back")
    t.see("You said: Nora has swimming at five")
    t.not_see("That didn't work")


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


MAY_IT_LOOK = "full access to your Calendar"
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
    t.see("access your Reminders")
    t.tap("Don't Allow")
    is_offered_once("You said: What is in my calendar")
    t.back_in_reach()
    t.gone("out of reach", timeout=TRIES_AGAIN)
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


JOURNEYS = [
    Journey(
        "first-answer", "From a fresh install to a first answer", "The app never installed",
        'Paste the link, "Create your Marcel" as offered, say "Hello from the tester"',
        '"Heard 1. Last: Hello from the tester"', first_answer,
    ),
    Journey(
        "refused-links", "A link that does not work is explained", "The app never installed",
        "Paste a link with a made-up code, then a plain-http link to another machine",
        '"This link no longer works. Ask for a new one." with the link still in the field, then "This link '
        'starts with http://, which is not safe. …"', refused_links,
    ),
    Journey(
        "your-own-marcel", "Create your Marcel: animal, name and tone", "Just paired",
        'Take the gold duck, name it Juno, choose Playful, then open Settings',
        '"Message Juno…" in the field; Settings shows that animal, Juno and Playful', your_own_marcel,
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
        'past its end (the list must not open); once answered, pulled up again (the list opens). The message box is '
        'tapped, then the conversation is dragged down: the keyboard goes and the bar comes back',
        '"Heard 1. Last: Side note" in the side chat; the list holds it; the conversation does not show it; the list '
        'opens by the pull once the answer is in; the bar goes with the keyboard and comes back by a drag down, the reply '
        'does not move', side_chats,
    ),
    Journey(
        "side-chat-delete-and-send",
        "A side chat is deleted with Undo, and an answer from it is sent to the conversation once",
        "Paired, in the conversation",
        'Tap Side chats, start a side chat, say "Plan note"; tap "Send this to the conversation" under the answer; '
        'open the conversation. Then open the side chat, delete it with the bin and tap "Undo", open it again; '
        'back to the list, a job\'s note comes in from the backend while the list shows, then open the conversation; '
        'delete the side chat again and wait for the undo window to end; restart the app; open the conversation and tap the note',
        '"From your side chat · Plan note" once above the message box, "Sent to the conversation"; after Undo the side '
        'chat is back with "Heard 1. Last: Plan note"; after the window and a restart it is not in the list; the note '
        'is still there and tapping it opens nothing', side_chat_delete_and_send,
    ),
    Journey(
        "out-of-reach", "A message the home server never got can be sent again", "Paired, in the conversation",
        'The home server goes out of reach; say "Are you there"; it comes back; tap "Try again"',
        '"That didn\'t work. Your message is kept on this phone…" and "out of reach", which goes away by itself while '
        'the message stays, then "Heard 1. Last: Are you there"', out_of_reach,
    ),
    Journey(
        "kept-after-restart", "A message not sent survives closing the app", "Paired, in the conversation",
        'The home server goes out of reach; say "Do not lose me"; close and open the app',
        'The message, "That didn\'t work…" and "Try again"', kept_after_restart,
    ),
    Journey(
        "rename-in-settings", "Renaming your Marcel in Settings", "Paired, in the conversation",
        "Avatar, Settings, Name: Pip, Save, Back; close and open the app; say something",
        '"Name, Pip", "Message Pip…" before and after closing the app, then an answer', rename_in_settings,
    ),
    Journey(
        "connections", "The connections screen opens", "Paired, in the conversation",
        "Avatar, Connections, Back",
        '"No connections yet. The person who runs Marcel at home adds them." (the stand-in has none)', connections,
    ),
    Journey(
        "disconnect", "Disconnecting this phone", "Paired, in the conversation",
        "Avatar, check This phone, Disconnect this phone, Disconnect; close and open the app",
        "The backend's address under This phone, then the welcome screen, also after opening again", disconnect,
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
        "opened-out-of-reach", "The conversation comes back by itself with the home server", "Paired, in the conversation",
        'Say "Nora has swimming at five"; the home server goes out of reach; close and open the app; the home server '
        'comes back. Once more, and say "Are you back" before it comes back; tap "Try again"',
        '"out of reach", then "Heard 1. …" without touching anything. The second time "Heard 1. …" too, then '
        '"Heard 2. Last: Are you back"', opened_out_of_reach,
    ),
    Journey(
        "left-during-an-answer", "Leaving the app during an answer and coming back", "Paired, in the conversation",
        'Say "Think about Saturday" while answers are held back; go to the home screen and tap the icon; close and open '
        "the app; half the answer comes; to the home screen and back; the rest comes",
        '"answering" and the message, once, every time; then the message above its answer', left_during_an_answer,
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
    parser.add_argument("journeys", nargs="*", help="names or numbers; all fifteen when left out")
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
            tester = Tester(phone, new_backend or (lambda log=log: Backend(log)))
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
