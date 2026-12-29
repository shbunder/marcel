"""The rules every declaration follows, written once.

The declaration (`declare.py`) applies them when a tool is written, and the check anyone can run
(`testing.py`) applies them again to what a client actually receives. Each function returns the
problems it finds, in plain words; an empty list means the rule holds.
"""

import re
from collections.abc import Sequence
from typing import Any

from marcel_kit.words import Words

KIT = 1
"""The version of the kit's promise. A service says which one it was built for."""

AUDIENCES = ('everyone', 'adults', 'owner', 'children-with-permission')
PER = ('member', 'family')
MAX_TOOLS_PER_CONNECTOR = 10
MAX_SUMMARY = 160
VOICES = {'en': 'I ', 'nl': 'Ik '}
"""How a summary starts in each language, in Marcel's voice."""
MAX_ASKS = 200
MAX_BUTTON_WORDS = 3
MAX_BUTTON = 24
MAX_EXAMPLE = 80
NEGATIONS = frozenset({'no', 'not', 'never', "don't", 'dont', 'cancel', 'nope'})

CONNECTOR_ID = re.compile(r'[a-z][a-z0-9_]{0,31}')
ICON = re.compile(r'[a-z0-9.]{1,64}')
"""An Apple SF Symbol name, such as envelope.badge. Whether Apple has it is the app's to find out."""
PNG = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'
"""How every PNG file starts: its signature, then the header of its first part."""
VERB = re.compile(r'[a-z][a-z0-9_]*')
BLANK = re.compile(r'\{([^{}]*)\}')

WRITES_NO_OWN_SOURCE = "changes something, and only a reading tool may be the member's own source"


def kit_problems(kit: object) -> list[str]:
    return [] if kit == KIT and type(kit) is int else [f'built for kit {kit}, and this kit speaks kit {KIT}']


def connector_id_problems(connector_id: object) -> list[str]:
    if isinstance(connector_id, str) and CONNECTOR_ID.fullmatch(connector_id):
        return []
    return [
        f'connector id {connector_id!r} must be lowercase letters, digits and _, start with a letter, at most 32 long'
    ]


def icon_problems(icon: object) -> list[str]:
    if icon is None or (isinstance(icon, str) and ICON.fullmatch(icon)):
        return []
    return [f'icon {icon!r} must be the name of an SF Symbol: lowercase letters, digits and dots, at most 64 long']


def png_problems(file: object, content: bytes) -> list[str]:
    return [] if content.startswith(PNG) else [f'its icon {file} is not a PNG image']


def audience_problems(audience: object) -> list[str]:
    if audience in AUDIENCES:
        return []
    return [f'for {audience!r} must be one of {", ".join(AUDIENCES)}']


def _each_language(what: str, text: object) -> list[tuple[str, object]]:
    """The text with what it is called in a problem, once for each language it comes in."""
    if isinstance(text, Words):
        return [(f'{what} ({language})', said) for language, said in text.said.items()]
    return [(what, text)]


def one_line_problems(what: str, text: object) -> list[str]:
    return [
        f'{where} must be one line that is not empty'
        for where, said in _each_language(what, text)
        if not (isinstance(said, str) and said.strip() and '\n' not in said)
    ]


def summary_problems(summary: object) -> list[str]:
    """What a tool does, in Marcel's voice. A plain text does not say its language, so it may start as in any."""
    if isinstance(summary, Words):
        return [
            problem
            for language, said in summary.said.items()
            for problem in _summary_problems(f'summary ({language})', said, (VOICES[language],))
        ]
    if not isinstance(summary, str):
        return ['needs a marcel/summary']
    return _summary_problems('summary', summary, tuple(VOICES.values()))


def _summary_problems(what: str, summary: str, voices: tuple[str, ...]) -> list[str]:
    problems = one_line_problems(what, summary)
    if not summary.startswith(voices):
        problems.append(f'{what} must start with "{voices[0]}", in Marcel\'s voice')
    if len(summary) > MAX_SUMMARY:
        problems.append(f'{what} must be at most {MAX_SUMMARY} characters, it has {len(summary)}')
    return problems


def tool_name_problems(name: str, connector_id: str, what: str = 'tool') -> list[str]:
    """A tool's name, or a task's (`what`), starts with its connector's id."""
    verb = name.removeprefix(f'{connector_id}_')
    if verb != name and VERB.fullmatch(verb):
        return []
    return [f'{what} name {name!r} must be {connector_id}_<verb>: lowercase letters, digits and _']


def helper_problems(helper: object) -> list[str]:
    """What a connector for a helper says of it: the name of the one tool Marcel sees, what that tool is for, and
    what the helper is told."""
    said = helper if isinstance(helper, dict) else {}
    tool, description, how = said.get('tool'), said.get('description'), said.get('how')
    problems = []
    if not (isinstance(tool, str) and CONNECTOR_ID.fullmatch(tool)):
        problems.append(f'helper: tool {tool!r} must be lowercase letters, digits and _, starting with a letter')
    if not (isinstance(description, str) and description.strip()):
        problems.append('helper: needs a description, which Marcel reads')
    if not (isinstance(how, str) and how.strip()):
        problems.append('helper: needs how, what the helper is told about its steps')
    return problems


def ends_problems(helper: dict[str, Any], readers: Sequence[str]) -> list[str]:
    """`readers`: the reading tools of the helper's connector."""
    ends = helper.get('ends')
    return [] if ends in readers else [f'helper: ends {ends!r} is not a reading tool of this connector']


def asks_problems(asks: object, arguments: set[str]) -> list[str]:
    """The question a writing tool asks: short, with {argument} blanks and [optional parts]."""
    if not isinstance(asks, str) or not asks.strip():
        return ['needs ask=, the question the member is asked']
    problems = [] if len(asks) <= MAX_ASKS else [f'ask must be at most {MAX_ASKS} characters, it has {len(asks)}']
    for blank in BLANK.findall(asks):
        if blank not in arguments:
            problems.append(f"ask: {{{blank}}} is not one of this tool's arguments ({', '.join(sorted(arguments))})")
    # What a blank is replaced by does not matter, as long as it holds no bracket: no test can tell. KIT-1c.
    problems += _bracket_problems(BLANK.sub('', asks))  # pragma: no mutate
    return problems


def _bracket_problems(text: str) -> list[str]:
    """What is left once every {blank} is taken out: no braces, and [ ] in pairs, never nested."""
    problems = []
    if '{' in text:
        problems.append('ask has an unmatched {')
    if '}' in text:
        problems.append('ask has an unmatched }')
    # Starting from None instead would read the same as False everywhere below: no test can tell. KIT-1c.
    open_part = False  # pragma: no mutate
    for character in text:
        if character == '[' and open_part:
            problems.append('ask has an optional part inside another')
        elif character == ']' and not open_part:
            problems.append('ask has an unmatched ]')
        open_part = {'[': True, ']': False}.get(character, open_part)
    if open_part:
        problems.append('ask has an unclosed [')
    return problems


def button_problems(button: object) -> list[str]:
    if not isinstance(button, str) or not button.strip():
        return ['needs button=, the words on the yes button']
    problems = []
    words = button.lower().split()
    if len(words) > MAX_BUTTON_WORDS:
        problems.append(f'button must be at most {MAX_BUTTON_WORDS} words')
    if len(button) > MAX_BUTTON:
        problems.append(f'button must be at most {MAX_BUTTON} characters')
    if NEGATIONS & set(words):
        problems.append(f'button {button!r} must say yes: not a negation')
    return problems


def field_problems(name: object, label: object, help_: object, link: object, per: object) -> list[str]:
    """One field of a sign-in form: a name like a connector id, a one-line label and help, an https link if any."""
    if not (isinstance(name, str) and CONNECTOR_ID.fullmatch(name)):
        return [f'field name {name!r} must be lowercase letters, digits and _, start with a letter, at most 32 long']
    problems = one_line_problems(f'field {name!r}: label', label) + one_line_problems(f'field {name!r}: help', help_)
    if link is not None:
        problems += https_problems(f'field {name!r}: link', link)
    if per not in PER:
        problems.append(f'field {name!r}: per must be member or family')
    return problems


def example_problems(where: str, example: object, secret: object) -> list[str]:
    """The greyed text an empty field shows: one short line, and never on a secret one. `where`: "field 'x'"."""
    if example is None:
        return []
    if secret:
        return [f'{where}: a secret value may not have an example: an example of a secret invites a real one']
    return one_line_problems(f'{where}: example', example) + [
        f'{what} must be at most {MAX_EXAMPLE} characters, it has {len(said)}'
        for what, said in _each_language(f'{where}: example', example)
        if isinstance(said, str) and len(said) > MAX_EXAMPLE
    ]


def list_problems(
    list_id: object, label: object, help_: object, value: object, value_help: object, link: object
) -> list[str]:
    """One list of a connector: an id like a connector's; a one-line label, help and value label; an https link."""
    if not (isinstance(list_id, str) and CONNECTOR_ID.fullmatch(list_id)):
        return [f'list id {list_id!r} must be lowercase letters, digits and _, start with a letter, at most 32 long']
    where = f'list {list_id!r}'
    problems = (
        one_line_problems(f'{where}: label', label)
        + one_line_problems(f'{where}: help', help_)
        + one_line_problems(f'{where}: value', value)
    )
    if value_help is not None:
        problems += one_line_problems(f'{where}: value_help', value_help)
    if link is not None:
        problems += https_problems(f'{where}: link', link)
    return problems


def https_problems(what: str, address: object) -> list[str]:
    return [] if isinstance(address, str) and address.startswith('https://') else [f'{what} must start with https://']


def flag_problems(meta: dict[str, Any], key: str) -> list[str]:
    return [] if type(meta.get(key)) is bool else [f'needs {key} as true or false']
