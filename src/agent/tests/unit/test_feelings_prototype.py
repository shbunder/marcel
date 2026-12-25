"""MAR-192, a prototype that never lands: what can be shown of the three ways without a real model."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from tests.evals import run
from tests.evals.feelings.trial import UNSEEN, Ledger
from tests.evals.feelings.ways import SHOWN, TOOL, Sieve, the_way, without_markers

TEXT = 'Hi [there] [[x]] [[feeling:sad reaction]]\n\nSo sorry [[feeling:happy]] ok [[feel'


@pytest.mark.parametrize('size', range(1, 12))
def test_the_marker_is_taken_out_however_the_text_is_cut(size: int) -> None:
    found: list[tuple[str, bool]] = []
    sieve = Sieve(lambda feeling, reaction: found.append((feeling, reaction)))
    given = ''.join(sieve.give(TEXT[at : at + size]) for at in range(0, len(TEXT), size)) + sieve.rest()
    assert given == without_markers(TEXT) == 'Hi [there] [[x]] So sorry ok [[feel'
    assert found == [('sad', True), ('happy', False)]


def _task(*turns: str) -> run.Task:
    return run.Task(name='feelings', turns=turns, checks=())


def test_a_marker_in_the_reply_never_reaches_the_app(tmp_path: Path) -> None:
    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        assert info.instructions is not None and '[[feeling:' in info.instructions
        for piece in ('[[feel', 'ing:happy re', 'action]]', '\n\nWell ', 'done!'):
            yield piece

    SHOWN.clear()
    with the_way('marker'):
        result = run.run_task(_task('I won!'), tmp_path, model=FunctionModel(stream_function=reply))
    assert result.outcome.replies == ('Well done!',)
    assert SHOWN[0].feelings == [('happy', True)]


def test_a_tool_called_beside_the_words_ends_the_turn_there(tmp_path: Path) -> None:
    asked: list[list[ModelMessage]] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        asked.append(list(messages))
        yield f'Words {len(asked)}.'
        if len(asked) == 1:
            yield {1: DeltaToolCall(name=TOOL, json_args='{"feeling": "happy", "reaction": true}', tool_call_id='f1')}

    SHOWN.clear()
    with the_way('tool'):
        result = run.run_task(_task('I won!', 'And now?'), tmp_path, model=FunctionModel(stream_function=reply))
    assert result.outcome.endings == ('success', 'success')
    assert result.outcome.replies == ('Words 1.', 'Words 2.')
    assert [shown.feelings for shown in SHOWN] == [[('happy', True)], []]
    # The next message holds the call's result, which Claude insists on.
    assert any(
        isinstance(part, ToolReturnPart) and part.tool_call_id == 'f1'
        for message in asked[1]
        if isinstance(message, ModelRequest)
        for part in message.parts
    )


def test_a_tool_called_before_the_words_asks_the_model_again(tmp_path: Path) -> None:
    asked: list[int] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        asked.append(1)
        if len(asked) == 1:
            yield {0: DeltaToolCall(name=TOOL, json_args='{"feeling": "sad"}', tool_call_id='f1')}
        else:
            yield 'So sorry.'

    with the_way('tool'):
        result = run.run_task(_task('My cat died'), tmp_path, model=FunctionModel(stream_function=reply))
    assert result.outcome.replies == ('So sorry.',)
    assert len(asked) == 2


def test_no_call_starts_once_the_ledger_on_disk_is_near_the_cap(tmp_path: Path) -> None:
    """The cap holds over every run of the ticket: a new run reads what the ones before it spent."""

    def spend(tokens: int) -> Ledger:
        ledger = Ledger(tmp_path / 'ledger.jsonl', 'test')
        ledger.check()
        ledger.lines.append(
            '2026-12-25T00:00:00 model answered: model=claude-opus-5-5 provider=anthropic finish=stop member=ann '
            f'input=0 cache_write=0 cache_read=0 output={tokens} run=message'
        )
        return ledger

    assert spend(1_000_000).spent == 20
    # A call that broke off left no line, and is counted at its dearest.
    Ledger(tmp_path / 'ledger.jsonl', 'test').check()
    assert Ledger(tmp_path / 'ledger.jsonl', 'test').spent == 20 + UNSEEN
    spend(700_000)
    with pytest.raises(run.CapReachedError):
        Ledger(tmp_path / 'ledger.jsonl', 'test').check()
