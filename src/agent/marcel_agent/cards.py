"""MAR-227: Marcel shows a card in the conversation, described in A2UI.

The `show` tool takes an A2UI description of a card: its components, as an A2UI `updateComponents` message lists them,
the one with the id `root` at the top. marcel-agent checks it against the one A2UI version it pins (A2UI_VERSION) and
its basic catalogue, and sends it to the app as an AG-UI activity with the tool's result, written by the server as the
card of a connection offered is (MAR-8): never sent to the model. It is kept with that result, so it comes back with
the conversation.

Only A2UI's basic parts are taken: Text, Image, Row, Column, List and Button, each with plain values only (a card has
no data model and calls no function). So a card never has a field to type in. A button's event only puts its
`userMessage` in the member's message field, which the app does; it sends nothing by itself. Beyond that a card never
asks for a password or a code, and never looks like a question that asks the member's yes (MAR-10): those words are
refused.
"""

import re
from collections.abc import Callable, Mapping
from typing import Any

from pydantic_ai import RunContext, Tool, ToolFailed, ToolReturn
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.toolsets import FunctionToolset

SHOW = 'show'
"""The tool's name."""

CARD = 'a2ui_card'
"""The kind of AG-UI activity a card goes to the app as, and is kept as."""

A2UI_VERSION = '1.0'
"""The A2UI version cards are checked against, and which the app draws: the current one (0.8 is deprecated)."""

ROOT = 'root'
"""The id of the component at the top of a card, as A2UI names it."""

MOST_COMPONENTS = 60
MOST_DEPTH = 8
MOST_CHARACTERS = 4000

_TEXT_VARIANTS = frozenset({'h1', 'h2', 'h3', 'h4', 'h5', 'caption', 'body'})
_IMAGE_FITS = frozenset({'contain', 'cover', 'fill', 'none', 'scaleDown'})
_IMAGE_VARIANTS = frozenset({'icon', 'avatar', 'smallFeature', 'mediumFeature', 'largeFeature', 'header'})
_JUSTIFY = frozenset({'start', 'center', 'end', 'spaceBetween', 'spaceAround', 'spaceEvenly', 'stretch'})
_ALIGN = frozenset({'start', 'center', 'end', 'stretch'})
_DIRECTIONS = frozenset({'vertical', 'horizontal'})
_BUTTON_VARIANTS = frozenset({'default', 'primary', 'borderless'})

_SECRETS = re.compile(
    r'passwor|passcode|wachtwoord|pincode|\bpin\b|\bcode\b|verification|one-time|\botp\b',
    re.IGNORECASE,
)
"""Words of a card that would ask for a password or a code. A card never does: the app's own sign-in does that."""

_YES_OR_NO = frozenset(
    {
        'yes', 'no', 'ok', 'okay', 'approve', 'allow', 'accept', 'confirm', 'deny', 'reject', 'decline', 'agree',
        'ja', 'nee', 'oké', 'goedkeuren', 'toestaan', 'akkoord', 'bevestigen', 'weigeren', 'afwijzen',
    }
)  # fmt: skip
"""Button words that would make a card look like a question asking the member's yes (MAR-10), which only the server's
own questions do."""


class _RefusedError(Exception):
    """Why a card is not shown, in words the model can act on."""


def check_card(components: object) -> str | None:
    """Why the card is refused, or None when it is a valid card of A2UI_VERSION with only the basic parts."""
    try:
        _Check(components).run()
    except _RefusedError as refused:
        return str(refused)
    return None


class _Check:
    def __init__(self, components: object) -> None:
        self.components = components
        self.by_id: dict[str, Mapping[str, Any]] = {}
        self.used: set[str] = set()
        self.words: list[str] = []

    def run(self) -> None:
        if not isinstance(self.components, list):
            raise _RefusedError('`components` must be a list of components.')
        if not self.components:
            raise _RefusedError('A card needs at least one component.')
        if len(self.components) > MOST_COMPONENTS:
            raise _RefusedError(f'A card has at most {MOST_COMPONENTS} components.')
        for component in self.components:
            self._read(component)
        if ROOT not in self.by_id:
            raise _RefusedError(f'There is no component with the id {ROOT}: the card starts there.')
        self._walk(ROOT, depth=1)
        self._all_used_and_said_well()

    def _all_used_and_said_well(self) -> None:
        if stray := [key for key in self.by_id if key not in self.used]:
            raise _RefusedError(f'Every component must be under the root; these are not: {", ".join(stray)}.')
        if sum(len(words) for words in self.words) > MOST_CHARACTERS:
            raise _RefusedError(f'The card is too long: at most {MOST_CHARACTERS} characters of words.')
        for words in self.words:
            if _SECRETS.search(words):
                raise _RefusedError(
                    'A card never asks for a password or a code: the person signs in in the app itself. '
                    f'Leave out "{words}".'
                )

    def _read(self, component: object) -> None:
        if not isinstance(component, dict) or not isinstance(key := component.get('id'), str) or not key:
            raise _RefusedError('Each component needs an id, a word of its own.')
        kind = component.get('component')
        if not isinstance(kind, str):
            raise _RefusedError(f'{key}: a component is {{"id": "...", "component": "<Kind>", ...its properties}}.')
        if kind not in _KINDS:
            raise _RefusedError(f'{key}: {kind} is not one of the parts a card can have: {", ".join(_KINDS)}.')
        if key in self.by_id:
            raise _RefusedError(f'two components have the id {key}.')
        self.by_id[key] = component

    def _walk(self, key: str, depth: int) -> None:
        if key not in self.by_id:
            raise _RefusedError(f'There is no component {key}.')
        if key in self.used:
            raise _RefusedError(f'{key} is used more than once: each component has one place in the card.')
        if depth > MOST_DEPTH:
            raise _RefusedError(f'The card is too deep: at most {MOST_DEPTH} components inside each other.')
        self.used.add(key)
        component = self.by_id[key]
        for child in _KINDS[component['component']](self, key, component):
            self._walk(child, depth + 1)

    # The parts, each giving the ids of its children.

    def _text(self, key: str, props: Mapping[str, Any]) -> list[str]:
        _only(key, props, required={'text'}, optional={'variant'})
        self.words.append(_plain(key, props, 'text'))
        _one_of(key, props, 'variant', _TEXT_VARIANTS)
        return []

    def _image(self, key: str, props: Mapping[str, Any]) -> list[str]:
        _only(key, props, required={'url'}, optional={'fit', 'variant'})
        if not _plain(key, props, 'url').startswith('https://'):
            raise _RefusedError(f'{key}: an image is shown from an https:// address only.')
        _one_of(key, props, 'fit', _IMAGE_FITS)
        _one_of(key, props, 'variant', _IMAGE_VARIANTS)
        return []

    def _row_or_column(self, key: str, props: Mapping[str, Any]) -> list[str]:
        _only(key, props, required={'children'}, optional={'justify', 'align'})
        _one_of(key, props, 'justify', _JUSTIFY)
        _one_of(key, props, 'align', _ALIGN)
        return _children(key, props)

    def _list(self, key: str, props: Mapping[str, Any]) -> list[str]:
        _only(key, props, required={'children'}, optional={'direction', 'align'})
        _one_of(key, props, 'direction', _DIRECTIONS)
        _one_of(key, props, 'align', _ALIGN)
        return _children(key, props)

    def _button(self, key: str, props: Mapping[str, Any]) -> list[str]:
        _only(key, props, required={'child', 'action'}, optional={'variant'})
        _one_of(key, props, 'variant', _BUTTON_VARIANTS)
        label = props['child']
        if not isinstance(label, str) or label not in self.by_id:
            raise _RefusedError(f"{key}: there is no component {label} for the button's words.")
        if self.by_id[label]['component'] != 'Text':
            raise _RefusedError(f"{key}: a button's child is a Text, its words.")
        words = _plain(label, self.by_id[label], 'text')
        # Extra letters among those stripped change nothing a label can say.
        if words.strip().strip('!.?').lower() in _YES_OR_NO:  # pragma: no mutate
            raise _RefusedError(
                f'{key}: "{words}" would make the card look like a question asking the person\'s yes, which a card '
                'never is. Name what the button puts in their message instead.'
            )
        if fills := _event(key, props['action']).get('userMessage'):
            self.words.append(fills)
        return [label]


def _only(key: str, props: Mapping[str, Any], *, required: set[str], optional: set[str]) -> None:
    given = set(props) - {'id', 'component'}
    if missing := required - given:
        raise _RefusedError(f'{key}: {", ".join(sorted(missing))} is missing.')
    if unknown := given - required - optional:
        raise _RefusedError(f'{key}: {", ".join(sorted(unknown))} is not taken here.')


def _plain(component: str, props: Mapping[str, Any], key: str) -> str:
    value = props.get(key)
    if not isinstance(value, str):
        raise _RefusedError(f'{component}: {key} is plain words: a card has no data to bind to and calls no function.')
    return value


def _one_of(component: str, props: Mapping[str, Any], key: str, allowed: frozenset[str]) -> None:
    # A list or an object cannot be looked up in the set: it is refused as any other wrong choice.
    if key in props and (not isinstance(props[key], str) or props[key] not in allowed):
        raise _RefusedError(f'{component}: {key} is one of {", ".join(sorted(allowed))}.')


def _children(key: str, props: Mapping[str, Any]) -> list[str]:
    children = props['children']
    if not isinstance(children, list) or not all(isinstance(child, str) for child in children):
        raise _RefusedError(f'{key}: children is a list of ids, ["<id>", ...]: a card has no data to repeat.')
    return children


def _event(key: str, action: object) -> Mapping[str, Any]:
    """A button's action is an event (never a function call), with plain words only."""
    event = action.get('event') if isinstance(action, dict) and set(action) == {'event'} else None
    if (
        not isinstance(event, dict)
        or not isinstance(event.get('name'), str)
        or set(event) - {'name', 'userMessage', 'context'}
        or not isinstance(event.get('userMessage', ''), str)
        or not _plain_context(event.get('context', {}))
    ):
        raise _RefusedError(
            f'{key}: a button\'s action is {{"event": {{"name": "...", "userMessage": "<what it puts in the '
            'message>"}}.'
        )
    return event


def _plain_context(context: object) -> bool:
    return isinstance(context, dict) and all(isinstance(value, str) for value in context.values())


_KINDS: dict[str, Callable[[_Check, str, Mapping[str, Any]], list[str]]] = {
    'Text': _Check._text,
    'Image': _Check._image,
    'Row': _Check._row_or_column,
    'Column': _Check._row_or_column,
    'List': _Check._list,
    'Button': _Check._button,
}


def card_words(components: list[dict[str, Any]]) -> str:
    """The card's words in reading order, a line each: for an export, and whatever cannot draw the card."""
    by_id = {component['id']: component for component in components}
    lines: list[str] = []

    def walk(key: str) -> None:
        component = by_id[key]
        if component['component'] == 'Text':
            lines.append(component['text'])
        for child in [component['child']] if 'child' in component else component.get('children', []):
            walk(child)

    walk(ROOT)
    return '\n'.join(lines)


class ShowCards(AbstractCapability[Any]):
    """The `show` tool. Not for a job running on its own: nobody is looking, and its results are not in the
    conversation (agent.HIDDEN_WHEN_UNATTENDED)."""

    def __init__(self) -> None:
        super().__init__()
        # A fixed id, so its tool is described the same way every turn and the prompt cache holds.
        self.id = SHOW

    def get_toolset(self) -> FunctionToolset[Any]:
        # Named on purpose, though the function's own name is the same: so leaving it out changes nothing.
        return FunctionToolset([Tool(show, name=SHOW)])  # pragma: no mutate


async def show(ctx: RunContext[Any], components: list[dict[str, Any]]) -> ToolReturn:
    """Put a card under your words: a small, tidy view of something better seen than read, as times, a short list,
    a few choices or a picture. Described in A2UI version 1.0: the components of an updateComponents message, from
    A2UI's basic catalogue, the one with the id "root" at the top.

    The parts a card can have, each `{"id": "<a word>", "component": "<Kind>", ...}`, with plain values only:
    - Text: `"text": "..."`, `"variant": "h1".."h5" | "body" | "caption"`
    - Image: `"url": "https://..."`
    - Row, Column: `"children": ["<id>", ...]`; List the same, with `"direction"`.
    - Button: `"child": "<id of a Text: its words>"`, `"action": {"event": {"name": "fill", "userMessage": "<what it
      puts in the person's message>"}}`

    A button only puts its userMessage (or else its words) in the person's message field, for them to send or change:
    it never sends or does anything by itself. Never ask for a password or a code in a card, and never make it a
    yes-or-no question.

    Args:
        components: Every component of the card, each used once, all under the one with the id "root".
    """
    if (refused := check_card(components)) is not None:
        raise ToolFailed(f'The card was not shown: {refused}')
    card = {
        'type': 'ACTIVITY_SNAPSHOT',
        'messageId': f'{ctx.tool_call_id}-card',
        'activityType': CARD,
        'content': {'version': A2UI_VERSION, 'components': components, 'text': card_words(components)},
    }
    return ToolReturn(SHOWN, metadata=card)


SHOWN = (
    'The card is shown under your words. Its buttons only put their words in the message field; the app never sends '
    'one by itself, so wait for what the person sends.'
)
