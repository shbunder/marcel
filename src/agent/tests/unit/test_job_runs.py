"""JOB-1: a due job runs on its own, apart from the member's conversation, and its answer joins it.

Through the app's endpoint, with the scripted model and the test's clock (Sunday 13 December 2026,
09:00, in UTC: the family's time zone in these tests).
"""

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.agent import HIDDEN_WHEN_UNATTENDED
from marcel_agent.config import Settings
from marcel_agent.job_runs import JOB_DONE, JOB_FAILED, NEEDS_YOU
from tests.support.app_driver import AppDriver, start_marcel, turn_body

ANN = {'Authorization': 'Bearer ann-app-token'}
BEN = {'Authorization': 'Bearer ben-app-token'}
ANNS_PHONE = 'a1' * 32
NOW = datetime(2026, 12, 13, 9, 0)
BINS = 'Remind Ann to put the bins out.'


def so_far(marcel: AppDriver, headers: dict[str, str] = ANN) -> list[dict[str, Any]]:
    response = marcel.client.get('/conversation', headers=headers)
    assert response.status_code == 200, response.text
    return response.json()['messages']


def job_notes(marcel: AppDriver) -> list[dict[str, Any]]:
    return [message['content'] for message in so_far(marcel) if message.get('activityType') == 'job_note']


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
    } == HIDDEN_WHEN_UNATTENDED


def test_a_job_that_reaches_a_step_needing_a_yes_stops_and_says_it_needs_the_member(marcel: AppDriver) -> None:
    async def wants_to_mail(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[DeltaToolCalls]:
        yield {0: DeltaToolCall(name='send_mail', json_args='{"to": "luca@example.com"}')}

    phone(marcel)
    marcel.jobs.add('ann', 'Mail Luca that Ann is coming.', NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=wants_to_mail)):
        marcel.run_due_jobs()

    assert marcel.outbox == []
    assert job_notes(marcel) == [
        {
            'instruction': 'Mail Luca that Ann is coming.',
            'text': 'This job reached a step that needs your yes, so it stopped: Mail Luca that Ann is coming.',
        }
    ]
    assert [body for _, _, body in marcel.pushed] == [NEEDS_YOU]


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


def test_a_job_has_the_time_limit_of_a_turn() -> None:
    async def endless(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield 'Thinking. '
        await asyncio.Event().wait()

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


def test_no_message_from_the_member_starts_while_the_note_is_written(
    marcel: AppDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy_while_saving: list[bool] = []
    save = marcel.conversations.save

    async def watched(conversation: Any, *, scope: str) -> Any:
        busy_while_saving.append(marcel.server.state.turns.running('ann'))
        return await save(conversation, scope=scope)

    marcel.jobs.add('ann', BINS, NOW, 'once')
    monkeypatch.setattr(marcel.conversations, 'save', watched)

    marcel.run_due_jobs()

    assert busy_while_saving == [True]


def test_the_note_says_when_the_job_ran(marcel: AppDriver) -> None:
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()

    response = marcel.client.get('/conversation', headers=ANN).json()
    [note] = response['messages']
    assert response['times'][note['id']].endswith('+00:00')


def test_a_job_waits_while_marcel_is_answering_the_member(marcel: AppDriver) -> None:
    marcel.say_and_lose_the_connection('ann', 'Tell me a long story', marcel_finishes=False)
    marcel.jobs.add('ann', BINS, NOW, 'once')

    marcel.run_due_jobs()
    waited = (job_notes(marcel), len(marcel.jobs.of('ann')))
    marcel.let_marcel_finish()
    marcel.wait_for_the_reply('ann')
    marcel.run_due_jobs()

    assert waited == ([], 1)
    assert len(job_notes(marcel)) == 1
    assert marcel.jobs.of('ann') == []


def test_a_job_waits_while_the_member_owes_marcel_an_answer(marcel: AppDriver) -> None:
    marcel.ask_marcel_to_send_a_mail('ann')
    marcel.jobs.add('ann', BINS, NOW, 'once')
    asked_before = len(marcel.model.sent)

    marcel.run_due_jobs()

    assert len(marcel.model.sent) == asked_before
    assert len(marcel.jobs.of('ann')) == 1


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
        while not (notes := job_notes(marcel)) and time.monotonic() < deadline:
            time.sleep(0.01)

    assert marcel.jobs.of('ann') == []
    assert len(notes) == 1


def test_a_job_that_ends_while_marcel_answers_the_member_adds_its_note_after_that_answer(marcel: AppDriver) -> None:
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
        time.sleep(0.2)
        waiting = (running.done(), job_notes(marcel))
        portal.call(turn_may_end.set)
        running.result(timeout=3)

    assert waiting == (False, [])
    roles = [message['role'] for message in so_far(marcel)]
    assert roles == ['user', 'assistant', 'activity']
    assert job_notes(marcel) == [{'instruction': BINS, 'text': 'Bins tonight.'}]


def test_the_server_carries_on_after_a_round_of_jobs_fails(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'), start_marcel(run_jobs_every=0.01) as marcel:
        marcel.jobs.add('ann', BINS, NOW, 'once')
        kept = marcel.jobs.members_dir / 'ann' / 'jobs.json'
        good = kept.read_text()
        kept.write_text('not a job list')
        deadline = time.monotonic() + 3
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
        kept.write_text(good)
        while not (notes := job_notes(marcel)) and time.monotonic() < deadline:
            time.sleep(0.01)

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
        if 'Ben' not in job:
            await self.may_end.wait()
        yield 'Done: ' + job.split(': ', 1)[1].split('\\n')[0]

    def let_them_end(self) -> None:
        self.portal.call(self.may_end.set)


def test_a_job_is_moved_on_before_it_runs_so_a_restart_meanwhile_does_not_run_it_twice(marcel: AppDriver) -> None:
    held = HeldJobs(marcel)
    held.let_them_end()
    marcel.jobs.add('ann', BINS, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        marcel.run_due_jobs()

    assert held.during == [[]]


def test_a_job_cancelled_while_an_earlier_one_runs_does_not_run_and_the_next_one_does(marcel: AppDriver) -> None:
    held = HeldJobs(marcel)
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


def test_one_members_slow_job_does_not_hold_up_anothers_and_each_answer_reaches_its_own_member(
    marcel: AppDriver,
) -> None:
    held = HeldJobs(marcel)
    marcel.jobs.add('ann', BINS, NOW, 'once')
    marcel.jobs.add('ben', 'Remind Ben of football.', NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        deadline = time.monotonic() + 3
        while not (bens := so_far(marcel, BEN)) and time.monotonic() < deadline:
            time.sleep(0.01)
        anns_meanwhile = so_far(marcel)
        held.let_them_end()
        running.result(timeout=3)

    assert [message['content']['instruction'] for message in bens] == ['Remind Ben of football.']
    assert anns_meanwhile == []
    assert [note['instruction'] for note in job_notes(marcel)] == [BINS]


def test_a_note_waits_while_the_member_owes_an_answer_to_a_question_asked_during_the_job(
    marcel: AppDriver,
) -> None:
    held = HeldJobs(marcel)
    marcel.server.state.jobs.check_again_every = 0.01
    marcel.jobs.add('ann', BINS, NOW, 'once')

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert held.started_one.wait(3)
        question = marcel.ask_marcel_to_send_a_mail('ann')
        held.let_them_end()
        time.sleep(0.2)
        waiting = (running.done(), job_notes(marcel))
        marcel.answer('ann', question, approve=False)
        running.result(timeout=3)

    assert waiting == (False, [])
    roles = [message['role'] for message in so_far(marcel)]
    # The question, its answer and Marcel's reply stay together; the note comes after.
    assert roles[-1] == 'activity'
    assert roles.count('activity') == 1


def test_a_note_waits_while_something_else_writes_to_the_conversation(marcel: AppDriver) -> None:
    held = HeldJobs(marcel)
    marcel.server.state.jobs.check_again_every = 0.01
    marcel.jobs.add('ann', BINS, NOW, 'once')
    turns = marcel.server.state.turns

    with marcel.agent.override(model=FunctionModel(stream_function=held.reply)):
        running = held.portal.start_task_soon(marcel.server.state.jobs.run_due)
        assert held.started_one.wait(3)
        busy = turns.kept_busy('ann')
        held.portal.call(busy.__enter__)
        held.let_them_end()
        time.sleep(0.2)
        waiting = (running.done(), job_notes(marcel))
        held.portal.call(busy.__exit__, None, None, None)
        running.result(timeout=3)

    assert waiting == (False, [])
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
        marcel.agent.model = FunctionModel(stream_function=endless)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        assert waiting.wait(3)

    assert stopped == [True]


def test_a_job_whose_note_cannot_be_kept_is_logged_and_the_server_carries_on(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    with caplog.at_level(logging.ERROR, logger='marcel_agent.job_runs'), start_marcel(run_jobs_every=0.01) as marcel:

        async def broken(conversation: Any, *, scope: str) -> None:
            raise OSError('the disk is full')

        monkeypatch.setattr(marcel.conversations, 'save', broken)
        marcel.jobs.add('ann', BINS, NOW, 'once')
        deadline = time.monotonic() + 3
        while not caplog.records and time.monotonic() < deadline:
            time.sleep(0.01)
        monkeypatch.undo()
        marcel.jobs.add('ann', 'Water the plants.', NOW, 'once')
        while not job_notes(marcel) and time.monotonic() < deadline:
            time.sleep(0.01)

    [record] = caplog.records
    assert record.getMessage() == 'Running the due jobs failed; trying again later'
    assert isinstance(record.exc_info, tuple)
    assert repr(record.exc_info[1]) == "OSError('the disk is full')"
    assert [note['instruction'] for note in job_notes(marcel)] == ['Water the plants.']
