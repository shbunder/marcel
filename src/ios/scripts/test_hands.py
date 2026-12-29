"""Tests for hands.py, without a simulator: the commands it would run are recorded, and the screen it reads is
made up here in the shape AXe prints it. Run with `make -C src/ios test-scripts`."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

import hands

UDID = "1B42F1F7-F178-41AA-A66A-5C785967FE89"


def node(kind, label=None, value=None, frame=(0, 0, 402, 874), children=(), hidden=False):
    """One element as `axe describe-ui` prints it. `hidden` marks one VoiceOver does not read (accessibilityHidden):
    AXe lists it all the same, but a touch at its place finds what is under it, not it."""
    x, y, width, height = frame
    found = {
        "type": kind,
        "AXLabel": label,
        "AXValue": value,
        "frame": {"x": x, "y": y, "width": width, "height": height},
        "children": list(children),
    }
    if hidden:
        found["hidden"] = True
    return found


def touched(tree, x, y):
    """What a touch at (x, y) finds: the innermost element there that VoiceOver reads, as `axe describe-ui --point`."""
    found = []

    def visit(element):
        if element.get("hidden"):
            return
        frame = element["frame"]
        if frame["x"] <= x < frame["x"] + frame["width"] and frame["y"] <= y < frame["y"] + frame["height"]:
            found.append(element)
        for child in element["children"]:
            visit(child)

    for root in tree:
        visit(root)
    return found[-1] if found else tree[0]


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
        if command[:2] == ["axe", "describe-ui"] and "--point" in command:
            x, y = (float(part) for part in command[command.index("--point") + 1].split(","))
            if y < 40:  # the status bar: AXe cannot touch it, and says so as it does for a real phone
                sys.stderr.write("Error: No translation object returned for simulator.\n")
                raise SystemExit(1)
            return json.dumps(touched(self.shown, x, y))
        if command[:2] == ["axe", "describe-ui"]:
            self.shown = self.screens.pop(0) if len(self.screens) > 1 else self.screens[0]
            return json.dumps(self.shown)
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


class OwnSimulator(unittest.TestCase):
    """Every test runs as a session with a simulator of its own, whatever the shell running the tests has set."""

    def setUp(self):
        self.saved = {name: os.environ.pop(name, None) for name in ("SIM", "MARCEL_SIMULATOR")}
        os.environ["MARCEL_SIMULATOR"] = "Marcel App Test"

    def tearDown(self):
        for name, value in self.saved.items():
            os.environ.pop(name, None)
            if value is not None:
                os.environ[name] = value


class TheSimulator(OwnSimulator):
    def test_is_found_the_way_the_makefile_finds_it(self):
        phone = Phone(WELCOME)
        hands_on(phone, "tap", "Paste the link")
        self.assertEqual(phone.commands[0], ["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"])
        self.assertEqual(phone.commands[1][-1], "27.2")
        self.assertTrue(phone.commands[1][-2].endswith("src/ios/scripts/simulator.py"))

    def test_named_by_sim_is_used_as_it_is(self):
        phone = Phone(WELCOME)
        os.environ["SIM"] = "ANOTHER-UDID"
        hands_on(phone, "type", "hi")
        self.assertEqual(phone.commands, [["axe", "type", "hi", "--udid", "ANOTHER-UDID"]])

    def test_is_looked_up_once_per_command(self):
        phone = Phone(WELCOME, WELCOME, PASTE)
        hands_on(phone, "tap", "Connect")
        lookups = [command for command in phone.commands if command[-1] == "--show-sdk-version"]
        self.assertEqual(len(lookups), 1)

    def test_must_be_one_of_its_own(self):
        del os.environ["MARCEL_SIMULATOR"]
        phone = Phone(WELCOME)
        _, err, code = hands_on(phone, "screen")
        self.assertEqual(code, 1)
        self.assertEqual(phone.commands, [])
        self.assertEqual(err, NOT_OWN)

    def test_is_never_the_everyday_one_that_may_be_paired_with_the_live_marcel(self):
        os.environ["MARCEL_SIMULATOR"] = "Marcel Dev"
        phone = Phone(WELCOME)
        _, err, code = hands_on(phone, "tap", "Connect")
        self.assertEqual(code, 1)
        self.assertEqual(phone.commands, [])
        self.assertEqual(err, NOT_OWN)


NOT_OWN = (
    'hands.py needs a simulator of its own, not "Marcel Dev", which may be paired with the live Marcel. '
    'Set one, for example: export MARCEL_SIMULATOR="Marcel App Test"\n'
)


class RunningACommand(unittest.TestCase):
    def test_gives_back_what_it_printed(self):
        self.assertEqual(hands.run_for_real(["echo", "hi"]), "hi\n")

    def test_that_fails_stops_with_its_own_message_and_code(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            hands.run_for_real(["sh", "-c", "echo no such simulator >&2; exit 3"])
        self.assertEqual((stop.exception.code, err.getvalue()), (3, "no such simulator\n"))

    def test_uses_the_xcode_the_makefile_uses_unless_told(self):
        saved = os.environ.pop("DEVELOPER_DIR", None)
        try:
            self.assertEqual(hands.run_for_real(["sh", "-c", "echo $DEVELOPER_DIR"]), hands.DEVELOPER_DIR + "\n")
            os.environ["DEVELOPER_DIR"] = "/another/Xcode"
            self.assertEqual(hands.run_for_real(["sh", "-c", "echo $DEVELOPER_DIR"]), "/another/Xcode\n")
        finally:
            os.environ.pop("DEVELOPER_DIR", None)
            if saved is not None:
                os.environ["DEVELOPER_DIR"] = saved


class Screen(OwnSimulator):
    def test_lists_what_a_person_sees_with_where_to_tap_it(self):
        out, _, code = hands_on(Phone(WELCOME), "screen")
        self.assertEqual(code, 0)
        self.assertEqual(
            out,
            'Heading "Welcome to Marcel" (201, 215)\n'
            'Button "Paste the link" (201, 426)\n',
        )

    def test_shows_a_question_of_ios_as_it_is_with_no_blank_lines(self):
        out, _, _ = hands_on(Phone(ALERT), "screen")
        self.assertEqual(
            out,
            'Sheet "“Marcel” Would Like to Send You Notifications" (201, 430)\n'
            'Button "Don’t Allow" (120, 522)\n'
            'Button "Allow" (281, 522)\n',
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
            'StaticText "Hello from the tester" (295, 293)\n'
            'TextField "Message to Marcel" = "Message Marcel…" (175, 509)\n'
            'Button "Send" (366, 509)\n'
            "(the keyboard is up)\n",
        )

    def test_knows_the_keyboard_by_its_shift_key_when_there_are_no_suggestions(self):
        chat, keyboard = CHAT_WITH_KEYBOARD[0]["children"]
        keys = node("Group", frame=(0, 583, 402, 291), children=keyboard["children"][2:4])
        without_suggestions = [node("Application", "Marcel", children=[chat, keys])]
        out, _, _ = hands_on(Phone(without_suggestions), "screen")
        self.assertNotIn('"q"', out)
        self.assertTrue(out.endswith('Button "Send" (366, 509)\n(the keyboard is up)\n'))

    def test_knows_the_keyboard_by_its_globe_key_alone(self):
        keyboard = CHAT_WITH_KEYBOARD[0]["children"][1]["children"]
        globe_only = [node("Application", "Marcel", children=[CHAT_WITH_KEYBOARD[0]["children"][0], keyboard[4]])]
        out, _, _ = hands_on(Phone(globe_only), "screen")
        self.assertTrue(out.endswith('Button "Send" (366, 509)\n(the keyboard is up)\n'))

    def test_leaves_out_scroll_bars_both_ways(self):
        bars = [
            node(
                "Application",
                "Marcel",
                children=[
                    node("Slider", "Horizontal scroll bar, 1 page", "0%", frame=(37, 807, 285, 11)),
                    node("Slider", "Vertical scroll bar, 2 pages", "0%", frame=(369, 0, 30, 874)),
                    node("Button", "Send", frame=(344, 487, 44, 44)),
                ],
            )
        ]
        out, _, _ = hands_on(Phone(bars), "screen")
        self.assertEqual(out, 'Button "Send" (366, 509)\n')

    def test_as_json_is_what_axe_printed(self):
        out, _, _ = hands_on(Phone(WELCOME), "screen", "--json")
        self.assertEqual(json.loads(out), WELCOME)

    def test_lists_a_table_row_once_not_the_copies_voiceover_does_not_read(self):
        screen = [node("Group", children=[
            node("StaticText", "Day: Monday, Task: Bins", frame=(14, 672, 55, 18)),
            node("StaticText", "Day: Monday, Task: Bins", frame=(85, 672, 29, 18), hidden=True),
            node("StaticText", "Day", frame=(14, 648, 25, 16), hidden=True),
        ])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertEqual(out, 'StaticText "Day: Monday, Task: Bins" (41, 681)\n')

    def test_lists_what_a_touch_cannot_be_tried_on_such_as_the_status_bar(self):
        screen = [node("Group", children=[node("StaticText", "04:09", frame=(60, 22, 30, 16))])]
        out, err, code = hands_on(Phone(screen), "screen")
        self.assertEqual((out, err, code), ('StaticText "04:09" (75, 30)\n', "", 0))

    def test_lists_a_link_in_a_line_of_words_that_a_touch_finds_as_the_line(self):
        screen = [node("Group", children=[
            node("Link", "electricity bill", frame=(146, 619, 60, 20)),
            node("StaticText", "Pay the electricity bill", frame=(14, 619, 175, 20)),
        ])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertIn('Link "electricity bill" (176, 629)\n', out)

    def test_leaves_out_a_hidden_mark_that_lies_inside_a_word_on_screen(self):
        screen = [node("Group", children=[
            node("StaticText", "Pay the electricity bill", frame=(14, 619, 175, 20)),
            node("StaticText", "•", frame=(14, 619, 8, 20), hidden=True),
        ])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertEqual(out, 'StaticText "Pay the electricity bill" (101, 629)\n')

    def test_shows_a_link_with_no_size_with_its_size_so_the_fault_is_seen(self):
        screen = [node("Group", children=[
            node("StaticText", "Pay the electricity bill", frame=(14, 619, 175, 20)),
            node("Link", "electricity bill", frame=(14, 619, 0, 0)),
        ])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertIn('Link "electricity bill" (14, 619)', out)
        self.assertIn("0 by 0 points", out)

    def test_shows_a_number_as_value_as_its_digits(self):
        screen = [node("Group", children=[node("Cell", "Photo", 12, frame=(0, 100, 100, 100))])]
        out, _, code = hands_on(Phone(screen), "screen")
        self.assertEqual((out, code), ('Cell "Photo" = "12" (50, 150)\n', 0))

    def test_shows_a_value_of_zero_as_0_not_as_nothing(self):
        screen = [node("Group", children=[node("Cell", "Photo", 0, frame=(0, 100, 100, 100))])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertEqual(out, 'Cell "Photo" = "0" (50, 150)\n')

    def test_lists_a_value_of_zero_alone_and_a_touch_finds_it(self):
        screen = [node("Group", children=[node("Slider", None, 0, frame=(0, 100, 100, 100))])]
        out, _, _ = hands_on(Phone(screen), "screen")
        self.assertEqual(out, 'Slider = "0" (50, 150)\n')

    def test_shows_an_element_without_a_value_by_its_label_alone(self):
        screen = [node("Group", children=[node("Button", "Library", frame=(0, 100, 100, 100))])]
        del screen[0]["children"][0]["AXValue"]
        out, _, code = hands_on(Phone(screen), "screen")
        self.assertEqual((out, code), ('Button "Library" (50, 150)\n', 0))


class Tap(OwnSimulator):
    def test_taps_the_middle_of_the_element_with_that_label(self):
        phone = Phone(WELCOME)
        out, _, code = hands_on(phone, "tap", "Paste the link")
        self.assertEqual(code, 0)
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "426", "--udid", UDID]])
        self.assertEqual(out, 'Tapped Button "Paste the link" (201, 426)\n')

    def test_taps_an_element_whose_value_is_a_number_by_its_name(self):
        screen = [node("Application", "Photos", children=[
            node("Cell", "Photo, December 3", 0, frame=(0, 100, 100, 100)),
            node("Button", "Library", 5, frame=(0, 800, 100, 50)),
        ])]
        phone = Phone(screen)
        _, _, code = hands_on(phone, "tap", "Library")
        self.assertEqual(code, 0)
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "50", "-y", "825", "--udid", UDID]])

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

    def test_takes_a_straight_apostrophe_for_a_left_curly_one(self):
        quoted = [node("Application", "Marcel", children=[node("Button", "‘Hi’", frame=(0, 0, 100, 40))])]
        phone = Phone(quoted)
        hands_on(phone, "tap", "'Hi'")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "50", "-y", "20", "--udid", UDID]])

    def test_takes_what_is_on_the_sheet_in_front_as_voiceover_does_not_what_lies_under_it(self):
        # AXe lists what lies under a sheet too; VoiceOver reads only the sheet, which starts at iOS's "dismiss popup".
        field = "Message to Marcel"
        under_a_sheet = [node("Application", "Marcel", children=[
            node("Group", "dismiss popup"),
            node("TextField", field, frame=(0, 740, 402, 44)),
            node("Group", "dismiss popup"),
            node("TextField", field, frame=(0, 780, 402, 44)),
        ])]
        phone = Phone(under_a_sheet)
        hands_on(phone, "tap", field)
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "201", "-y", "802", "--udid", UDID]])

    def test_finds_the_frame_of_the_sheet_in_front(self):
        # The sheet is what follows the last "dismiss popup" beside it; what lies under it has none.
        tree = [node("Application", "Marcel", children=[
            node("Group", children=[node("Group", "dismiss popup"), node("Group", frame=(0, 0, 402, 874))]),
            node("Group", children=[node("Group", "dismiss popup"),
                                    node("Group", frame=(8, 150, 386, 716), children=[node("Button", "Close")])]),
        ])]
        self.assertEqual(hands.sheet(tree), {"x": 8, "y": 150, "width": 386, "height": 716})
        self.assertIsNone(hands.sheet([node("Application", "Marcel", children=[node("Button", "Close")])]))

    def test_keeps_where_an_element_starts_and_how_big_it_is(self):
        [close] = hands.flatten([node("Button", "Close", frame=(340.5, 169, 34.5, 35))])
        self.assertEqual((close.left, close.top, close.width, close.height), (340.5, 169, 34.5, 35))

    def test_takes_the_last_of_two_with_the_same_name_which_is_in_front(self):
        # With the keyboard up, iOS lists no "dismiss popup": the sheet's elements come after what lies under it.
        under_a_sheet = [node("Application", "Marcel", children=[
            node("Button", "Send", frame=(340, 450, 44, 44)),
            node("Button", "Send", frame=(340, 500, 44, 44)),
        ])]
        phone = Phone(under_a_sheet)
        hands_on(phone, "tap", "Send")
        self.assertEqual(phone.actions(), [["axe", "tap", "-x", "362", "-y", "522", "--udid", UDID]])

    def test_does_not_guess_between_two_labels_that_contain_the_words(self):
        phone = Phone(ALERT)
        _, err, code = hands_on(phone, "tap", "Al", "--timeout", "0")
        self.assertEqual(code, 1)
        self.assertEqual(phone.actions(), [])
        self.assertEqual(
            err.split("\n")[0], '"Al" is in more than one thing on screen. Give the whole label. On screen now:'
        )

    def test_never_taps_the_app_as_a_whole(self):
        phone = Phone(PASTE)
        _, _, code = hands_on(phone, "tap", "Marcel", "--timeout", "0")
        self.assertEqual(code, 1)
        self.assertEqual(phone.actions(), [])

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


class Wait(OwnSimulator):
    def test_returns_once_the_words_are_on_screen(self):
        phone = Phone(WELCOME, PASTE)
        out, _, code = hands_on(phone, "wait", "Connect")
        self.assertEqual((out, code), ('Button "Connect" (201, 386)\n', 0))
        self.assertEqual(phone.slept, 0.5)

    def test_finds_words_inside_a_longer_text(self):
        phone = Phone(CHAT_WITH_KEYBOARD)
        _, _, code = hands_on(phone, "wait", "from the")
        self.assertEqual(code, 0)

    def test_takes_the_first_of_several_that_contain_the_words(self):
        out, _, code = hands_on(Phone(ALERT), "wait", "Al")
        self.assertEqual((out, code), ('Button "Don’t Allow" (120, 522)\n', 0))

    def test_fails_when_they_never_come(self):
        phone = Phone(WELCOME)
        _, err, code = hands_on(phone, "wait", "Heard 1.", "--timeout", "2")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith('Nothing called "Heard 1." on screen after 2 s.'))


class Actions(OwnSimulator):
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


class Launch(OwnSimulator):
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
