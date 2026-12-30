"""Tests for journeys.py, without a simulator or a backend: the screens come from the stand-in phone of test_hands.py,
and the backend is a stand-in too. The gate is tested with real sockets on this machine. Run with
`make -C src/ios test-scripts`."""

from __future__ import annotations

import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import hands
import journeys
from test_hands import ALERT, UDID, WELCOME, OwnSimulator, Phone, node


def screen(*children):
    return [node("Application", "Marcel", children=list(children))]


def button(label, x=201, y=400):
    return node("Button", label, frame=(x - 50, y - 20, 100, 40))


def text(label, y=400):
    return node("StaticText", label, frame=(20, y - 10, 362, 20))


def taps(phone):
    return [command[2:6] for command in phone.actions() if command[:2] == ["axe", "tap"]]


class FakeGate:
    def __init__(self):
        self.port = 50123
        self.is_open = True
        self.keeps_answers = False

    def open(self):
        self.is_open = True

    def close(self):
        self.is_open = False


class FakeBackend:
    def __init__(self):
        self.gate = FakeGate()
        self.pairing_link = "http://127.0.0.1:50123/pair#code"
        self.stopped = False
        self.notes = []

    def add_note(self, words):
        self.notes.append(words)

    def stop(self):
        self.stopped = True


class Steps(OwnSimulator):
    def setUp(self):
        super().setUp()
        os.environ["SIM"] = UDID

    def phone_and_tester(self, *screens):
        phone = Phone(*screens)
        self.backend = FakeBackend()
        self.backend_options = []

        def new_backend(*options):
            self.backend_options.append(options)
            return self.backend

        return phone, journeys.Tester(hands.Phone(phone.run, phone.sleep), new_backend)


class Tapping(Steps):
    def test_waits_until_what_it_taps_stands_still(self):
        sliding = [screen(button("Settings", y=y)) for y in (800, 600, 500, 500)]
        phone, tester = self.phone_and_tester(*sliding)
        tester.tap("Settings")
        self.assertEqual(taps(phone), [["-x", "201", "-y", "500"]])

    def test_twice_taps_the_same_spot_twice_once_it_stands_still(self):
        """MAR-10: an impatient finger on the card's yes."""
        sliding = [screen(button("Send, yes", y=y)) for y in (600, 500, 500)]
        phone, tester = self.phone_and_tester(*sliding)
        tester.tap_twice("Send, yes")
        self.assertEqual(taps(phone), [["-x", "201", "-y", "500"]] * 2)

    def test_fails_with_the_screen_when_it_never_comes(self):
        phone, tester = self.phone_and_tester(WELCOME)
        with self.assertRaises(journeys.Failed) as failed:
            tester.tap("Connect", timeout=1)
        self.assertIn('Nothing to tap called "Connect"', str(failed.exception))
        self.assertIn('Button "Paste the link"', str(failed.exception))
        self.assertEqual(taps(phone), [])

    def test_says_no_to_notifications_and_goes_on(self):
        phone, tester = self.phone_and_tester(ALERT, WELCOME)
        tester.tap("Paste the link")
        self.assertEqual(taps(phone), [["-x", "120", "-y", "522"], ["-x", "201", "-y", "426"]])

    def test_the_first_that_starts_with_some_words_and_tells_the_rest(self):
        others = screen(button("Take the duck", x=100), button("Take the axolotl", x=300))
        phone, tester = self.phone_and_tester(others)
        self.assertEqual(tester.tap_first("Take the "), "duck")
        self.assertEqual(taps(phone), [["-x", "100", "-y", "400"]])

    def test_the_animal_shown_is_the_one_in_words_not_the_button_that_takes_it(self):
        _, tester = self.phone_and_tester(screen(text("A golden lion with a bandana"), button("Take the duck")))
        tester.see_animal("lion")
        with self.assertRaises(journeys.Failed) as failed:
            tester.see_animal("duck")
        self.assertIn("duck", str(failed.exception))

    def test_an_animal_with_an_is_seen_too(self):
        _, tester = self.phone_and_tester(screen(text("An orange tiger with a bow")))
        tester.see_animal("tiger")

    def test_the_avatar_is_the_button_with_the_name_not_the_app_around_it(self):
        chat = screen(node("Group", "Marcel"), button("Marcel, out of reach", y=110), text("Look and name"))
        phone, tester = self.phone_and_tester(chat)
        tester.open_your_marcel()
        self.assertEqual(taps(phone), [["-x", "201", "-y", "110"]])


class Unreadable(Phone):
    """A phone whose screen cannot be read the first time, as when AXe looks while the app is still opening."""

    def __init__(self, *screens):
        super().__init__(*screens)
        self.unread = 1

    def run(self, command):
        if command[:2] == ["axe", "describe-ui"] and self.unread:
            self.unread -= 1
            raise journeys.Failed("axe describe-ui failed: Error: No translation object returned for simulator.")
        return super().run(command)


class Seeing(Steps):
    def test_a_screen_that_cannot_be_read_yet_is_looked_at_again(self):
        phone = Unreadable(screen(text("Heard 1. Last: Hello")))
        tester = journeys.Tester(hands.Phone(phone.run, phone.sleep), FakeBackend)
        self.assertEqual(tester.see("Heard 1.").label, "Heard 1. Last: Hello")

    def test_a_screen_that_never_can_be_read_fails_with_why(self):
        phone = Unreadable(WELCOME)
        phone.unread = 1000
        tester = journeys.Tester(hands.Phone(phone.run, phone.sleep), FakeBackend)
        with self.assertRaises(journeys.Failed) as failed:
            tester.see("Heard 1.", timeout=1)
        self.assertIn("No translation object", str(failed.exception))

    def test_waits_for_the_words(self):
        _, tester = self.phone_and_tester(WELCOME, screen(text("Heard 1. Last: Hello")))
        self.assertEqual(tester.see("Heard 1.").label, "Heard 1. Last: Hello")

    def test_fails_when_they_never_come(self):
        _, tester = self.phone_and_tester(WELCOME)
        with self.assertRaises(journeys.Failed) as failed:
            tester.see("Heard 1.", timeout=1)
        self.assertIn('"Heard 1." is not on screen after 1 s', str(failed.exception))

    def test_not_seeing_fails_when_the_words_are_there(self):
        _, tester = self.phone_and_tester(WELCOME)
        tester.not_see("Message to")
        with self.assertRaises(journeys.Failed):
            tester.not_see("Paste the link")

    def test_waits_until_the_words_are_gone(self):
        _, tester = self.phone_and_tester(screen(text("out of reach")), screen(text("out of reach")), screen())
        tester.gone("out of reach")
        self.assertEqual(tester.phone.screen()[0], [])

    def test_fails_when_the_words_stay(self):
        _, tester = self.phone_and_tester(screen(text("out of reach")))
        with self.assertRaises(journeys.Failed) as failed:
            tester.gone("out of reach", timeout=1)
        self.assertIn('"out of reach" is still on screen after 1 s', str(failed.exception))

    def test_once_above_fails_for_twice_never_under_or_without_the_other(self):
        asked, again, answer = text("Think", y=300), text("Think", y=500), text("Heard 2.", y=400)
        _, tester = self.phone_and_tester(screen(asked, answer))
        tester.see_once_above("Think", "Heard 2.")
        for shown, why in (
            ((asked, answer, again), "2 times"), ((answer,), "0 times"), ((again, answer), "not stand above"),
            ((asked,), "not stand above"),
        ):
            _, tester = self.phone_and_tester(screen(*shown))
            with self.assertRaises(journeys.Failed) as failed:
                tester.see_once_above("Think", "Heard 2.")
            self.assertIn(why, str(failed.exception))

    def test_buttons_in_the_sheets_corners_share_their_centre_and_the_title_stands_in_the_middle(self):
        def sheet(back, title, close):
            return screen(node("Group", "dismiss popup"), node("Group", frame=(8, 150, 386, 716), children=[
                node("Button", "Back", frame=back), node("Heading", title[0], frame=title[1]),
                node("Button", "Close", frame=close)]))
        right = sheet((27, 169, 35, 35), ("Side chats", (161, 176, 80, 20)), (340, 169, 35, 35))
        _, tester = self.phone_and_tester(right)
        tester.round_in_the_corners("Side chats", left="Back", right="Close")
        for wrong, why in (
            (sheet((27, 169, 35, 35), ("Side chats", (40, 176, 80, 20)), (340, 169, 35, 35)), "not in the middle"),
            (sheet((27, 180, 35, 35), ("Side chats", (161, 176, 80, 20)), (340, 169, 35, 35)), '"Back" is 30 from'),
            (sheet((27, 169, 35, 35), ("Side chats", (161, 176, 80, 20)), (344, 169, 35, 44)), '"Close" is not round'),
        ):
            _, tester = self.phone_and_tester(wrong)
            with self.assertRaises(journeys.Failed) as failed:
                tester.round_in_the_corners("Side chats", left="Back", right="Close", timeout=0)
            self.assertIn(why, str(failed.exception))

    def test_scrolls_up_until_the_words_are_below_the_avatar(self):
        behind_the_avatar = screen(text("You said: Note number 1", y=100))
        in_sight = screen(text("You said: Note number 1", y=300))
        phone, tester = self.phone_and_tester(screen(), behind_the_avatar, in_sight)
        tester.scroll_up_to("You said: Note number 1")
        swipes = [command for command in phone.actions() if command[:2] == ["axe", "swipe"]]
        self.assertEqual(len(swipes), 2)
        self.assertLess(int(swipes[0][swipes[0].index("--start-y") + 1]), int(swipes[0][swipes[0].index("--end-y") + 1]))

    def test_out_of_sight_fails_only_for_words_between_the_avatar_and_the_bottom(self):
        for y, in_sight in ((100, False), (300, True), (900, False)):
            _, tester = self.phone_and_tester(screen(text("The very first note", y=y)))
            if in_sight:
                with self.assertRaises(journeys.Failed):
                    tester.out_of_sight("The very first note")
            else:
                tester.out_of_sight("The very first note")

    def test_in_sight_is_the_opposite(self):
        for y, in_sight in ((100, False), (300, True), (900, False)):
            _, tester = self.phone_and_tester(screen(text("The very first note", y=y)))
            if in_sight:
                tester.in_sight("The very first note")
            else:
                with self.assertRaises(journeys.Failed):
                    tester.in_sight("The very first note")

    def test_scrolling_gives_up(self):
        _, tester = self.phone_and_tester(screen())
        with self.assertRaises(journeys.Failed):
            tester.scroll_up_to("Note number 1", tries=3)


class TheApp(Steps):
    def test_a_fresh_install_removes_it_first_and_starts_it_unlocked(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.fresh_install("-MarcelPairingLink", "http://x/pair#c")
        self.assertEqual(
            phone.actions(),
            [
                ["xcrun", "simctl", "uninstall", UDID, hands.BUNDLE_ID],
                ["xcrun", "simctl", "install", UDID, hands.APP],
                ["xcrun", "simctl", "launch", UDID, hands.BUNDLE_ID, "-MarcelNoLock", "-MarcelPairingLink",
                 "http://x/pair#c"],
            ],
        )

    def test_copying_puts_the_words_on_the_simulators_clipboard_as_they_are(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.copy("Tap Paste: https://x/pair#c 'quoted'")
        self.assertEqual(
            phone.actions(),
            [["sh", "-c", f"printf %s 'Tap Paste: https://x/pair#c '\"'\"'quoted'\"'\"'' | xcrun simctl pbcopy {UDID}"]],
        )

    def test_a_restart_keeps_it_installed(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.restart()
        self.assertEqual(
            phone.actions(),
            [["xcrun", "simctl", "launch", "--terminate-running-process", UDID, hands.BUNDLE_ID, "-MarcelNoLock"]],
        )

    def test_going_home_waits_until_the_home_screen_is_there(self):
        leaving = screen(button("Marcel", y=110))
        phone, tester = self.phone_and_tester(leaving, screen(node("Group", "Dock")))
        tester.go_home()
        self.assertEqual(phone.actions(), [["axe", "button", "home", "--udid", UDID]])
        looks = [command for command in phone.commands if command[:2] == ["axe", "describe-ui"]]
        self.assertEqual(len(looks), 2)

    def test_opens_from_the_home_screen_with_the_icon_in_sight(self):
        elsewhere = node("Button", "Marcel", frame=(0, 0, 0, 0))
        phone, tester = self.phone_and_tester(screen(elsewhere, button("Marcel", x=247, y=233)))
        tester.tap_the_icon()
        self.assertEqual(taps(phone), [["-x", "247", "-y", "233"]])

    def test_out_of_reach_closes_the_gate_and_back_opens_it(self):
        _, tester = self.phone_and_tester(WELCOME)
        tester.start_backend()
        tester.out_of_reach()
        self.assertFalse(self.backend.gate.is_open)
        tester.back_in_reach()
        self.assertTrue(self.backend.gate.is_open)

    def test_unheard_keeps_the_answers_back_until_heard_again(self):
        _, tester = self.phone_and_tester(WELCOME)
        tester.start_backend()
        tester.unheard()
        self.assertTrue(self.backend.gate.keeps_answers)
        self.assertTrue(self.backend.gate.is_open)
        tester.heard_again()
        self.assertFalse(self.backend.gate.keeps_answers)


class TheGate(unittest.TestCase):
    def setUp(self):
        self.backend = socket.create_server((journeys.HOST, 0))
        threading.Thread(target=self.echo, daemon=True).start()
        self.gate = journeys.Gate(self.backend.getsockname()[1])
        self.addCleanup(self.gate.close)
        self.addCleanup(self.backend.close)

    def echo(self):
        while True:
            try:
                connection, _ = self.backend.accept()
            except OSError:
                return
            threading.Thread(target=journeys.pump, args=(connection, connection), daemon=True).start()

    def say(self, words):
        with socket.create_connection((journeys.HOST, self.gate.port), timeout=5) as app:
            app.sendall(words)
            return app.recv(100)

    def test_open_passes_everything_on_both_ways(self):
        self.gate.open()
        self.assertEqual(self.say(b"hello"), b"hello")

    def test_keeping_answers_back_still_passes_on_what_the_app_says(self):
        self.gate.open()
        self.gate.keeps_answers = True
        app = socket.create_connection((journeys.HOST, self.gate.port), timeout=0.5)
        self.addCleanup(app.close)
        app.sendall(b"one")
        with self.assertRaises(TimeoutError):
            app.recv(100)
        self.gate.keeps_answers = False
        app.sendall(b"two")
        self.assertEqual(app.recv(100), b"two")

    def test_closed_nothing_answers(self):
        self.gate.open()
        self.gate.close()
        with self.assertRaises(ConnectionRefusedError):
            self.say(b"hello")

    def test_closing_cuts_a_connection_that_is_open(self):
        self.gate.open()
        app = socket.create_connection((journeys.HOST, self.gate.port), timeout=5)
        self.addCleanup(app.close)
        app.sendall(b"one")
        self.assertEqual(app.recv(100), b"one")
        self.gate.close()
        self.assertEqual(app.recv(100), b"")

    def test_opens_again_on_the_same_port(self):
        self.gate.open()
        port = self.gate.port
        self.gate.close()
        self.gate.open()
        self.assertEqual(self.gate.port, port)
        self.assertEqual(self.say(b"again"), b"again")

    def test_the_pairing_link_goes_through_the_gate(self):
        self.assertEqual(
            journeys.through("http://127.0.0.1:7466/pair#abc:def", 50123), "http://127.0.0.1:50123/pair#abc:def"
        )


class InterruptedWhileStopping(FakeBackend):
    """A backend that gets Ctrl-C the first time it is being stopped, before it has stopped."""

    def __init__(self):
        super().__init__()
        self.tries = 0

    def stop(self):
        self.tries += 1
        if self.tries == 1:
            os.kill(os.getpid(), signal.SIGINT)
        super().stop()


def passing(tester):
    tester.start_backend()


def failing(tester):
    tester.start_backend()
    raise journeys.Failed('"Heard 1." is not on screen after 10 s.')


def stopped_by(*signals):
    """A journey that is stopped from outside halfway, by each of these signals in turn."""

    def play(tester):
        tester.start_backend()
        for number in signals:
            os.kill(os.getpid(), number)
        raise AssertionError("the journey went on after the stop")

    return play


def journey(name, play):
    return journeys.Journey(name, f"The {name} journey", "anywhere", "something", "something", play)


class Runs(OwnSimulator):
    """Runs journeys.main with a stand-in phone and stand-in backends."""

    def setUp(self):
        super().setUp()
        self.pictures = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".test-pictures")
        self.saved_journeys = journeys.JOURNEYS
        self.backends = []
        self.addCleanup(setattr, journeys, "JOURNEYS", self.saved_journeys)

    backend = FakeBackend

    def new_backend(self, *_options):
        self.backends.append(self.backend())
        return self.backends[-1]

    def journeys_on(self, phone, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = journeys.main([*argv, "--pictures", self.pictures], run=phone.run, new_backend=self.new_backend)
        return out.getvalue(), err.getvalue(), code

    def tearDown(self):
        if os.path.isdir(self.pictures):
            for name in os.listdir(self.pictures):
                os.remove(os.path.join(self.pictures, name))
            os.rmdir(self.pictures)
        super().tearDown()


class Running(Runs):
    def test_says_for_each_whether_it_passed_with_a_picture_where_it_failed(self):
        journeys.JOURNEYS = [journey("good", passing), journey("bad", failing)]
        phone = Phone(WELCOME)
        out, _, code = self.journeys_on(phone)
        self.assertEqual(code, 1)
        self.assertRegex(out, r"PASS   1 good +The good journey")
        self.assertRegex(out, r"FAIL   2 bad +The bad journey")
        self.assertIn('"Heard 1." is not on screen', out)
        picture = os.path.join(self.pictures, "02-bad.png")
        self.assertIn(f"Picture: {picture}", out)
        self.assertIn(["xcrun", "simctl", "io", UDID, "screenshot", picture], phone.commands)
        self.assertEqual(sum("screenshot" in command for command in phone.commands), 1)
        self.assertIn("1 of 2 journeys passed.", out)

    def test_all_passing_is_a_success(self):
        journeys.JOURNEYS = [journey("good", passing)]
        out, _, code = self.journeys_on(Phone(WELCOME))
        self.assertEqual(code, 0)
        self.assertIn("1 of 1 journeys passed.", out)

    def test_every_backend_is_stopped_whether_it_passed_or_not(self):
        journeys.JOURNEYS = [journey("good", passing), journey("bad", failing)]
        self.journeys_on(Phone(WELCOME))
        self.assertEqual([backend.stopped for backend in self.backends], [True, True])

    def test_builds_the_app_first_and_shuts_the_simulator_down_at_the_end(self):
        journeys.JOURNEYS = [journey("good", passing)]
        phone = Phone(WELCOME)
        self.journeys_on(phone)
        self.assertEqual(phone.actions()[0][:4], ["make", "--no-print-directory", "-C", hands.IOS])
        self.assertEqual(phone.actions()[-1], ["xcrun", "simctl", "shutdown", UDID])

    def test_picks_journeys_by_name_or_number(self):
        journeys.JOURNEYS = [journey("one", passing), journey("two", passing), journey("three", passing)]
        out, _, _ = self.journeys_on(Phone(WELCOME), "one", "3")
        self.assertIn("one", out)
        self.assertNotIn("two", out)
        self.assertIn("three", out)

    def test_refuses_a_name_it_does_not_know(self):
        with self.assertRaises(SystemExit) as stopped:
            self.journeys_on(Phone(WELCOME), "nonsense")
        self.assertIn("nonsense", str(stopped.exception))

    def test_never_uses_the_everyday_simulator(self):
        os.environ["MARCEL_SIMULATOR"] = hands.EVERYDAY
        journeys.JOURNEYS = [journey("good", passing)]
        phone = Phone(WELCOME)
        _, err, code = self.journeys_on(phone)
        self.assertEqual(code, 1)
        self.assertIn("simulator of its own", err)
        self.assertEqual(phone.actions(), [])

    def test_uses_a_simulator_of_its_own_when_none_is_named(self):
        os.environ.pop("MARCEL_SIMULATOR")
        self.addCleanup(os.environ.pop, "MARCEL_SIMULATOR", None)
        journeys.JOURNEYS = [journey("good", passing)]
        self.journeys_on(Phone(WELCOME))
        self.assertEqual(os.environ["MARCEL_SIMULATOR"], "Marcel Journeys")


class StoppedHalfway(Runs):
    """Ctrl-C (SIGINT) or a plain kill (SIGTERM) in the middle of a run."""

    def setUp(self):
        super().setUp()
        self.handlers = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
        for number, handler in self.handlers.items():
            self.addCleanup(signal.signal, number, handler)
        # Without this, a SIGTERM that journeys.py does not catch would end the whole test run.
        signal.signal(signal.SIGTERM, signal.default_int_handler)

    def stop_with(self, number, *argv):
        journeys.JOURNEYS = [journey("stopped", stopped_by(number)), journey("next", passing)]
        phone = Phone(WELCOME)
        out, err, code = self.journeys_on(phone, *argv)
        return phone, out, err, code

    def journeys_on(self, phone, *argv):
        try:
            return super().journeys_on(phone, *argv)
        except KeyboardInterrupt:
            self.fail("the stop came out as an error trace")

    def test_stops_the_backend_and_the_simulator_and_plays_no_more(self):
        for number, expected in ((signal.SIGINT, 130), (signal.SIGTERM, 143)):
            with self.subTest(signal=number.name):
                self.backends = []
                phone, out, err, code = self.stop_with(number)
                self.assertEqual([backend.stopped for backend in self.backends], [True])
                self.assertEqual(phone.actions()[-1], ["xcrun", "simctl", "shutdown", UDID])
                self.assertEqual(code, expected)
                self.assertIn("Stopped before the end", err)
                self.assertNotIn("journeys passed", out)

    def test_keep_leaves_the_simulator_running(self):
        phone, _, _, code = self.stop_with(signal.SIGINT, "--keep")
        self.assertEqual([backend.stopped for backend in self.backends], [True])
        self.assertFalse(any("shutdown" in command for command in phone.commands))
        self.assertEqual(code, 130)

    def test_while_the_simulator_starts_it_is_shut_down_too(self):
        phone = Phone(WELCOME)
        self.interrupt(phone, "bootstatus")
        _, _, code = self.journeys_on(phone)
        self.assertEqual(phone.actions()[-1], ["xcrun", "simctl", "shutdown", UDID])
        self.assertEqual(code, 130)

    def test_while_the_app_is_built_the_simulator_is_left_alone(self):
        phone = Phone(WELCOME)
        self.interrupt(phone, "make")
        _, _, code = self.journeys_on(phone)
        self.assertFalse(any("shutdown" in command for command in phone.commands))
        self.assertEqual(code, 130)

    def test_a_second_ctrl_c_does_not_cut_the_cleaning_up_short(self):
        phone = Phone(WELCOME)
        shut_down = self.interrupt(phone, "shutdown")
        journeys.JOURNEYS = [journey("stopped", stopped_by(signal.SIGINT))]
        _, _, code = self.journeys_on(phone)
        self.assertEqual(shut_down, ["shutdown"])
        self.assertEqual(code, 130)

    def test_ctrl_c_during_the_shutdown_at_the_end_does_not_cut_it_short(self):
        phone = Phone(WELCOME)
        shut_down = self.interrupt(phone, "shutdown")
        journeys.JOURNEYS = [journey("good", passing)]
        _, _, code = self.journeys_on(phone)
        self.assertEqual(shut_down, ["shutdown"])
        self.assertEqual(code, 0)

    def test_ctrl_c_while_a_finished_journey_stops_its_backend_still_stops_it(self):
        self.backend = InterruptedWhileStopping
        journeys.JOURNEYS = [journey("good", passing), journey("next", passing)]
        phone = Phone(WELCOME)
        _, _, code = self.journeys_on(phone)
        self.assertEqual([backend.stopped for backend in self.backends], [True])
        self.assertEqual(phone.actions()[-1], ["xcrun", "simctl", "shutdown", UDID])
        self.assertEqual(code, 130)

    def test_a_second_ctrl_c_does_not_cut_stopping_the_backend_short(self):
        self.backend = InterruptedWhileStopping
        _, _, _, code = self.stop_with(signal.SIGINT, "--keep")
        self.assertEqual([(backend.stopped, backend.tries) for backend in self.backends], [(True, 1)])
        self.assertEqual(code, 130)

    def test_the_command_that_shuts_the_simulator_down_ignores_a_stop_too(self):
        phone = Phone(WELCOME)
        run, seen = phone.run, []

        def looking(command):
            if "shutdown" in command:
                seen.extend(signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM))
            return run(command)

        phone.run = looking
        journeys.JOURNEYS = [journey("good", passing)]
        self.journeys_on(phone)
        # Ignored, and not caught by a handler: only that passes on to the commands started from here.
        self.assertEqual(seen, [signal.SIG_IGN, signal.SIG_IGN])

    def test_a_simulator_that_will_not_shut_down_is_said_in_one_line(self):
        phone = Phone(WELCOME)
        run = phone.run

        def refusing(command):
            if "shutdown" in command:
                raise journeys.Failed("xcrun simctl failed: no such device")
            return run(command)

        phone.run = refusing
        journeys.JOURNEYS = [journey("stopped", stopped_by(signal.SIGINT))]
        _, err, code = self.journeys_on(phone)
        self.assertIn("The simulator could not be shut down: xcrun simctl failed: no such device", err)
        self.assertEqual(code, 130)

    def test_afterwards_the_signals_do_what_they_did_before(self):
        before = [signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)]
        self.stop_with(signal.SIGINT)
        self.assertEqual([signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)], before)

    def interrupt(self, phone, word):
        """Sends Ctrl-C while the phone runs the command with this word. Gives back the commands that still ended."""
        run, ended = phone.run, []

        def interrupted(command):
            said = run(command)
            if word in command:
                os.kill(os.getpid(), signal.SIGINT)
                ended.append(word)
            return said

        phone.run = interrupted
        return ended


class ABackendThatIsStillStarting(unittest.TestCase):
    def test_is_stopped_too_when_the_run_is_stopped(self):
        started = []
        popen, sleep = subprocess.Popen, time.sleep

        def silent(command, **options):
            started.append(popen([sys.executable, "-c", "import time; time.sleep(60)"], **options))
            return started[-1]

        def stopped(_):
            time.sleep = sleep  # once: stopping the backend waits too
            raise journeys.Stopped(signal.SIGINT)

        folder = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, folder)
        log = os.path.join(folder, "backend.log")
        self.addCleanup(os.remove, log)
        data = os.path.join(folder, "data")
        os.mkdir(data)
        with mock.patch.object(subprocess, "Popen", silent), mock.patch.object(time, "sleep", stopped), \
                mock.patch.object(tempfile, "mkdtemp", lambda **_: data):
            with self.assertRaises(journeys.Stopped):
                journeys.Backend(log)
        self.addCleanup(started[0].wait)
        self.addCleanup(started[0].kill)
        self.assertIsNotNone(started[0].poll(), "the backend is still running")
        self.assertFalse(os.path.exists(data), "its folder is still there")


class ABackendWithOptions(unittest.TestCase):
    def test_starts_the_stand_in_with_them(self):
        """MAR-10: the journey of the question card needs the made-up family's connection."""
        commands = []

        def recorded(command, **_):
            commands.append(command)
            raise OSError("not started")

        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        with mock.patch.object(subprocess, "Popen", recorded), \
                mock.patch.object(tempfile, "mkdtemp", lambda **_: folder):
            with self.assertRaises(OSError):
                journeys.Backend(os.path.join(folder, "backend.log"), "--made-up-family")
        self.assertEqual(commands[0][-1], "--made-up-family")

    def test_says_the_mails_its_connection_sent(self):
        backend = journeys.Backend.__new__(journeys.Backend)
        with tempfile.TemporaryDirectory() as backend.folder:
            self.assertEqual(backend.sent(), [])
            with open(os.path.join(backend.folder, journeys.SENT), "w") as sent:
                sent.write("to ann\nto bob\n")
            self.assertEqual(backend.sent(), ["to ann", "to bob"])


class PairedWithOptions(Steps):
    def test_hands_them_to_the_new_backend(self):
        _, tester = self.phone_and_tester(WELCOME)
        tester.start_backend("--made-up-family")
        self.assertEqual(self.backend_options, [("--made-up-family",)])


class WhatThePhoneSaid(Steps):
    def expect(self, clock, *said):
        """Looks at what the phone says at these moments, expecting that it could not tell where it is."""
        _, tester = self.phone_and_tester(WELCOME)
        tester.backend = mock.Mock()
        tester.backend.phone_said.side_effect = said
        with mock.patch.object(journeys.time, "monotonic", side_effect=clock):
            tester.phone_answers(journeys.NO_POSITION)

    def test_in_time_and_as_expected_passes(self):
        self.expect([100.0, 100.0 + journeys.IN_TIME], None, f'{{"error":"{journeys.NO_POSITION}"}}')

    def test_nothing_in_time_by_the_clock_fails(self):
        with self.assertRaises(journeys.Failed) as failed:
            self.expect([100.0, 100.1 + journeys.IN_TIME], None)
        self.assertIn("had not answered Marcel after 15 s", str(failed.exception))

    def test_something_else_fails_with_what_it_said(self):
        with self.assertRaises(journeys.Failed) as failed:
            self.expect([100.0], '{"error":"Something else"}')
        self.assertIn("Something else", str(failed.exception))

    def answers(self, said, *checks):
        """Checks the phone's answers in turn against what the backend gives at each look."""
        _, tester = self.phone_and_tester(WELCOME)
        tester.backend = mock.Mock()
        tester.backend.phone_said.side_effect = said
        with mock.patch.object(journeys.time, "monotonic", return_value=100.0):
            for parts, without in checks:
                tester.phone_answers(*parts, without=without)

    def test_answers_are_taken_one_at_a_time_whether_they_are_read_together_or_not(self):
        """MAR-231: the contacts' answer, then the hand-off's."""
        for said in (['{"people":["Anna"]}\n{"opened":"message"}\n'],
                     ['{"people":["Anna"]}\n', None, '{"opened":"message"}\n']):
            self.answers(said, (('"Anna"',), ()), (('"opened":"message"',), ()))

    def test_an_answer_with_what_must_not_be_said_fails_with_it(self):
        with self.assertRaises(journeys.Failed) as failed:
            self.answers(['{"people":["Anna","Hanna"]}\n'], (('"Anna"',), ("Hanna", "Bob")))
        self.assertIn('with Hanna.', str(failed.exception))

    def test_the_next_answer_is_checked_not_a_later_one(self):
        with self.assertRaises(journeys.Failed) as failed:
            self.answers(['{"people":["Anna"]}\n{"opened":"message"}\n'], (('"opened"',), ()))
        self.assertIn('{"people":["Anna"]}, without "opened"', str(failed.exception))

    def test_the_phones_the_backend_lets_in_are_counted_from_its_family_file(self):
        backend = journeys.Backend.__new__(journeys.Backend)
        with tempfile.TemporaryDirectory() as backend.folder:
            with open(os.path.join(backend.folder, "family.json"), "w") as family:
                family.write('[{"id": "tess", "phones": [{"id": "1"}, {"id": "2"}]}, {"id": "cas", "phones": []}]')
            self.assertEqual(backend.phones_paired(), 2)

    def test_is_read_once_from_the_backends_folder(self):
        backend = journeys.Backend.__new__(journeys.Backend)
        with tempfile.TemporaryDirectory() as backend.folder:
            self.assertIsNone(backend.phone_said())
            for written, read in (("", None), ("Gent", "Gent")):
                with open(os.path.join(backend.folder, "phone-said"), "w") as said:
                    said.write(written)
                self.assertEqual(backend.phone_said(), read)
            self.assertIsNone(backend.phone_said())


class ThePhonesContacts(Steps):
    def test_are_added_to_the_simulator_from_a_vcard(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.add_contacts(journeys.PEOPLE)
        [added] = [command for command in phone.commands if "addmedia" in command]
        self.assertEqual(added[:4], ["xcrun", "simctl", "addmedia", UDID])
        self.assertTrue(added[4].endswith(".vcf"))
        self.assertFalse(os.path.exists(added[4]), "the vCard is left behind")

    def test_the_member_allows_or_refuses_them_beforehand(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.contacts_are(allowed=False)
        tester.contacts_are(allowed=True)
        privacy = [command[3:] for command in phone.commands if command[2:3] == ["privacy"]]
        self.assertEqual(privacy, [[UDID, "revoke", "contacts", hands.BUNDLE_ID],
                                   [UDID, "grant", "contacts", hands.BUNDLE_ID]])

    def test_what_was_handed_off_is_seen_in_messages_not_in_marcel(self):
        messages = [node("Application", "Messages", children=[text("I am late")])]
        phone, tester = self.phone_and_tester(screen(text("You said: Text Anna I am late")), messages)
        tester.see_in("Messages", "I am late")

    def test_in_marcel_it_is_not_handed_off(self):
        phone, tester = self.phone_and_tester(screen(text("You said: Text Anna I am late")))
        with self.assertRaises(journeys.Failed) as failed:
            tester.see_in("Messages", "I am late", timeout=1)
        self.assertIn('"I am late" is not in Messages', str(failed.exception))

    def test_coming_back_opens_the_app_as_it_was(self):
        phone, tester = self.phone_and_tester(WELCOME)
        tester.come_back()
        [launched] = [command for command in phone.commands if "launch" in command]
        self.assertEqual(launched[2:], ["launch", UDID, hands.BUNDLE_ID])


class HoldingAnswersBack(unittest.TestCase):
    def test_writes_how_many_pieces_may_come_in_the_backends_folder_until_they_may_go_on(self):
        backend = journeys.Backend.__new__(journeys.Backend)
        with tempfile.TemporaryDirectory() as backend.folder:
            backend.hold_answers(after=1)
            with open(os.path.join(backend.folder, "held")) as held:
                self.assertEqual(held.read(), "1")
            backend.let_answers_go()
            self.assertEqual(os.listdir(backend.folder), [])


PROCESSES = f"""  405     1 /usr/libexec/locationd
 8000     1 launchd_sim /Devices/ANOTHER-UDID/data/var/run/launchd_bootstrap.plist
 8001  8000 /Runtimes/iOS 26.4.simruntime/RuntimeRoot/usr/libexec/locationd
 9000     1 launchd_sim /Devices/{UDID}/data/var/run/launchd_bootstrap.plist
 9001  9000 /Runtimes/iOS 26.4.simruntime/RuntimeRoot/usr/libexec/locationd
 9002  9000 /Runtimes/iOS 26.4.simruntime/RuntimeRoot/GeoServices.framework/geod
"""


class AnIosServiceThatIsStuck(Steps):
    def stuck(self, service, then=lambda: None, processes=PROCESSES):
        phone, _ = self.phone_and_tester(WELCOME)
        answers = phone.run
        phone.run = lambda command: (answers(command), processes if command[0] == "ps" else "")[1]
        tester = journeys.Tester(hands.Phone(phone.run, phone.sleep), FakeBackend)
        try:
            with tester.stuck(service):
                phone.commands.append(["meanwhile"])
                then()
        finally:
            self.did = [command for command in phone.commands if command[0] in ("kill", "meanwhile")]

    def test_is_the_one_of_this_simulator_and_goes_on_afterwards(self):
        self.stuck("locationd")
        self.assertEqual(self.did, [["kill", "-STOP", "9001"], ["meanwhile"], ["kill", "-CONT", "9001"]])

    def test_goes_on_also_when_a_step_fails(self):
        def fails():
            raise journeys.Failed("not on screen")

        with self.assertRaises(journeys.Failed):
            self.stuck("geod", fails)
        self.assertEqual(self.did, [["kill", "-STOP", "9002"], ["meanwhile"], ["kill", "-CONT", "9002"]])

    def test_that_does_not_run_fails_the_step(self):
        with self.assertRaises(journeys.Failed) as failed:
            self.stuck("geod", processes=PROCESSES.replace("/geod", "/other"))
        self.assertIn("geod", str(failed.exception))
        self.assertEqual(self.did, [])


class EnglishOnScreen(unittest.TestCase):
    """The Dutch journey's look for English: a text of the app's catalogs, in English, on screen (MAR-250)."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        os.makedirs(os.path.join(folder, "Kit"))
        os.makedirs(os.path.join(folder, ".build", "copy"))
        entries = {
            "Try again": {"localizations": {"nl": {"stringUnit": {"value": "Opnieuw proberen"}}}},
            "Message to %@": {"localizations": {"nl": {"stringUnit": {"value": "Bericht aan %@"}}}},
            "Step %1$lld of %2$lld": {"localizations": {"nl": {"stringUnit": {"value": "Stap %1$lld van %2$lld"}}}},
            "Marcel": {"localizations": {"nl": {"stringUnit": {"value": "Marcel"}}}},
            "‹": {"shouldTranslate": False},
        }
        for where in ("Kit", os.path.join(".build", "copy")):
            with open(os.path.join(folder, where, "Localizable.xcstrings"), "w") as file:
                json.dump({"strings": entries}, file)
        self.english = journeys.english_texts(folder)

    def element(self, label, kind="Button", value=""):
        return hands.Element(kind, label, value, 0, 0, 0.0, 0.0)

    def test_only_texts_whose_dutch_differs_and_not_twice_from_a_build_copy(self):
        self.assertEqual(len(self.english), 3)

    def test_an_english_label_or_a_part_of_one_is_found(self):
        found = journeys.english_on([
            self.element("Try again"), self.element("Juno, Message to Juno"), self.element("Step 2 of 3"),
            self.element("Opnieuw proberen"), self.element("Marcel"),
        ], self.english)
        self.assertEqual(found, ["Try again", "Juno, Message to Juno", "Step 2 of 3"])

    def test_values_count_too_but_the_keyboard_and_the_stand_in_reply_do_not(self):
        found = journeys.english_on([
            self.element("Field", kind="TextField", value="Try again"), self.element("Try again", kind="Key"),
            self.element("You said: Try again"), self.element("Heard 1. Last: Try again"),
        ], self.english)
        self.assertEqual(found, ["Try again"])


class TheTwentyThree(unittest.TestCase):
    def test_are_twenty_three_with_different_names_and_each_says_what_it_checks(self):
        self.assertEqual(len(journeys.JOURNEYS), 24)
        self.assertEqual(len({journey.name for journey in journeys.JOURNEYS}), 24)
        for journey in journeys.JOURNEYS:
            self.assertTrue(journey.starts and journey.does and journey.must_see, journey.name)

    def test_the_first_is_the_one_from_a_fresh_install_to_a_first_answer(self):
        self.assertEqual(journeys.JOURNEYS[0].name, "first-answer")

    def test_the_list_says_where_each_starts_what_it_does_and_what_must_be_on_screen(self):
        listed = journeys.listing()
        for journey in journeys.JOURNEYS:
            self.assertIn(journey.name, listed)
            self.assertIn(journey.must_see, listed)


if __name__ == "__main__":
    unittest.main()
