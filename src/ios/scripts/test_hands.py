"""Tests for hands.py, without a simulator: the commands it would run are recorded, and the screen it reads is
made up here in the shape AXe prints it. Run with `make -C src/ios test-scripts`."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

import hands

UDID = "1B42F1F7-F178-41AA-A66A-5C785967FE89"


def node(kind, label=None, value=None, frame=(0, 0, 402, 874), children=()):
    """One element as `axe describe-ui` prints it."""
    x, y, width, height = frame
    return {
        "type": kind,
        "AXLabel": label,
        "AXValue": value,
        "frame": {"x": x, "y": y, "width": width, "height": height},
        "children": list(children),
    }


WELCOME = [
    node(
        "Application",
        "Marcel",
        children=[
            node(
                "Group",
                children=[
                    node("Heading", "Welcome to Marcel", frame=(20, 200, 362, 30)),
                    node("Button", "Paste the link", frame=(28, 400, 346, 52)),
                    node("Slider", "Vertical scroll bar, 1 page", "0%", frame=(369, 0, 30, 874)),
                ],
            )
        ],
    )
]

PASTE = [
    node(
        "Application",
        "Marcel",
        children=[
            node("TextField", None, "https://…/pair#…", frame=(28, 320, 346, 32)),
            node("Button", "Connect", frame=(28, 370, 346, 32)),
        ],
    )
]

ALERT = [
    node(
        "Application",
        " ",
        children=[
            node("Sheet", "“Marcel” Would Like to Send You Notifications", frame=(40, 300, 322, 260)),
            node("Button", "Don’t Allow", frame=(40, 500, 161, 44)),
            node("Button", "Allow", frame=(201, 500, 161, 44)),
        ],
    )
]

CHAT_WITH_KEYBOARD = [
    node(
        "Application",
        "Marcel",
        children=[
            node(
                "Group",
                children=[
                    node("StaticText", "Hello from the tester", frame=(217, 283, 156, 20)),
                    node("TextField", "Message to Marcel", "Message Marcel…", frame=(28, 498, 294, 22)),
                    node("Button", "Send", frame=(344, 487, 44, 44)),
                ],
            ),
            node(
                "Group",
                frame=(0, 539, 402, 335),
                children=[
                    node("Group", "Typing Predictions", frame=(0, 539, 402, 44)),
                    node("GenericElement", "The", frame=(134, 539, 134, 44)),
                    node("Button", "q", frame=(0, 590, 40, 44)),
                    node("Button", "shift", frame=(0, 700, 40, 44)),
                    node("Button", "Next keyboard", "Nederlands (België)", frame=(0, 800, 40, 44)),
                ],
            ),
        ],
    )
]


class Phone:
    """Stands in for the simulator and AXe: shows one screen after another and records every command."""

    def __init__(self, *screens):
        self.screens = list(screens)
        self.commands = []
        self.slept = 0.0

    def run(self, command):
        self.commands.append(command)
        if command[:2] == ["axe", "describe-ui"]:
            screen = self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
            return json.dumps(screen)
        if command[-1] == "--show-sdk-version":
            return "27.2\n"
        if "simulator.py" in command[-2]:
            return UDID + "\n"
        return ""

    def sleep(self, seconds):
        self.slept += seconds

    def actions(self):
        """The commands that do something on the phone: not reading the screen, not finding the simulator."""
        return [
            command
            for command in self.commands
            if command[:2] != ["axe", "describe-ui"]
            and command[-1] != "--show-sdk-version"
            and "simulator.py" not in command[-2]
        ]


def hands_on(phone, *argv):
    """Runs hands.py with these arguments on the stand-in phone. Returns what it printed, and its exit code."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = hands.main(list(argv), run=phone.run, sleep=phone.sleep)
    return out.getvalue(), err.getvalue(), code


class TheSimulator(unittest.TestCase):
    def test_is_found_the_way_the_makefile_finds_it(self):
        phone = Phone(WELCOME)
        hands_on(phone, "tap", "Paste the link")
        self.assertEqual(phone.commands[0], ["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"])
        self.assertEqual(phone.commands[1][-1], "27.2")
        self.assertTrue(phone.commands[1][-2].endswith("src/ios/scripts/simulator.py"))

    def test_named_by_sim_is_used_as_it_is(self):
        phone = Phone(WELCOME)
        hands.os.environ["SIM"] = "ANOTHER-UDID"
        try:
            hands_on(phone, "type", "hi")
        finally:
            del hands.os.environ["SIM"]
        self.assertEqual(phone.commands, [["axe", "type", "hi", "--udid", "ANOTHER-UDID"]])


class Screen(unittest.TestCase):
    def test_lists_what_a_person_sees_with_where_to_tap_it(self):
        out, _, code = hands_on(Phone(WELCOME), "screen")
        self.assertEqual(code, 0)
        self.assertEqual(
            out,
            'Application "Marcel" (201, 437)\n'
            'Heading "Welcome to Marcel" (201, 215)\n'
            'Button "Paste the link" (201, 426)\n',
        )

    def test_shows_a_field_without_a_label_by_what_is_in_it(self):
        out, _, _ = hands_on(Phone(PASTE), "screen")
        self.assertIn('TextField = "https://…/pair#…" (201, 336)\n', out)

    def test_shows_a_field_with_its_label_and_what_is_in_it(self):
        out, _, _ = hands_on(Phone(CHAT_WITH_KEYBOARD), "screen")
        self.assertIn('TextField "Message to Marcel" = "Message Marcel…" (175, 509)\n', out)

    def test_puts_the_keyboard_in_one_line(self):
        out, _, _ = hands_on(Phone(CHAT_WITH_KEYBOARD), "screen")
        self.assertEqual(
            out,
            'Application "Marcel" (201, 437)\n'
            'StaticText "Hello from the tester" (295, 293)\n'
            'TextField "Message to Marcel" = "Message Marcel…" (175, 509)\n'
            'Button "Send" (366, 509)\n'
            "(the keyboard is up)\n",
        )

    def test_as_json_is_what_axe_printed(self):
        out, _, _ = hands_on(Phone(WELCOME), "screen", "--json")
        self.assertEqual(json.loads(out), WELCOME)


class Tap(unittest.TestCase):
    def test_taps_the_middle_of_the_element_with_that_label(self):
        phone = Phone(WELCOME)
        out, _, code = hands_on(phone, "tap", "Paste the link")
        self.assertEqual(code, 0)
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "426", "--udid", UDID]])
        self.assertEqual(out, 'Tapped Button "Paste the link" (201, 426)\n')

    def test_finds_a_field_by_what_is_in_it_when_it_has_no_label(self):
        phone = Phone(PASTE)
        hands_on(phone, "tap", "https://…/pair#…")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "336", "--udid", UDID]])

    def test_takes_a_straight_apostrophe_for_a_curly_one(self):
        phone = Phone(ALERT)
        hands_on(phone, "tap", "Don't Allow")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "120", "-y", "522", "--udid", UDID]])

    def test_takes_an_exact_label_before_one_that_only_contains_it(self):
        phone = Phone(ALERT)
        hands_on(phone, "tap", "Allow")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "281", "-y", "522", "--udid", UDID]])

    def test_takes_the_one_label_that_contains_the_words(self):
        phone = Phone(WELCOME)
        hands_on(phone, "tap", "Paste")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "426", "--udid", UDID]])

    def test_waits_for_the_element_to_appear(self):
        phone = Phone(WELCOME, WELCOME, PASTE)
        _, _, code = hands_on(phone, "tap", "Connect")
        self.assertEqual(code, 0)
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "386", "--udid", UDID]])
        self.assertEqual(phone.slept, 1.0)

    def test_gives_up_after_the_time_given_and_shows_the_screen(self):
        phone = Phone(WELCOME)
        _, err, code = hands_on(phone, "tap", "Connect", "--timeout", "3")
        self.assertEqual(code, 1)
        self.assertEqual(phone.actions(), [])
        self.assertEqual(phone.slept, 3.0)
        self.assertEqual(
            err,
            'Nothing called "Connect" on screen after 3 s. On screen now:\n'
            'Application "Marcel" (201, 437)\n'
            'Heading "Welcome to Marcel" (201, 215)\n'
            'Button "Paste the link" (201, 426)\n',
        )

    def test_waits_ten_seconds_unless_told(self):
        phone = Phone(WELCOME)
        hands_on(phone, "tap", "Connect")
        self.assertEqual(phone.slept, 10.0)

    def test_never_taps_a_key_of_the_keyboard(self):
        phone = Phone(CHAT_WITH_KEYBOARD)
        _, _, code = hands_on(phone, "tap", "shift", "--timeout", "0")
        self.assertEqual(code, 1)
        self.assertEqual(phone.actions(), [])


class Wait(unittest.TestCase):
    def test_returns_once_the_words_are_on_screen(self):
        phone = Phone(WELCOME, PASTE)
        out, _, code = hands_on(phone, "wait", "Connect")
        self.assertEqual((out, code), ('Button "Connect" (201, 386)\n', 0))
        self.assertEqual(phone.slept, 0.5)

    def test_finds_words_inside_a_longer_text(self):
        phone = Phone(CHAT_WITH_KEYBOARD)
        _, _, code = hands_on(phone, "wait", "from the")
        self.assertEqual(code, 0)

    def test_fails_when_they_never_come(self):
        phone = Phone(WELCOME)
        _, err, code = hands_on(phone, "wait", "Heard 1.", "--timeout", "2")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith('Nothing called "Heard 1." on screen after 2 s.'))


class Actions(unittest.TestCase):
    def test_type_sends_the_text_to_the_field_that_has_focus(self):
        phone = Phone(WELCOME)
        hands_on(phone, "type", "Hello Marcel")
        self.assertEqual(phone.actions(), [["axe", "type", "Hello Marcel", "--udid", UDID]])

    def test_scroll_moves_the_screen(self):
        phone = Phone(WELCOME)
        hands_on(phone, "scroll", "up")
        hands_on(phone, "scroll", "down")
        self.assertEqual(
            phone.actions(),
            [
                ["axe", "gesture", "scroll-up", "--udid", UDID],
                ["axe", "gesture", "scroll-down", "--udid", UDID],
            ],
        )

    def test_screenshot_saves_a_picture_where_asked(self):
        phone = Phone(WELCOME)
        out, _, _ = hands_on(phone, "screenshot", "/tmp/journey.png")
        self.assertEqual(phone.actions(), [["xcrun", "simctl", "io", UDID, "screenshot", "/tmp/journey.png"]])
        self.assertEqual(out, "/tmp/journey.png\n")

    def test_stop_shuts_the_simulator_down(self):
        phone = Phone(WELCOME)
        hands_on(phone, "stop")
        self.assertEqual(phone.actions(), [["xcrun", "simctl", "shutdown", UDID]])


class Launch(unittest.TestCase):
    def test_builds_boots_installs_and_starts_the_app_with_its_arguments(self):
        phone = Phone(WELCOME)
        hands_on(phone, "launch", "--", "-MarcelNoLock", "-MarcelSay", "Hi")
        app = hands.IOS + "/.build/xcode/Debug-iphonesimulator/Marcel.app"
        self.assertEqual(
            phone.actions(),
            [
                ["make", "--no-print-directory", "-C", hands.IOS, "app"],
                ["xcrun", "simctl", "bootstatus", UDID, "-b"],
                ["xcrun", "simctl", "install", UDID, app],
                [
                    "xcrun",
                    "simctl",
                    "launch",
                    "--terminate-running-process",
                    UDID,
                    "com.shbunder.marcel",
                    "-MarcelNoLock",
                    "-MarcelSay",
                    "Hi",
                ],
            ],
        )

    def test_fresh_takes_the_app_off_first_so_it_starts_at_the_welcome_screen(self):
        phone = Phone(WELCOME)
        hands_on(phone, "launch", "--fresh")
        self.assertEqual(phone.actions()[2], ["xcrun", "simctl", "uninstall", UDID, "com.shbunder.marcel"])
        self.assertEqual(phone.actions()[3][:3], ["xcrun", "simctl", "install"])


if __name__ == "__main__":
    unittest.main()
