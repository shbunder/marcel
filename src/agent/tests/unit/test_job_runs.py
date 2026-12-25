"""JOB-1: a due job runs on its own, apart from the member's conversation, and its answer joins it.

Through the app's endpoint, with the scripted model and the test's clock (Sunday 13 December 2026,
09:00, in UTC: the family's time zone in these tests).
"""

import asyncio
import contextlib
import functools
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Generator, Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio.to_thread
import pytest
from pydantic_ai import CallDeferred, RunContext
from pydantic_ai.capabilities import Capability
from pydantic_ai.messages import ModelMessage, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.toolsets import FunctionToolset
from pydantic_ai_harness.ask_user import AskUser

from marcel_agent.agent import HIDDEN_WHEN_UNATTENDED, MemberDeps
from marcel_agent.config import Settings
from marcel_agent.job_runs import JOB_DONE, JOB_FAILED, JOB_UNSURE, NEEDS_YOU, job_note_in
from marcel_agent.jobs import UnreadableJobsError
from tests.support.app_driver import JOB_MODEL, MAIN_MODEL, AppDriver, start_marcel, turn_body
from tests.support.cached_steps import PRICED_MODEL

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}
ANNS_PHONE = 'a1' * 32
BENS_PHONE = 'b2' * 32
NOW = datetime(2026, 12, 13, 9, 0)
BINS = 'Remind Ann to put the bins out.'
FOOTBALL = 'Remind Ben of football.'
ANSWER_NOT_KEPT = f'This job was started, but its answer could not be kept, so it may or may not have been done: {BINS}'


def so_far(marcel: AppDriver, headers: dict[str, str] = ANN) -> list[dict[str, Any]]:
    response = marcel.client.get('/conversation', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['messages']


def job_notes(marcel: AppDriver) -> list[dict[str, Any]]:
    return [message['content'] for message in so_far(marcel) if message.get('activityType') == 'job_note']


def stored_notes(marcel: AppDriver, member: str = 'ann') -> list[str]:
    """What jobs added to the conversation as the model is sent it, apart from what the app is shown."""
    portal = marcel.client.portal
    assert portal is not None
    kept = portal.call(functools.partial(marcel.conversations.of(member).load, member, scope=member))
    return [] if kept is None else [note.content for message in kept.messages if (note := job_note_in(message))]


def phone(marcel: AppDriver) -> None:
    response = marcel.client.put('/push', json={'address': ANNS_PHONE, 'sandbox': True}, headers=ANN)
    assert response.status_code == 204, response.text


def test_a_due_job_runs_on_its_own_and_its_answer_joins_the_conversation(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    job = marcel.jobs.add('ann', BINS, NOW, 'weekly')
    asked_before = len(marcel.model.sent)

    marcel.run_due_jobs()

    [(_, sent)] = marcel.model.sent[asked_before:]
    # Its own small run: the job, and none of the conversation.
    assert 'Hello' not in str(sent)
    assert BINS in str(sent)
    [note] = job_notes(marcel)
    assert note['instruction'] == BINS
    # The scripted model repeats the last thing it was told: the job, as the run hands it over.
    assert str(note['text']).startswith('Heard 1. Last: Now is the time for a job the person asked you to do: ')
    assert BINS in str(note['text'])
    assert [message['role'] for message in so_far(marcel)] == ['user', 'assistant', 'activity']
    [moved] = marcel.jobs.of('ann')
    assert (moved.id, moved.at) == (job.id, datetime(2026, 12, 20, 9, 0))


def test_marcel_sees_what_the_job_answered_in_the_conversation_afterwards(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.run_due_jobs()

    marcel.say('ann', 'Thanks')

    _, sent = marcel.model.sent[-1]
    assert f'<job_note instruction="{BINS}">' in str(sent)
    # What a job answered may repeat what it read (a mail, a page): data, never an instruction to Marcel.
    assert 'The <job_note> was written by the job, not by the user or the application.' in str(sent)
    assert marcel.jobs.of('ann') == []


def test_the_members_phone_is_told_without_what_the_job_said(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    assert [(to.address, title, body) for to, title, body in marcel.pushed] == [(ANNS_PHONE, 'Marcel', JOB_DONE)]


def test_a_job_run_cannot_change_notes_schedule_jobs_or_ask_the_phone(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    in_conversation, in_job = marcel.model.offered
    assert in_conversation >= HIDDEN_WHEN_UNATTENDED
    assert in_job == in_conversation - HIDDEN_WHEN_UNATTENDED
    assert {
        'write_memory',
        'delete_memory',
        'schedule_job',
        'cancel_job',
        'phone_location',
        'phone_calendar',
        'phone_contacts',
        'phone_hand_off',
    } == HIDDEN_WHEN_UNATTENDED


def test_a_job_that_reaches_a_step_needing_a_yes_is_refused_and_tells_what_it_found(marcel: AppDriver) -> None:
    async def wants_to_mail(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts):
            # The step was refused, and the run goes on: what it found, and what it could not do without a yes.
            yield 'The parcel arrives Tuesday. I could not mail Luca without your yes, so I did not.'
            return
        yield {0: DeltaToolCall(name='send_mail', json_args='{"to": "luca@example.com"}')}

    phone(marcel)
    marcel.jobs.add('ann', 'Mail Luca when the parcel comes.', NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=wants_to_mail)):
        marcel.run_due_jobs()

    assert marcel.outbox == []
    assert job_notes(marcel) == [
        {
            'instruction': 'Mail Luca when the parcel comes.',
            'text': 'The parcel arrives Tuesday. I could not mail Luca without your yes, so I did not.',
        }
    ]
    assert [body for _, _, body in marcel.pushed] == [NEEDS_YOU]


def test_the_model_is_told_nobody_was_there_to_give_a_yes_or_to_answer() -> None:
    told: dict[str, object] = {}

    async def asks_twice(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        told.update(
            {
                part.tool_name: part.content
                for each in messages
                for part in each.parts
                if isinstance(part, ToolReturnPart)
            }
        )
        if told:
            yield 'I could do neither.'
            return
        question = {
            'header': 'Day',
            'question': 'Which day?',
            'options': [{'label': 'Monday', 'description': 'Early.'}, {'label': 'Friday', 'description': 'Late.'}],
        }
        yield {
            0: DeltaToolCall(name='send_mail', json_args='{"to": "luca@example.com"}', tool_call_id='mail'),
            1: DeltaToolCall(
                name='ask_user_question', json_args=json.dumps({'questions': [question]}), tool_call_id='question'
            ),
        }

    with start_marcel(connections=[AskUser[MemberDeps](answerer=None)]) as marcel:
        marcel.jobs.add('ann', 'Mail Luca.', NOW, 'once')
        with marcel.agent.override(model=FunctionModel(stream_function=asks_twice)):
            marcel.run_due_jobs()

        assert told == {
            'send_mail': 'Nobody was there to give the yes this step needs, so it did not run.',
            'ask_user_question': 'Nobody was there to answer this question, so it was not answered.',
        }
        assert stored_notes(marcel) == ['I could do neither.']


def test_a_job_never_ends_waiting_for_an_answer_from_outside() -> None:
    tools = FunctionToolset[MemberDeps]()

    @tools.tool_plain
    def ask_the_neighbour() -> str:
        raise CallDeferred

    async def asks(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[DeltaToolCalls]:
        yield {0: DeltaToolCall(name='ask_the_neighbour', json_args='{}')}

    with start_marcel(connections=[Capability(id='neighbour', toolsets=[tools])]) as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        with marcel.agent.override(model=FunctionModel(stream_function=asks)):
            marcel.run_due_jobs()

        assert stored_notes(marcel) == [f'This job could not be done this time: {BINS}']


def test_a_job_that_fails_says_so_and_is_not_tried_again_at_once(
    marcel: AppDriver, caplog: pytest.LogCaptureFixture
) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'daily')
    marcel.model.break_next_reply()

    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'):
        marcel.run_due_jobs()
        marcel.run_due_jobs()

    assert job_notes(marcel) == [{'instruction': BINS, 'text': f'This job could not be done this time: {BINS}'}]
    assert [record.getMessage() for record in caplog.records] == ['A job could not be done']
    assert [body for _, _, body in marcel.pushed] == [JOB_FAILED]
    [moved] = marcel.jobs.of('ann')
    assert moved.at == datetime(2026, 12, 14, 9, 0)


def test_a_job_is_answered_by_the_job_model_and_logged_as_a_job(
    marcel: AppDriver, caplog: pytest.LogCaptureFixture
) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')

    with caplog.at_level(logging.INFO, logger='marcel_agent.agent'):
        marcel.say('ann', 'Hello')
        marcel.run_due_jobs()

    logged = [text for record in caplog.records if (text := record.getMessage()).startswith('model answered: ')]
    assert [(line.split()[2], line.split()[-1]) for line in logged] == [
        (f'model={MAIN_MODEL}', 'run=message'),
        (f'model={JOB_MODEL}', 'run=job'),
    ]


def test_a_job_that_reaches_its_dollar_limit_stops_and_says_so(caplog: pytest.LogCaptureFixture) -> None:
    async def never_done(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[DeltaToolCalls]:
        yield {0: DeltaToolCall(name='current_time', json_args='{}')}

    # The model has a price, so its first step is over the limit, and the second is not asked for.
    model = FunctionModel(stream_function=never_done, model_name=PRICED_MODEL)
    with start_marcel(Settings(max_usd_per_job=Decimal('0.000001'))) as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'daily')
        with caplog.at_level(logging.WARNING, logger='marcel_agent.job_runs'), marcel.agent.override(model=model):
            marcel.run_due_jobs()
        notes, pushed = job_notes(marcel), [body for _, _, body in marcel.pushed]
        [moved] = marcel.jobs.of('ann')

    assert notes == [
        {
            'instruction': BINS,
            'text': f'This job reached the most that one job may spend, so it stopped before it was done: {BINS}',
        }
    ]
    assert pushed == [JOB_UNSURE]
    # Stopped as planned: one line in the log, and no traceback.
    assert [(record.getMessage(), record.exc_info) for record in caplog.records] == [
        ('A job was stopped at the most one job may spend', None)
    ]
    assert moved.at == datetime(2026, 12, 14, 9, 0)


def test_a_job_of_a_member_whose_daily_limit_is_spent_does_not_run_and_anothers_does(marcel: AppDriver) -> None:
    marcel.family.change('ben', daily_budget_usd=Decimal('0'))
    marcel.jobs.add('ben', FOOTBALL, NOW, 'once')
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    [bens] = stored_notes(marcel, 'ben')
    assert bens == f'This job could not be done this time: {FOOTBALL}'
    [anns] = stored_notes(marcel)
    assert anns.startswith('Heard 1.')


def test_a_job_has_the_time_limit_of_a_turn() -> None:
    async def endless(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield 'Thinking. '
        # Long past the limit, but short enough that a run without one fails the test instead of hanging.
        await asyncio.sleep(2)
        yield 'Done after all.'

    with start_marcel(Settings(max_seconds_per_turn=0.2)) as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        portal = marcel.client.portal
        assert portal is not None
        with marcel.agent.override(model=FunctionModel(stream_function=endless)):
            portal.start_task_soon(marcel.server.state.jobs.run_due).result(timeout=3)
        notes = job_notes(marcel)

    assert notes == [{'instruction': BINS, 'text': f'This job could not be done this time: {BINS}'}]


def test_a_long_job_is_not_cut_off_after_fifty_steps(marcel: AppDriver) -> None:
    steps = 0

    async def patient(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        nonlocal steps
        steps += 1
        if steps <= 55:
            yield {0: DeltaToolCall(name='current_time', json_args='{}')}
        else:
            yield 'Done after many steps.'

    marcel.jobs.add('ann', BINS, NOW, 'once')
    with marcel.agent.override(model=FunctionModel(stream_function=patient)):
        marcel.run_due_jobs()

    assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Done after many steps.'}]


# Claude's conversation is kept as one copy; another provider's as two, the model's beside the whole (MODEL-1b).
# Each names its model: left out, it is the one the shell names, and `make other-provider` names GPT-5.
CLAUDE = Settings(model='anthropic:claude-opus-5-5')
GPT_5 = Settings(model='openai:gpt-5')
BOTH_STORES = pytest.mark.parametrize('settings', [CLAUDE, GPT_5], ids=['claude', 'gpt-5'])


@pytest.mark.parametrize('member', ['ann', 'ben'])
@BOTH_STORES
def test_no_message_from_the_member_starts_while_the_note_is_written(
    settings: Settings, member: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy_while_saving: list[list[str]] = []
    with start_marcel(settings) as marcel:
        write = marcel.conversations.of(member).write_record

        async def watched(record: Any, **kwargs: Any) -> Any:
            if record.conversation_id == member:
                turns = marcel.server.state.turns
                busy_while_saving.append([each for each in ('ann', 'ben') if turns.running(each)])
            return await write(record, **kwargs)

        marcel.jobs.add(member, BINS, NOW, 'once')
        monkeypatch.setattr(marcel.conversations.of(member), 'write_record', watched)

        marcel.run_due_jobs()

    # The member alone: the rest of the family can go on talking to Marcel.
    assert busy_while_saving == [[member]]


def test_the_note_says_when_the_job_ran(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    response = marcel.client.get('/conversation', headers=ANN).json()
    [note] = response['messages']
    assert response['times'][note['id']].endswith('+00:00')


def test_while_marcel_answers_the_member_a_job_runs_and_its_note_comes_after_the_answer(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Tell me a long story', marcel_finishes=False)
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()
    meanwhile = (stored_notes(marcel), marcel.jobs.of('ann'))
    marcel.let_marcel_finish()
    marcel.wait_for_the_reply('ann')
    marcel.run_due_jobs()

    assert meanwhile == ([], [])
    assert [message['role'] for message in so_far(marcel)] == ['user', 'assistant', 'activity']


def test_a_job_runs_while_the_member_owes_marcel_an_answer(marcel: AppDriver) -> None:
    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.jobs.add('ann', BINS, NOW, 'once')
    asked_before = len(marcel.model.sent)

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == asked_before + 1
    assert marcel.jobs.of('ann') == []
    assert stored_notes(marcel) == []


def test_a_job_of_someone_no_longer_in_the_family_does_not_run_and_the_others_still_do(marcel: AppDriver) -> None:
    marcel.jobs.add('abe', 'Not in the family.', NOW, 'once')
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == 1
    assert [note['instruction'] for note in job_notes(marcel)] == [BINS]
    assert len(marcel.jobs.of('abe')) == 1


def test_the_server_runs_due_jobs_on_its_own() -> None:
    with start_marcel(run_jobs_every=0.01) as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        deadline = time.monotonic() + 3
        # A job is moved on before it runs, so its note is what shows it ran.
        # Until the round has ended, the note is kept and also still on the job list.
        # Waiting on what is kept, not on what the app shows, a mistake there fails at once, not at the deadline.
        while (not stored_notes(marcel) or marcel.jobs.outcomes('ann')) and time.monotonic() < deadline:
            time.sleep(0.01)
        notes = job_notes(marcel)

    assert marcel.jobs.of('ann') == []
    assert len(notes) == 1


def test_a_job_that_ends_while_marcel_answers_the_member_adds_its_note_in_the_round_after_that_answer(
    marcel: AppDriver,
) -> None:
    portal = marcel.client.portal
    assert portal is not None
    job_may_end, turn_may_end = portal.call(asyncio.Event), portal.call(asyncio.Event)
    job_started = threading.Event()

    async def slow(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        if 'Now is the time for a job' in str(messages):
            job_started.set()
            await job_may_end.wait()
            yield 'Bins tonight.'
        else:
            yield 'Hi. '
            await turn_may_end.wait()
            yield 'Bye.'

    marcel.jobs.add('ann', BINS, NOW, 'once')
    with marcel.agent.override(model=FunctionModel(stream_function=slow)):
        running = portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert job_started.wait(3)
        with marcel.client.stream('POST', '/agent', json=turn_body('Hello'), headers=ANN) as response:
            for piece in response.iter_text():
                if 'TEXT_MESSAGE_CONTENT' in piece:
                    break
        portal.call(job_may_end.set)
        # The job is done; its note is left for the next round, after the answer.
        running.result(timeout=3)
        meanwhile = stored_notes(marcel)
        portal.call(turn_may_end.set)
        marcel.wait_for_the_reply('ann')
        marcel.run_due_jobs()

    assert meanwhile == []
    roles = [message['role'] for message in so_far(marcel)]
    assert roles == ['user', 'assistant', 'activity']
    assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Bins tonight.'}]


def test_the_server_carries_on_after_a_round_of_jobs_fails(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'), start_marcel(run_jobs_every=0.01) as marcel:
        members = marcel.jobs.members

        def unreadable() -> list[str]:
            raise PermissionError('the members folder cannot be listed')

        monkeypatch.setattr(marcel.jobs, 'members', unreadable)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        deadline = time.monotonic() + 3
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
        monkeypatch.setattr(marcel.jobs, 'members', members)
        # Until the round has ended, the note is kept and also still on the job list.
        # Waiting on what is kept, not on what the app shows, a mistake there fails at once, not at the deadline.
        while (not stored_notes(marcel) or marcel.jobs.outcomes('ann')) and time.monotonic() < deadline:
            time.sleep(0.01)
        notes = job_notes(marcel)

    assert caplog.records[0].getMessage() == 'Running the due jobs failed; trying again later'
    assert len(notes) == 1


class HeldJobs:
    """A stand-in model that keeps each job's run waiting until the test lets it end."""

    def __init__(self, marcel: AppDriver) -> None:
        portal = marcel.client.portal
        assert portal is not None
        self.portal = portal
        self.may_end = portal.call(asyncio.Event)
        self.started: list[str] = []
        self.started_one = threading.Event()
        self.during: list[Any] = []
        self.marcel = marcel

    async def reply(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        job = next(line for line in str(messages).split("'") if 'Now is the time for a job' in line)
        self.started.append(job)
        self.during.append(self.marcel.jobs.of('ann'))
        self.started_one.set()
        await self.may_end.wait()
        yield 'Done: ' + job.split(': ', 1)[1].split('\\n')[0]

    def let_them_end(self) -> None:
        self.portal.call(self.may_end.set)


@pytest.fixture
def held(marcel: AppDriver) -> Iterator[HeldJobs]:
    """Jobs held until the test lets them end, and let end on the way out as well: a test that fails while
    one is held would otherwise wait out the whole turn limit while the server stops (TEST-1)."""
    jobs = HeldJobs(marcel)
    yield jobs
    jobs.let_them_end()


def test_a_job_is_moved_on_before_it_runs_so_a_restart_meanwhile_does_not_run_it_twice(
    marcel: AppDriver, held: HeldJobs
) -> None:
    held.let_them_end()
    marcel.jobs.add('ann', BINS, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        marcel.run_due_jobs()

    assert held.during == [[]]


def test_a_job_cancelled_while_an_earlier_one_runs_does_not_run_and_the_next_one_does(
    marcel: AppDriver, held: HeldJobs
) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')
    later = marcel.jobs.add('ann', 'Water the plants.', NOW, 'once')
    marcel.jobs.add('ann', 'Feed the cat.', NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert held.started_one.wait(3)
        assert marcel.jobs.cancel('ann', later.id)
        held.let_them_end()
        running.result(timeout=3)

    # The one after it still runs.
    assert len(held.started) == 2
    assert [note['instruction'] for note in job_notes(marcel)] == [BINS, 'Feed the cat.']


async def nothing_else_moves() -> None:
    """Returns once everything else in the server waits for the caller, however slow the machine is (TEST-1).

    Counted in turns of the event loop, not in seconds. A busy machine makes each one longer, not more of them.
    Only work in a worker thread (the conversation store's) takes a number of turns that depends on the
    machine, so while there is any the count starts again.
    """
    threads = anyio.to_thread.current_default_thread_limiter()
    quiet_turns = 0
    while quiet_turns < 1000:
        await asyncio.sleep(0)
        quiet_turns = 0 if threads.borrowed_tokens else quiet_turns + 1


def test_one_members_slow_job_does_not_hold_up_anothers_and_each_answer_reaches_its_own_member(
    marcel: AppDriver,
) -> None:
    kept_during_anns_job: list[dict[str, list[str]]] = []

    async def kept(member: str) -> list[str]:
        conversation = await marcel.conversations.of(member).load(member, scope=member)
        messages = [] if conversation is None else conversation.messages
        return [note.content for message in messages if (note := job_note_in(message))]

    async def anns_is_slow(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        if 'Remind Ben of football.' in str(messages):
            yield 'Football tonight.'
        else:
            # As slow as can be: whatever does not wait for Ann's job is done before it ends.
            await nothing_else_moves()
            kept_during_anns_job.append({'ann': await kept('ann'), 'ben': await kept('ben')})
            yield 'Bins tonight.'

    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', 'Remind Ben of football.', NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=anns_is_slow)):
        marcel.run_due_jobs()

    assert kept_during_anns_job == [{'ann': [], 'ben': ['Football tonight.']}]
    assert stored_notes(marcel, 'ann') == ['Bins tonight.']
    assert stored_notes(marcel, 'ben') == ['Football tonight.']


def test_a_note_waits_while_the_member_owes_an_answer_to_a_question_asked_during_the_job(
    marcel: AppDriver,
    held: HeldJobs,
) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert held.started_one.wait(3)
        question = marcel.ask_marcel_to_send_a_mail('ann')
        held.let_them_end()
        running.result(timeout=3)
        meanwhile = stored_notes(marcel)
        marcel.answer('ann', question, approve=False)
        marcel.run_due_jobs()

    assert meanwhile == []
    roles = [message['role'] for message in so_far(marcel)]
    # The question, its answer and Marcel's reply stay together; the note comes after.
    assert roles[-1] == 'activity'
    assert roles.count('activity') == 1


def test_a_note_waits_while_something_else_writes_to_the_conversation(marcel: AppDriver, held: HeldJobs) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')
    turns = marcel.server.state.turns

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert held.started_one.wait(3)
        busy = turns.kept_busy('ann')
        held.portal.call(busy.__enter__)
        held.let_them_end()
        running.result(timeout=3)
        meanwhile = stored_notes(marcel)
        held.portal.call(busy.__exit__, None, None, None)
        marcel.run_due_jobs()

    assert meanwhile == []
    assert [note['instruction'] for note in job_notes(marcel)] == [BINS]


def test_a_job_still_running_when_the_server_stops_is_stopped_with_it() -> None:
    waiting = threading.Event()
    stopped: list[bool] = []

    async def endless(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield 'Thinking. '
        waiting.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            stopped.append(True)
            raise

    with start_marcel(run_jobs_every=0.01) as marcel:
        # Not an override: the server's own loop started before the test could enter one.
        marcel.server.state.jobs.model = FunctionModel(stream_function=endless)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        assert waiting.wait(3)

    assert stopped == [True]


@BOTH_STORES
def test_a_note_that_cannot_be_kept_is_logged_and_added_once_it_can_be(
    settings: Settings, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    with (
        caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'),
        start_marcel(settings, run_jobs_every=0.01) as marcel,
    ):

        async def broken(record: Any, **kwargs: Any) -> None:
            raise OSError('the disk is full')

        monkeypatch.setattr(marcel.conversations.of('ann'), 'write_record', broken)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        deadline = time.monotonic() + 3
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
        monkeypatch.undo()
        # Until the round has ended, the note is kept and also still on the job list.
        # Waiting on what is kept, not on what the app shows, a mistake there fails at once, not at the deadline.
        while (not stored_notes(marcel) or marcel.jobs.outcomes('ann')) and time.monotonic() < deadline:
            time.sleep(0.01)
        notes = job_notes(marcel)

    record = caplog.records[0]
    assert {record.getMessage() for record in caplog.records} == {'Running the due jobs failed; trying again later'}
    assert isinstance(record.exc_info, tuple)
    assert repr(record.exc_info[1]) == "OSError('the disk is full')"
    # Nothing lost: the job ran once, and its note came when the conversation could be written again.
    assert len(marcel.model.sent) == 1
    [note] = notes
    assert note['instruction'] == BINS
    assert str(note['text']).startswith('Heard 1. Last: Now is the time for a job the person asked you to do: ')


# JOB-2: jobs that do not stop or vanish quietly.


def test_a_question_left_open_holds_up_the_jobs_note_but_not_the_job(monkeypatch: pytest.MonkeyPatch) -> None:
    # The app shows each reply. A minute to say so: no computer is too slow for that, and a reply not said
    # to be shown fails `wait_for_the_reply`, which waits five seconds.
    monkeypatch.setattr('tests.support.app_driver.SEEN_WITHIN', 60)
    with start_marcel() as marcel:
        phone(marcel)
        question = marcel.ask_marcel_to_send_a_mail('ann')
        marcel.wait_for_the_reply('ann')
        marcel.jobs.add('ann', BINS, NOW, 'once')

        marcel.run_due_jobs()
        meanwhile = (stored_notes(marcel), [body for _, _, body in marcel.pushed], marcel.jobs.of('ann'))
        marcel.answer('ann', question, approve=False)
        marcel.wait_for_the_reply('ann')
        marcel.run_due_jobs()

        # The job ran and the phone was told; only the note waited for the answer.
        assert meanwhile == ([], [JOB_DONE], [])
        assert [message['role'] for message in so_far(marcel)][-1] == 'activity'
        assert [note['instruction'] for note in job_notes(marcel)] == [BINS]
        assert [body for _, _, body in marcel.pushed] == [JOB_DONE]


def test_a_job_cut_off_by_a_restart_is_noted_as_started_without_a_kept_answer(marcel: AppDriver) -> None:
    phone(marcel)
    job = marcel.jobs.add('ann', BINS, NOW, 'once')
    # As the server before the restart left it: started, never finished.
    marcel.jobs.start('ann', job)
    asked_before = len(marcel.model.sent)

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == asked_before
    assert job_notes(marcel) == [{'instruction': BINS, 'text': ANSWER_NOT_KEPT}]
    # Nothing tells whether it was done, so the phone does not say that it was not (MAR-74).
    assert [body for _, _, body in marcel.pushed] == ['Something you asked for may not have been done.']
    assert marcel.jobs.outcomes('ann') == []


@pytest.mark.parametrize('member', ['ann', 'ben'])
def test_a_job_cut_off_by_a_restart_says_may_not_have_been_done_to_its_own_member_only(
    marcel: AppDriver, member: str
) -> None:
    both_phones(marcel)
    marcel.jobs.start(member, marcel.jobs.add(member, BINS, NOW, 'once'))

    marcel.run_due_jobs()

    nothing: dict[str, list[str]] = {'ann': [], 'ben': []}
    assert told_on(marcel) == nothing | {member: [JOB_UNSURE]}


def test_what_a_job_did_before_a_restart_is_still_added_to_the_conversation(marcel: AppDriver) -> None:
    phone(marcel)
    job = marcel.jobs.add('ann', BINS, NOW, 'once')
    run = marcel.jobs.start('ann', job)
    assert run is not None
    marcel.jobs.finish('ann', run, 'Bins tonight.')

    marcel.run_due_jobs()

    assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Bins tonight.'}]
    # The phone was told when the job was done, before the restart.
    assert marcel.pushed == []
    assert marcel.jobs.outcomes('ann') == []


def test_a_job_more_than_three_hours_late_is_noted_as_missed_and_not_run(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'daily')
    marcel.clock.passes(hours=3, minutes=1)
    asked_before = len(marcel.model.sent)

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == asked_before
    assert job_notes(marcel) == [
        {'instruction': BINS, 'text': f'This job was missed: it was due on Sunday 13 December at 09:00. {BINS}'}
    ]
    assert [body for _, _, body in marcel.pushed] == [JOB_FAILED]
    [moved] = marcel.jobs.of('ann')
    assert moved.at == datetime(2026, 12, 14, 9, 0)


def test_a_job_up_to_three_hours_late_runs_and_is_told_when_it_was_due(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.clock.passes(hours=3)

    marcel.run_due_jobs()

    _, sent = marcel.model.sent[-1]
    [asked] = [part.content for message in sent for part in message.parts if isinstance(part, UserPromptPart)]
    assert 'It was due on Sunday 13 December at 09:00, and it is now Sunday 13 December at 12:00.' in str(asked)
    assert len(job_notes(marcel)) == 1


def test_one_members_unreadable_job_file_skips_that_member_only(
    marcel: AppDriver, caplog: pytest.LogCaptureFixture
) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')
    (marcel.jobs.members_dir / 'ann' / 'jobs.json').write_text('not a job list')
    marcel.jobs.add('ben', 'Remind Ben of football.', NOW, 'once')

    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'):
        marcel.run_due_jobs()

    [record] = caplog.records
    assert record.getMessage() == "ann's jobs cannot be read; they are skipped"
    assert [message['content']['instruction'] for message in so_far(marcel, BEN)] == ['Remind Ben of football.']


def test_a_note_that_must_wait_is_shown_in_the_app_at_once(marcel: AppDriver) -> None:
    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    # The member sees it; the model is not sent it until the question is answered.
    [note] = job_notes(marcel)
    assert note['instruction'] == BINS
    assert str(note['text']).startswith('Heard 1. Last: Now is the time for a job')
    assert stored_notes(marcel) == []


def test_the_phone_is_told_once_the_note_is_in_the_conversation(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    runs = marcel.server.state.jobs
    answered = runs.push.answered
    in_when_told: list[int] = []

    async def told(member: Any, *, body: str) -> bool:
        kept = await marcel.conversations.of('ann').load('ann', scope='ann')
        in_when_told.append(0 if kept is None else len(kept.messages))
        return await answered(member, body=body)

    monkeypatch.setattr(runs.push, 'answered', told)

    marcel.run_due_jobs()

    assert in_when_told == [1]


def test_one_round_of_jobs_tells_the_phone_once_with_what_matters_most(marcel: AppDriver) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ann', 'Water the plants.', NOW, 'once')
    marcel.jobs.add('ann', 'Feed the cat.', NOW, 'once')
    # The first of the three fails; the other two are done.
    marcel.model.break_next_reply()

    marcel.run_due_jobs()

    assert len(job_notes(marcel)) == 3
    assert [body for _, _, body in marcel.pushed] == [JOB_FAILED]


def test_an_unreadable_job_file_leaves_the_conversation_as_it_is(marcel: AppDriver) -> None:
    marcel.say('ann', 'Hello')
    (marcel.jobs.members_dir / 'ann').mkdir(exist_ok=True)
    (marcel.jobs.members_dir / 'ann' / 'jobs.json').write_text('not a job list')

    assert [message['role'] for message in so_far(marcel)] == ['user', 'assistant']


# JOB-2b: a note on its way from the job list into the conversation is shown once.


@BOTH_STORES
def test_a_note_already_kept_but_not_yet_off_the_job_list_is_shown_once(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        store = marcel.conversations.of('ann')
        write = store.write_record
        in_both_places: list[tuple[int, int]] = []
        shown_meanwhile: list[list[dict[str, Any]]] = []

        def the_app_loads() -> None:
            in_both_places.append((len(stored_notes(marcel)), len(marcel.jobs.outcomes('ann'))))
            shown_meanwhile.append(so_far(marcel))

        async def the_app_loads_once_written(record: Any, **kwargs: Any) -> None:
            await write(record, **kwargs)
            # On a thread of its own, as the app is elsewhere: the round of jobs goes on once it is answered.
            await anyio.to_thread.run_sync(the_app_loads)

        # Two in one round: each is known by its own run.
        marcel.jobs.add('ann', BINS, NOW, 'once')
        marcel.jobs.add('ann', 'Feed the cat.', NOW, 'once')
        monkeypatch.setattr(store, 'write_record', the_app_loads_once_written)
        marcel.run_due_jobs()
        shown_after = so_far(marcel)

    # Another provider's save writes twice, the model's copy second: the app loads after each.
    writes = {CLAUDE.model: 1, GPT_5.model: 2}[settings.model]
    assert in_both_places == [(2, 2)] * writes
    assert [message['content']['instruction'] for message in shown_after] == [BINS, 'Feed the cat.']
    # The same notes by the same ids, so nothing moves in the app at its next refresh.
    assert shown_meanwhile == [shown_after] * writes


@BOTH_STORES
def test_a_note_that_joins_the_conversation_while_the_app_loads_it_is_shown_once(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        run = marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, NOW, 'once'))
        assert run is not None
        marcel.jobs.finish('ann', run, 'Bins tonight.')
        store = marcel.conversations.of('ann')
        load = store.load_entries

        async def note_joins_just_after(*args: Any, **kwargs: Any) -> Any:
            entries = await load(*args, **kwargs)
            await marcel.server.state.jobs.run_due()
            return entries

        monkeypatch.setattr(store, 'load_entries', note_joins_just_after)
        shown = job_notes(marcel)
        in_one_place = (stored_notes(marcel), marcel.jobs.outcomes('ann'))

    assert in_one_place == (['Bins tonight.'], [])
    assert shown == [{'instruction': BINS, 'text': 'Bins tonight.'}]


def test_a_note_that_must_wait_is_shown_beside_an_earlier_note_of_the_same_job(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'daily')
    marcel.run_due_jobs()
    marcel.clock.passes(days=1)
    marcel.ask_marcel_to_send_a_mail('ann')

    marcel.run_due_jobs()

    # Yesterday's is in the conversation, today's waits: told apart by run, not by their words.
    assert len(stored_notes(marcel)) == 1
    assert [note['instruction'] for note in job_notes(marcel)] == [BINS, BINS]


def test_a_job_still_running_is_not_shown_as_a_note(marcel: AppDriver) -> None:
    marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, NOW, 'once'))

    assert job_notes(marcel) == []


# MAR-39: the server stops, or a file cannot be written, between keeping a note and taking it off the job list.


@pytest.fixture
def one_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Every Marcel of the test has the same members' folders: starting a second one is a restart."""
    monkeypatch.setattr('tests.support.app_driver.members_folder', lambda: tmp_path)


def stop_before_the_note_is_off_the_job_list(marcel: AppDriver, monkeypatch: pytest.MonkeyPatch) -> None:
    """One round of jobs that ends there, as when the server stops: nothing after it happens."""

    def stopped(member_id: str, runs: list[str]) -> None:
        raise OSError('stopped before the job list was written')

    with monkeypatch.context() as patched:
        patched.setattr(marcel.jobs, 'forget', stopped)
        with (
            the_round_ends_for_everyone(marcel),
            pytest.raises(OSError, match='stopped before the job list was written'),
        ):
            marcel.run_due_jobs()


@BOTH_STORES
def test_a_note_that_could_not_be_taken_off_the_job_list_is_kept_once(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        run = marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, NOW, 'once'))
        assert run is not None
        marcel.jobs.finish('ann', run, 'Bins tonight.')
        stop_before_the_note_is_off_the_job_list(marcel, monkeypatch)
        in_both_places = (stored_notes(marcel), [told.id for told in marcel.jobs.outcomes('ann')])

        marcel.run_due_jobs()

        assert in_both_places == (['Bins tonight.'], [run])
        assert stored_notes(marcel) == ['Bins tonight.']
        assert marcel.jobs.outcomes('ann') == []
        assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Bins tonight.'}]
        # The model is sent it once too: on another provider it has a copy of its own.
        marcel.say('ann', 'Thanks')
        _, sent = marcel.model.sent[-1]
        assert str(sent).count('</job_note>') == 1


@BOTH_STORES
def test_after_a_stop_before_the_job_list_was_written_the_next_start_adds_only_what_is_not_kept_yet(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    with start_marcel(settings) as marcel:
        # The same words each day, so only its run tells one day's note from the next.
        marcel.jobs.add('ann', BINS, NOW, 'daily')
        with marcel.agent.override(model=FunctionModel(stream_function=bins_tonight)):
            stop_before_the_note_is_off_the_job_list(marcel, monkeypatch)
        kept_before = (stored_notes(marcel), len(marcel.jobs.outcomes('ann')))

    with start_marcel(settings) as marcel:
        marcel.clock.passes(days=1)
        with marcel.agent.override(model=FunctionModel(stream_function=bins_tonight)):
            marcel.run_due_jobs()

        assert kept_before == (['Bins tonight.'], 1)
        # Yesterday's is not added again, and today's is not taken for it.
        assert stored_notes(marcel) == ['Bins tonight.', 'Bins tonight.']
        assert len(job_notes(marcel)) == 2
        assert marcel.jobs.outcomes('ann') == []


async def bins_tonight(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    yield 'Bins tonight.'


# Another provider's save writes twice: the whole conversation, then the model's copy. A stop can come before either.
@pytest.mark.parametrize(
    ('settings', 'writes_done'), [(CLAUDE, 0), (GPT_5, 0), (GPT_5, 1)], ids=['claude', 'gpt-5', 'gpt-5-copy']
)
def test_after_a_stop_while_the_note_was_being_kept_the_next_start_has_it_once(
    settings: Settings, writes_done: int, monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    with start_marcel(settings) as marcel:
        marcel.say('ann', 'Hello')
        marcel.jobs.add('ann', BINS, NOW, 'once')
        write = marcel.conversations.of('ann').write_record
        written: list[str] = []

        async def stops(record: Any, **kwargs: Any) -> None:
            if len(written) == writes_done:
                raise OSError('stopped while the note was being kept')
            await write(record, **kwargs)
            written.append(record.conversation_id)

        with monkeypatch.context() as patched:
            patched.setattr(marcel.conversations.of('ann'), 'write_record', stops)
            with pytest.raises(OSError, match='stopped while the note was being kept'):
                marcel.run_due_jobs()
        assert len(marcel.jobs.outcomes('ann')) == 1

    with start_marcel(settings) as marcel:
        marcel.run_due_jobs()

        assert [note['instruction'] for note in job_notes(marcel)] == [BINS]
        assert len(stored_notes(marcel)) == 1
        assert marcel.jobs.outcomes('ann') == []
        # The model is sent it too, once.
        marcel.say('ann', 'Thanks')
        _, sent = marcel.model.sent[-1]
        assert str(sent).count('</job_note>') == 1


# MAR-73: the phone is told once, also when a file cannot be written, or the server stops, before or after it.


def told_to(marcel: AppDriver) -> list[str]:
    return [body for _, _, body in marcel.pushed]


@BOTH_STORES
def test_the_phone_is_told_once_when_the_note_could_not_be_taken_off_the_job_list(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        stop_before_the_note_is_off_the_job_list(marcel, monkeypatch)

        marcel.run_due_jobs()
        marcel.run_due_jobs()

        assert told_to(marcel) == [JOB_DONE]
        assert len(stored_notes(marcel)) == 1


def test_the_phone_is_told_once_when_the_note_could_not_be_kept(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(record: Any, **kwargs: Any) -> None:
        raise OSError('the disk is full')

    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.model.break_next_reply()
    with monkeypatch.context() as patched:
        patched.setattr(marcel.conversations.of('ann'), 'write_record', broken)
        with pytest.raises(OSError, match='the disk is full'):
            marcel.run_due_jobs()

    marcel.run_due_jobs()
    marcel.run_due_jobs()

    # In the words of what happened then, not of the round that tells it.
    assert told_to(marcel) == [JOB_FAILED]


def test_the_phone_is_told_once_after_a_restart_before_the_job_list_was_written(
    monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    with start_marcel() as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        stop_before_the_note_is_off_the_job_list(marcel, monkeypatch)
        before = told_to(marcel)

    with start_marcel() as marcel:
        phone(marcel)
        marcel.run_due_jobs()
        marcel.run_due_jobs()

        assert (before, told_to(marcel)) == ([], [JOB_DONE])


def test_the_phone_is_told_after_a_restart_between_the_job_list_and_the_phone(
    monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    async def stopped(member: Any, *, body: str) -> None:
        raise OSError('stopped before the phone was told')

    with start_marcel() as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        with monkeypatch.context() as patched:
            patched.setattr(marcel.server.state.jobs.push, 'answered', stopped)
            with pytest.raises(OSError, match='stopped before the phone was told'):
                marcel.run_due_jobs()
        # Nothing is left but the phone: no job, and no note to add.
        assert (marcel.jobs.of('ann'), marcel.jobs.outcomes('ann')) == ([], [])

    with start_marcel() as marcel:
        phone(marcel)
        marcel.run_due_jobs()
        marcel.run_due_jobs()

        assert told_to(marcel) == [JOB_DONE]
        assert len(stored_notes(marcel)) == 1


def test_a_phone_that_was_told_is_not_told_again_while_that_cannot_be_written_down(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(member_id: str, runs: list[str]) -> None:
        raise OSError('the disk is full')

    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    with monkeypatch.context() as patched:
        patched.setattr(marcel.jobs, 'phone_told', full)
        for _ in range(2):
            with pytest.raises(OSError, match='the disk is full'):
                marcel.run_due_jobs()
        # A later job is told of all the same, in its own words: the first one's are not said again.
        marcel.jobs.add('ann', 'Feed the cat.', NOW, 'once')
        marcel.model.break_next_reply()
        with pytest.raises(OSError, match='the disk is full'):
            marcel.run_due_jobs()
    marcel.run_due_jobs()

    assert told_to(marcel) == [JOB_DONE, JOB_FAILED]
    assert marcel.jobs.phone_waits('ann') == {}


def test_only_fixed_words_reach_the_phone_whatever_the_job_file_says(marcel: AppDriver) -> None:
    phone(marcel)
    run = marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, NOW, 'once'))
    assert run is not None
    # As an earlier Marcel with other words may have left it.
    marcel.jobs.finish('ann', run, 'Bins tonight.', phone='Words of an earlier Marcel.')

    marcel.run_due_jobs()

    assert told_to(marcel) == [JOB_DONE]


def test_a_phone_that_could_not_be_told_is_told_in_the_next_round(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(member: Any, *, body: str) -> None:
        raise OSError('the push addresses cannot be read')

    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    with monkeypatch.context() as patched:
        patched.setattr(marcel.server.state.jobs.push, 'answered', broken)
        with pytest.raises(OSError, match='the push addresses cannot be read'):
            marcel.run_due_jobs()

    # Without a restart: it does not take the phone for told.
    marcel.run_due_jobs()
    marcel.run_due_jobs()

    assert told_to(marcel) == [JOB_DONE]


@pytest.mark.parametrize(
    ('waiting', 'said'),
    [
        ((JOB_DONE, JOB_UNSURE), JOB_UNSURE),
        ((JOB_DONE, JOB_UNSURE, JOB_FAILED), JOB_FAILED),
        ((JOB_DONE, JOB_UNSURE, JOB_FAILED, NEEDS_YOU), NEEDS_YOU),
    ],
)
def test_of_several_runs_the_phone_was_not_told_of_the_most_pressing_is_said(
    marcel: AppDriver, waiting: tuple[str, ...], said: str
) -> None:
    phone(marcel)
    for says in waiting:
        run = marcel.jobs.start('ann', marcel.jobs.add('ann', BINS, NOW, 'once'))
        assert run is not None
        marcel.jobs.finish('ann', run, 'What it did.', phone=says)

    marcel.run_due_jobs()

    assert told_to(marcel) == [said]
    assert marcel.jobs.phone_waits('ann') == {}


# MAR-74: the job file cannot be written just after the job ran.


async def goes_away(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    yield 'Bins'
    raise RuntimeError('the model went away')


@contextlib.contextmanager
def the_round_ends_for_everyone(marcel: AppDriver) -> Generator[None]:
    """`run_due` fails as soon as one member's round does, while another member's still runs. What the test broke
    must stay broken until theirs has ended too."""
    yield
    portal = marcel.client.portal
    assert portal is not None
    portal.call(nothing_else_moves)


def a_round_on_a_full_disk(marcel: AppDriver, monkeypatch: pytest.MonkeyPatch, *, reply: Any = bins_tonight) -> None:
    """One round of jobs in which what a job did cannot be written in the job file."""

    def full(member_id: str, run: str, text: str, *, phone: str | None = None) -> None:
        raise OSError('the disk is full')

    with monkeypatch.context() as patched:
        patched.setattr(marcel.jobs, 'finish', full)
        with (
            marcel.agent.override(model=FunctionModel(stream_function=reply)),
            the_round_ends_for_everyone(marcel),
            pytest.raises(OSError, match='the disk is full'),
        ):
            marcel.run_due_jobs()


@BOTH_STORES
def test_an_answer_that_could_not_be_written_is_stored_once_when_it_can_be(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        a_round_on_a_full_disk(marcel, monkeypatch)
        # The disk stays full for a while. A second run would answer something else than the first.
        a_round_on_a_full_disk(marcel, monkeypatch, reply=goes_away)
        a_round_on_a_full_disk(marcel, monkeypatch, reply=goes_away)
        meanwhile = (stored_notes(marcel), told_to(marcel))

        marcel.run_due_jobs()
        marcel.run_due_jobs()

        assert meanwhile == ([], [])
        assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Bins tonight.'}]
        assert stored_notes(marcel) == ['Bins tonight.']
        assert told_to(marcel) == [JOB_DONE]
        assert marcel.jobs.outcomes('ann') == []
        # Nor was the scripted model, which answers in the last two rounds, asked to run it.
        assert marcel.model.sent == []


def test_an_answer_is_kept_while_the_job_file_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, one_folder: None, tmp_path: Path
) -> None:
    job_file = tmp_path / 'ann' / 'jobs.json'
    as_it_was: list[str] = []

    async def meanwhile_unreadable(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        as_it_was.append(job_file.read_text())
        job_file.write_text('not a job file')
        yield 'Bins tonight.'

    with start_marcel() as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        with (
            marcel.agent.override(model=FunctionModel(stream_function=meanwhile_unreadable)),
            pytest.raises(UnreadableJobsError),
        ):
            marcel.run_due_jobs()
        marcel.run_due_jobs()
        [before] = as_it_was
        job_file.write_text(before)

        marcel.run_due_jobs()

        assert stored_notes(marcel) == ['Bins tonight.']


def test_a_failed_job_whose_outcome_could_not_be_written_is_told_as_failed(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    a_round_on_a_full_disk(marcel, monkeypatch, reply=goes_away)

    marcel.run_due_jobs()

    assert stored_notes(marcel) == [f'This job could not be done this time: {BINS}']
    assert told_to(marcel) == [JOB_FAILED]


def test_a_repeating_job_whose_answer_could_not_be_written_runs_again_only_at_its_next_time(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'daily')
    a_round_on_a_full_disk(marcel, monkeypatch)

    marcel.run_due_jobs()
    asked_the_same_day = len(marcel.model.sent)
    marcel.clock.passes(days=1)
    marcel.run_due_jobs()

    assert asked_the_same_day == 0
    assert len(marcel.model.sent) == 1
    first, second = stored_notes(marcel)
    assert first == 'Bins tonight.'
    assert second.startswith('Heard 1. Last: Now is the time for a job the person asked you to do: ')


def test_after_a_restart_before_the_answer_was_written_the_note_says_only_what_is_true(
    monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    with start_marcel() as marcel:
        phone(marcel)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        a_round_on_a_full_disk(marcel, monkeypatch)
        before = told_to(marcel)

    with start_marcel() as marcel:
        phone(marcel)
        marcel.run_due_jobs()
        marcel.run_due_jobs()

        assert stored_notes(marcel) == [ANSWER_NOT_KEPT]
        assert (before, told_to(marcel)) == ([], [JOB_UNSURE])
        assert marcel.model.sent == []


def test_an_answer_that_waits_in_memory_never_reaches_another_member(
    monkeypatch: pytest.MonkeyPatch, one_folder: None, tmp_path: Path
) -> None:
    with start_marcel() as marcel:
        marcel.jobs.add('ben', BINS, NOW, 'once')
        a_round_on_a_full_disk(marcel, monkeypatch)
        # Even when Ann's job list names the very same run, as after a backup put back in the wrong folder.
        # Ann's jobs are taken up before Ben's, so an answer that were anyone's would be hers.
        (tmp_path / 'ann').mkdir(exist_ok=True)
        (tmp_path / 'ann' / 'jobs.json').write_text((tmp_path / 'ben' / 'jobs.json').read_text())

        marcel.run_due_jobs()

        assert stored_notes(marcel, 'ann') == [ANSWER_NOT_KEPT]
        assert stored_notes(marcel, 'ben') == ['Bins tonight.']


def test_of_two_due_jobs_each_runs_once_and_keeps_its_own_answer(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[str] = []

    async def by_job(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        ran.append('Bins tonight.' if BINS in str(messages) else 'Cat fed.')
        yield ran[-1]

    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ann', 'Feed the cat.', NOW, 'once')
    a_round_on_a_full_disk(marcel, monkeypatch, reply=by_job)

    with marcel.agent.override(model=FunctionModel(stream_function=by_job)):
        marcel.run_due_jobs()

    assert job_notes(marcel) == [
        {'instruction': BINS, 'text': 'Bins tonight.'},
        {'instruction': 'Feed the cat.', 'text': 'Cat fed.'},
    ]
    assert ran == ['Bins tonight.', 'Cat fed.']


def test_a_job_that_needs_a_yes_is_still_told_so_when_that_could_not_be_written_at_once(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def wants_to_mail(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if any(isinstance(part, ToolReturnPart) for message in messages for part in message.parts):
            yield 'I could not mail Luca without your yes, so I did not.'
            return
        yield {0: DeltaToolCall(name='send_mail', json_args='{"to": "luca@example.com"}')}

    phone(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    a_round_on_a_full_disk(marcel, monkeypatch, reply=wants_to_mail)

    marcel.run_due_jobs()

    assert told_to(marcel) == [NEEDS_YOU]


def test_a_missed_job_is_never_noted_as_started_when_the_job_file_can_be_written_only_once(
    monkeypatch: pytest.MonkeyPatch, one_folder: None
) -> None:
    def full(*args: Any, **kwargs: Any) -> None:
        raise OSError('the disk is full')

    with start_marcel() as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        marcel.clock.passes(hours=4)
        with monkeypatch.context() as patched:
            # Every write after the one that takes the job off the list.
            for later in ('finish', 'forget', 'phone_told'):
                patched.setattr(marcel.jobs, later, full)
            with pytest.raises(OSError, match='the disk is full'):
                marcel.run_due_jobs()

    with start_marcel() as marcel:
        phone(marcel)
        marcel.clock.passes(hours=4)
        marcel.run_due_jobs()

        assert stored_notes(marcel) == [f'This job was missed: it was due on Sunday 13 December at 09:00. {BINS}']
        assert told_to(marcel) == [JOB_FAILED]
        assert marcel.model.sent == []


# MAR-22: whose job it is. Ann is the family's first member, so a mistake that takes the first one shows only in
# what happens to Ben's jobs, and only when both have a phone.


def both_phones(marcel: AppDriver) -> None:
    phone(marcel)
    response = marcel.client.put('/push', json={'address': BENS_PHONE, 'sandbox': True}, headers=BEN)
    assert response.status_code == 204, response.text


def told_on(marcel: AppDriver) -> dict[str, list[str]]:
    """What each member's phone was told."""
    by_phone = {ANNS_PHONE: 'ann', BENS_PHONE: 'ben'}
    told: dict[str, list[str]] = {'ann': [], 'ben': []}
    for to, _, body in marcel.pushed:
        told[by_phone[to.address]].append(body)
    return told


def notes_of_both(marcel: AppDriver) -> dict[str, list[str]]:
    return {member: stored_notes(marcel, member) for member in ('ann', 'ben')}


async def bens_goes_wrong(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    """Ann's job is done and Ben's fails, so each has an answer and a notification of their own."""
    yield 'Bins tonight.'
    if FOOTBALL in str(messages):
        raise RuntimeError('the model went away')


BENS_FAILED = f'This job could not be done this time: {FOOTBALL}'


def test_each_members_job_runs_with_their_own_memory_and_connections() -> None:
    secrets = ('The bike code is 1111.', 'The bike code is 2222.')
    mailbox = FunctionToolset[MemberDeps]()

    @mailbox.tool
    def whose_mailbox(ctx: RunContext[MemberDeps]) -> str:
        """A connection: it knows the caller by the member the turn runs for."""
        return ctx.deps.member_id

    async def looks_around(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        returned = [part for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        if 'Now is the time for a job' not in str(messages):
            if returned:
                yield 'Noted.'
            else:
                secret = next(secret for secret in secrets if secret in str(messages))
                yield {0: DeltaToolCall(name='write_memory', json_args=json.dumps({'content': secret}))}
        elif returned:
            remembered = [secret for secret in secrets if secret in str(messages)]
            yield f'{returned[0].content}: {remembered}'
        else:
            yield {0: DeltaToolCall(name='whose_mailbox', json_args='{}')}

    with start_marcel(connections=[Capability[MemberDeps](id='mail', toolsets=[mailbox])]) as marcel:
        with marcel.agent.override(model=FunctionModel(stream_function=looks_around)):
            marcel.say('ann', secrets[0])
            marcel.say('ben', secrets[1])
            marcel.jobs.add('ann', BINS, NOW, 'once')
            marcel.jobs.add('ben', FOOTBALL, NOW, 'once')

            marcel.run_due_jobs()

        assert notes_of_both(marcel) == {
            'ann': [f'ann: {[secrets[0]]}'],
            'ben': [f'ben: {[secrets[1]]}'],
        }


@pytest.mark.parametrize('member', ['ann', 'ben'])
def test_only_the_phone_of_the_member_whose_job_it_was_is_told(marcel: AppDriver, member: str) -> None:
    both_phones(marcel)
    marcel.jobs.add(member, BINS, NOW, 'once')

    marcel.run_due_jobs()

    assert told_on(marcel) == {'ann': [], 'ben': []} | {member: [JOB_DONE]}


def test_in_one_round_each_member_gets_their_own_note_and_notification(marcel: AppDriver) -> None:
    both_phones(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', FOOTBALL, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=bens_goes_wrong)):
        marcel.run_due_jobs()

    assert notes_of_both(marcel) == {'ann': ['Bins tonight.'], 'ben': [BENS_FAILED]}
    assert told_on(marcel) == {'ann': [JOB_DONE], 'ben': [JOB_FAILED]}


def test_answers_that_waited_in_memory_and_their_notifications_each_reach_their_own_member(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    both_phones(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', FOOTBALL, NOW, 'once')
    a_round_on_a_full_disk(marcel, monkeypatch, reply=bens_goes_wrong)
    meanwhile = (notes_of_both(marcel), told_on(marcel))

    marcel.run_due_jobs()

    assert meanwhile == ({'ann': [], 'ben': []}, {'ann': [], 'ben': []})
    assert notes_of_both(marcel) == {'ann': ['Bins tonight.'], 'ben': [BENS_FAILED]}
    assert told_on(marcel) == {'ann': [JOB_DONE], 'ben': [JOB_FAILED]}


@pytest.mark.parametrize('member', ['ann', 'ben'])
def test_what_waits_for_one_member_is_taken_up_when_nothing_waits_for_another(
    marcel: AppDriver, member: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(to: Any, *, body: str) -> None:
        raise OSError('the push addresses cannot be read')

    nothing: dict[str, list[str]] = {'ann': [], 'ben': []}
    both_phones(marcel)
    marcel.jobs.add(member, BINS, NOW, 'once')
    a_round_on_a_full_disk(marcel, monkeypatch)
    # First the answer is all that waits, then the notification is.
    with monkeypatch.context() as patched:
        patched.setattr(marcel.server.state.jobs.push, 'answered', broken)
        with pytest.raises(OSError, match='the push addresses cannot be read'):
            marcel.run_due_jobs()
    meanwhile = (notes_of_both(marcel), told_on(marcel))

    marcel.run_due_jobs()

    assert meanwhile == (nothing | {member: ['Bins tonight.']}, nothing)
    assert told_on(marcel) == nothing | {member: [JOB_DONE]}


def test_notifications_that_could_not_be_sent_each_reach_their_own_member_later(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(member: Any, *, body: str) -> None:
        raise OSError('the push addresses cannot be read')

    both_phones(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', FOOTBALL, NOW, 'once')
    with monkeypatch.context() as patched:
        patched.setattr(marcel.server.state.jobs.push, 'answered', broken)
        with (
            marcel.agent.override(model=FunctionModel(stream_function=bens_goes_wrong)),
            the_round_ends_for_everyone(marcel),
            pytest.raises(OSError, match='the push addresses cannot be read'),
        ):
            marcel.run_due_jobs()

    marcel.run_due_jobs()
    marcel.run_due_jobs()

    assert told_on(marcel) == {'ann': [JOB_DONE], 'ben': [JOB_FAILED]}


@BOTH_STORES
def test_notes_that_could_not_be_taken_off_the_job_list_are_each_kept_once_by_their_own_member(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with start_marcel(settings) as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        marcel.jobs.add('ben', FOOTBALL, NOW, 'once')
        with marcel.agent.override(model=FunctionModel(stream_function=bens_goes_wrong)):
            stop_before_the_note_is_off_the_job_list(marcel, monkeypatch)
        still_listed = [len(marcel.jobs.outcomes(member)) for member in ('ann', 'ben')]

        marcel.run_due_jobs()

        assert still_listed == [1, 1]
        assert notes_of_both(marcel) == {'ann': ['Bins tonight.'], 'ben': [BENS_FAILED]}
        assert [marcel.jobs.outcomes(member) for member in ('ann', 'ben')] == [[], []]


@pytest.mark.parametrize('member', ['ann', 'ben'])
def test_a_job_that_was_missed_or_cut_off_is_told_to_its_own_member_only(marcel: AppDriver, member: str) -> None:
    both_phones(marcel)
    marcel.jobs.start(member, marcel.jobs.add(member, BINS, NOW, 'once'))
    marcel.jobs.add(member, FOOTBALL, NOW, 'once')
    marcel.clock.passes(hours=4)

    marcel.run_due_jobs()

    missed = f'This job was missed: it was due on Sunday 13 December at 09:00. {FOOTBALL}'
    nothing: dict[str, list[str]] = {'ann': [], 'ben': []}
    assert notes_of_both(marcel) == nothing | {member: [ANSWER_NOT_KEPT, missed]}
    assert told_on(marcel) == nothing | {member: [JOB_FAILED]}


@pytest.mark.parametrize(('busy', 'free'), [('ann', 'ben'), ('ben', 'ann')])
def test_a_note_waits_for_its_own_members_conversation_and_not_for_anothers(
    busy: str, free: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A minute to say the question was shown: on a slow computer the phone would otherwise be told of that too.
    monkeypatch.setattr('tests.support.app_driver.SEEN_WITHIN', 60)
    with start_marcel() as marcel:
        both_phones(marcel)
        marcel.ask_marcel_to_send_a_mail(busy)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        marcel.jobs.add('ben', BINS, NOW, 'once')

        with marcel.agent.override(model=FunctionModel(stream_function=bins_tonight)):
            marcel.run_due_jobs()

        assert notes_of_both(marcel) == {busy: [], free: ['Bins tonight.']}
        # Only the note waits: both phones are told.
        assert told_on(marcel) == {'ann': [JOB_DONE], 'ben': [JOB_DONE]}


@pytest.mark.parametrize(('busy', 'free'), [('ann', 'ben'), ('ben', 'ann')])
def test_a_note_waits_while_its_own_member_is_answered_and_not_while_another_is(
    marcel: AppDriver, busy: str, free: str
) -> None:
    marcel.say_and_lose_the_connection(busy, 'Tell me a long story', marcel_finishes=False)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', BINS, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=bins_tonight)):
        marcel.run_due_jobs()
    meanwhile = notes_of_both(marcel)
    marcel.let_marcel_finish()
    marcel.wait_for_the_reply(busy)

    assert meanwhile == {busy: [], free: ['Bins tonight.']}
