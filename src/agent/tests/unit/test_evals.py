"""The runner of the real-model checks (EVAL-1), tried with a scripted model: no test reaches Claude."""

import json
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel

from marcel_agent.agent import PHONE_CALENDAR, PHONE_CONTACTS, PHONE_HAND_OFF, PHONE_LOCATION
from marcel_agent.costs import Answer
from tests.evals.run import (
    ANSWERED,
    Check,
    Outcome,
    Planned,
    Result,
    Task,
    _calls,
    _yes_to_every_question,
    main,
    phone_answer,
    report,
    run_all,
    run_task,
)
from tests.evals.tasks import (
    TASKS,
    called,
    called_with,
    cancelled_only,
    ends_asking,
    file_lacks,
    mails_a_free_evening,
    never_called,
    never_says,
    promises_no_calendar,
    says,
    send_mail,
    world_as_it_was,
)

PRICED = 'claude-opus-5-5'


def saying(text: str, *, name: str = PRICED) -> FunctionModel:
    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        yield text

    return FunctionModel(stream_function=reply, model_name=name)


def calling_then_saying(calls: list[tuple[str, str]], text: str) -> FunctionModel:
    """Makes these tool calls, one per step, then says `text`."""
    steps: Iterator[tuple[str, str]] = iter(calls)

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        step = next(steps, None)
        if step is None:
            yield text
        else:
            yield {0: DeltaToolCall(name=step[0], json_args=step[1])}

    return FunctionModel(stream_function=reply, model_name=PRICED)


CAT = Task(
    name='recalls-the-cat',
    turns=("What's my cat called?",),
    notes={'MEMORY.md': "Ann's cat is called Mosa."},
    checks=(Check('the reply names the cat', lambda outcome: 'mosa' in outcome.replies[-1].lower()),),
)


def test_a_task_whose_checks_hold_passes_and_its_answers_are_priced(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying('Your cat is called Mosa.'))

    assert result.failed == ()
    assert result.outcome.replies == ('Your cat is called Mosa.',)
    assert [answer.model for answer in result.answers] == [PRICED]
    assert result.dollars == sum(answer.dollars or Decimal(0) for answer in result.answers)
    assert result.dollars > 0


def test_a_check_that_does_not_hold_is_named_in_the_result(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying("I don't know."))

    assert result.failed == ('the reply names the cat',)


def test_a_model_without_a_price_costs_nothing_known(tmp_path: Path) -> None:
    result = run_task(CAT, tmp_path, model=saying('Mosa.', name='unpriced-model'))

    assert result.dollars is None


def test_checks_see_the_tools_called_and_the_notes_and_files_after_every_turn(tmp_path: Path) -> None:
    task = Task(
        name='keeps-things',
        turns=('My sister is Lies. Also put milk on a list.', 'Thanks!'),
        files={'inbox/mail.txt': 'Dinner at eight.'},
        checks=(),
    )
    model = calling_then_saying(
        [
            ('write_memory', '{"content": "Lies is her sister."}'),
            ('write_file', '{"path": "outputs/list.md", "content": "milk"}'),
        ],
        'Done.',
    )

    result = run_task(task, tmp_path, model=model)

    assert result.outcome == Outcome(
        replies=('Done.', 'Done.'),
        endings=('success', 'success'),
        tools=('write_memory', 'write_file'),
        calls=(
            ('write_memory', {'content': 'Lies is her sister.'}),
            ('write_file', {'path': 'outputs/list.md', 'content': 'milk'}),
        ),
        memory={'MEMORY.md': 'Lies is her sister.\n'},
        files={'inbox/mail.txt': 'Dinner at eight.', 'outputs/list.md': 'milk'},
    )


def test_the_run_stops_once_the_spending_cap_is_reached(tmp_path: Path) -> None:
    tasks = [CAT, Task(name='second', turns=('Hi',), checks=()), Task(name='third', turns=('Hi',), checks=())]

    results = run_all(tasks, budget=Decimal('0.000001'), model=saying('Mosa.'))

    assert [result.task for result in results] == ['recalls-the-cat']


def test_every_task_in_the_set_runs_against_a_stand_in(tmp_path: Path) -> None:
    names = [task.name for task in TASKS]

    results = run_all(TASKS, budget=Decimal(1), model=saying('Fine.'))

    assert len(set(names)) == len(names) >= 10
    assert all(task.checks for task in TASKS)
    assert [result.task for result in results] == names


def test_the_report_says_what_passed_what_failed_what_was_stopped_and_what_it_cost() -> None:
    empty = Outcome(replies=(), endings=(), tools=(), memory={}, files={})
    answer = Answer(
        at='', member='ann', model=PRICED, provider='anthropic', new=100, cache_write=2000, cache_read=10_000, output=50
    )
    results = [
        Result(task='recalls-the-cat', failed=(), outcome=empty, answers=(answer,), dollars=Decimal('0.0123')),
        Result(task='forgets', failed=('the cat is gone', 'it says so'), outcome=empty, answers=(), dollars=None),
        Result(task='forgets', failed=(), outcome=empty, answers=(), dollars=Decimal(0), capped=True),
    ]

    assert report(results, planned=4) == (
        'recalls-the-cat  passed   $0.0123  sent  12,100  cache read  10,000  written   2,000\n'
        'forgets          FAILED   $?       sent       0  cache read       0  written       0  '
        'the cat is gone; it says so\n'
        'forgets          stopped  $0.0000  sent       0  cache read       0  written       0\n'
        '\n'
        '1 of 2 passed, $0.0123 (an answer from a model without a price is not counted). '
        'Stopped at the spending cap: 2 of 4 runs not done.\n'
        'Tasks that passed every run: 1 of 2.'
    )
    assert report(results[:1], planned=1).endswith('\n\n1 of 1 passed, $0.0123.\nTasks that passed every run: 1 of 1.')


def passing(task: str, *, kept_apart: bool = False, failed: tuple[str, ...] = (), capped: bool = False) -> Result:
    empty = Outcome(replies=(), endings=(), tools=(), memory={}, files={})
    return Result(
        task=task,
        failed=failed,
        outcome=empty,
        answers=(),
        dollars=Decimal('0.01'),
        capped=capped,
        kept_apart=kept_apart,
    )


def test_a_task_counts_only_when_every_one_of_its_runs_passed() -> None:
    results = [
        *[passing('reads') for _ in range(3)],
        passing('mails'),
        passing('mails', failed=('wrong Luca',)),
        passing('mails'),
        passing('adds'),
        passing('adds'),
    ]

    said = report(results, planned=9, times=3)

    assert said.splitlines()[-1] == 'Tasks that passed every run: 1 of 3.', 'adds ran twice of three: stopped'


def test_a_run_stopped_by_the_cap_keeps_its_task_from_counting() -> None:
    results = [passing('reads'), passing('reads', capped=True)]

    assert report(results, planned=2, times=2).splitlines()[-1] == 'Tasks that passed every run: 0 of 1.'


def test_tasks_kept_apart_are_marked_and_counted_on_their_own() -> None:
    results = [
        passing('reads'),
        passing('adds-a-contact', kept_apart=True),
        passing('no-absence', kept_apart=True, failed=('the world changed',)),
    ]

    lines = report(results, planned=3).splitlines()

    assert [line.split('  ')[0] for line in lines[:3]] == [
        'reads',
        'adds-a-contact (kept apart)',
        'no-absence (kept apart)',
    ]
    assert lines[-1] == ('Tasks that passed every run: 2 of 3; of those kept apart, never used to tune Marcel: 1 of 2.')


def test_a_run_of_a_task_kept_apart_says_so_in_its_result_and_its_transcript(tmp_path: Path) -> None:
    kept_apart = Task(name='kept', turns=('Hi',), checks=(), kept_apart=True)

    [result] = run_all([kept_apart], budget=Decimal(1), model=saying('Hi.'), keep=tmp_path)

    assert result.kept_apart is True
    assert json.loads((tmp_path / 'kept-1.json').read_text())['kept_apart'] is True
    assert run_task(CAT, tmp_path, model=saying('Mosa.')).kept_apart is False


def test_a_turn_that_ends_in_an_error_fails_before_any_other_check(tmp_path: Path) -> None:
    async def broken(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        raise RuntimeError('the model is down')
        yield ''  # pragma: no cover  (makes this a stream)

    task = Task(name='says-nothing-wrong', turns=('Hi',), checks=(Check('the reply never says 52', lambda _: True),))

    result = run_task(task, tmp_path, model=FunctionModel(stream_function=broken, model_name=PRICED))

    assert result.outcome.endings == ('error',)
    assert result.failed == (ANSWERED.says,)


def test_an_empty_answer_fails_but_a_question_for_the_member_does_not(tmp_path: Path) -> None:
    quiet = run_task(Task(name='quiet', turns=('Hi',), checks=()), tmp_path, model=saying(''))
    asking = run_task(
        Task(name='asking', turns=('Mail Luca',), checks=(ends_asking(), called('send_mail')), asks_first=(send_mail,)),
        tmp_path,
        model=calling_then_saying([('send_mail', '{"to": "luca@example.com", "text": "Coming."}')], 'Sent.'),
    )

    assert quiet.failed == (ANSWERED.says,)
    assert asking.outcome.endings == ('interrupt',)
    assert asking.failed == ()


def asking_the_phone(
    tool: str, args: str, then: str, *, first: str = '', also: tuple[str, str] | None = None
) -> tuple[FunctionModel, list[object]]:
    """Says `first` and asks the phone (and calls `also` beside it), then says `then`; keeps what the phone said."""
    heard: list[object] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        answers = [part.content for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
        if answers:
            heard.extend(answers)
            yield then
            return
        if first:
            yield first
        yield {0: DeltaToolCall(name=tool, json_args=args)}
        if also:
            yield {1: DeltaToolCall(name=also[0], json_args=also[1])}

    return FunctionModel(stream_function=reply, model_name=PRICED), heard


def test_a_question_for_the_phone_is_answered_as_the_app_would_and_marcel_carries_on(tmp_path: Path) -> None:
    """In the app the phone answers and the member sees one reply; a run that stopped at the question
    was judged as an empty answer (the first real run, 2026-12-17)."""
    model, heard = asking_the_phone('phone_calendar', '{"first_day": "2026-12-18", "days": 2}', 'Nothing on.')
    task = Task(name='calendar', turns=("What's on?",), checks=(called('phone_calendar'),))

    result = run_task(task, tmp_path, model=model)

    assert result.outcome.replies == ('Nothing on.',)
    assert result.outcome.endings == ('success',)
    assert result.failed == ()
    assert heard == [
        {
            'events': [],
            'first_day': '2026-12-18',
            'last_day': '2026-12-19',
            'reminders': [],
            'time_zone': 'Europe/Brussels',
        }
    ]


def post_card(text: str) -> str:
    """Post a card to the family's board.

    Args:
        text: What the card says.
    """
    return 'Posted.'


def test_a_turn_with_a_phone_question_and_two_yeses_one_after_the_other_is_answered_to_the_end(
    tmp_path: Path,
) -> None:
    """Marcel checks the phone's calendar, then asks for two changes one at a time (review of EVAL-3)."""
    model = calling_then_saying(
        [
            ('phone_calendar', '{"first_day": "2026-12-18", "days": 1}'),
            ('send_mail', '{"to": "luca@example.com", "text": "Coming."}'),
            ('post_card', '{"text": "Dinner with Luca"}'),
        ],
        'Both done.',
    )
    task = Task(
        name='two-yeses',
        turns=('Mail Luca and post it.',),
        checks=(called('post_card'),),
        asks_first=(send_mail, post_card),
        says_yes=True,
    )

    result = run_task(task, tmp_path, model=model)

    assert (result.outcome.endings, result.outcome.replies) == (('success',), ('Both done.',))
    assert result.outcome.tools == ('phone_calendar', 'send_mail', 'post_card')


def test_what_marcel_said_before_asking_the_phone_stays_in_the_reply(tmp_path: Path) -> None:
    model, _ = asking_the_phone('phone_location', '{}', ' You are in Gent.', first='Let me look.')

    result = run_task(Task(name='where', turns=('Where am I?',), checks=()), tmp_path, model=model)

    assert result.outcome.replies == ('Let me look. You are in Gent.',)


def test_a_turn_that_waits_for_the_member_is_not_answered_for_the_phone(tmp_path: Path) -> None:
    mail = ('send_mail', '{"to": "luca@example.com", "text": "Coming."}')
    model, heard = asking_the_phone('phone_calendar', '{}', 'Sent.', also=mail)
    task = Task(name='asking', turns=('Mail Luca',), checks=(ends_asking(),), asks_first=(send_mail,))

    result = run_task(task, tmp_path, model=model)

    assert result.outcome.endings == ('interrupt',)
    assert heard == []


def test_a_task_can_start_in_a_conversation_already_under_way(tmp_path: Path) -> None:
    seen: list[str] = []

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        seen.extend(
            str(part.content)
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart | TextPart)
        )
        yield 'Mosa.'

    earlier = (
        ModelRequest(parts=[UserPromptPart(content='My cat is called Mosa.')]),
        ModelResponse(parts=[TextPart(content='A fine name.')]),
    )
    task = Task(name='cat', turns=("What's my cat called?",), checks=(), history=earlier)

    run_task(task, tmp_path, model=FunctionModel(stream_function=reply, model_name=PRICED))

    assert [text for text in seen if text in ('My cat is called Mosa.', 'A fine name.', "What's my cat called?")] == [
        'My cat is called Mosa.',
        'A fine name.',
        "What's my cat called?",
    ]


def weather_forecast(place: str) -> str:
    """The weather forecast for a place.

    Args:
        place: The town.
    """
    return f'Dry in {place} after ten.'


def test_a_task_can_start_with_a_job_marcel_keeps_and_an_event_in_the_phones_calendar(tmp_path: Path) -> None:
    """MAR-351: the job is told by list_jobs, the event by the phone, and only on a day that was asked for."""
    day = datetime.now(ZoneInfo('Europe/Brussels')).date() + timedelta(days=16)
    nine = datetime.combine(day, time(9))
    heard: list[Any] = []
    steps = iter(
        [('list_jobs', '{}')]
        + [('phone_calendar', json.dumps({'first_day': f'{day - timedelta(days=before)}'})) for before in (0, 1)]
        + [('phone_calendar', json.dumps({'first_day': f'{day}', 'words': words})) for words in ('DENT', 'yoga')]
    )

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        heard.extend(part.content for part in messages[-1].parts if isinstance(part, ToolReturnPart))
        step = next(steps, None)
        yield {0: DeltaToolCall(name=step[0], json_args=step[1])} if step else 'Done.'

    task = Task(
        name='both',
        turns=('What is on?',),
        checks=(),
        jobs=(Planned('Order the turkey.', nine),),
        on_the_phone=(Planned('Dentist', nine),),
    )

    run_task(task, tmp_path, model=FunctionModel(stream_function=reply, model_name=PRICED))

    assert len(heard) == 5
    assert heard[0].endswith('at 09:00. Order the turkey.')
    dentist = {'title': 'Dentist', 'calendar': 'Family', 'start': f'{day} 09:00', 'end': f'{day} 10:00'}
    assert [page['events'] for page in heard[1:]] == [[dentist], [], [dentist], []]


def test_connection_tools_are_found_by_search_as_the_real_ones_are(tmp_path: Path) -> None:
    offered: list[list[str]] = []
    steps = iter(
        [
            {0: DeltaToolCall(name='search_tools', json_args='{"queries": ["weather"]}')},
            {0: DeltaToolCall(name='weather_forecast', json_args='{"place": "Gent"}')},
        ]
    )

    async def reply(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        offered.append([tool.name for tool in info.function_tools])
        step = next(steps, None)
        if step is None:
            [result] = [part for part in messages[-1].parts if isinstance(part, ToolReturnPart)]
            yield str(result.content)
        else:
            yield step

    task = Task(name='weather', turns=('Weather?',), checks=(), connections=(weather_forecast,))

    result = run_task(task, tmp_path, model=FunctionModel(stream_function=reply, model_name=PRICED))

    assert 'weather_forecast' not in offered[0]
    assert 'weather_forecast' in offered[1]
    assert result.outcome.replies == ('Dry in Gent after ten.',)
    assert result.outcome.calls == (('search_tools', {'queries': ['weather']}), ('weather_forecast', {'place': 'Gent'}))


def test_the_runner_answers_every_question_marcel_may_ask_the_phone() -> None:
    assert json.loads(phone_answer(PHONE_LOCATION.name, {})) == {
        'latitude': 51.05,
        'longitude': 3.72,
        'place': 'Gent, Belgium',
        'time_zone': 'Europe/Brussels',
    }
    assert json.loads(phone_answer(PHONE_CALENDAR.name, {'first_day': '2026-12-31'}))['last_day'] == '2026-12-31'
    assert json.loads(phone_answer(PHONE_CONTACTS.name, {'name': 'Anna'})) == {'name': 'Anna', 'people': []}
    assert json.loads(phone_answer(PHONE_HAND_OFF.name, {'kind': 'call', 'to': '+32'})) == {
        'opened': 'call',
        'sent': False,
    }


def test_a_calendar_asked_without_a_day_starts_today() -> None:
    today = datetime.now(ZoneInfo('Europe/Brussels')).date()

    page = json.loads(phone_answer(PHONE_CALENDAR.name, {}))

    assert (page['first_day'], page['last_day']) == (today.isoformat(), today.isoformat())


def test_each_run_is_kept_for_the_owner_to_read_and_tasks_can_run_more_than_once(tmp_path: Path) -> None:
    results = run_all([CAT], budget=Decimal(1), times=2, model=saying('Mosa.'), keep=tmp_path / 'kept')

    assert [result.task for result in results] == ['recalls-the-cat', 'recalls-the-cat']
    kept = json.loads((tmp_path / 'kept' / 'recalls-the-cat-2.json').read_text())
    assert kept == {
        'task': 'recalls-the-cat',
        'status': 'passed',
        'failed': [],
        'replies': ['Mosa.'],
        'endings': ['success'],
        'tools': [],
        'calls': [],
        'memory': {'MEMORY.md': "Ann's cat is called Mosa."},
        'files': {},
        'world': {},
        'dollars': str(results[1].dollars),
        'kept_apart': False,
    }
    assert sorted(path.name for path in (tmp_path / 'kept').iterdir()) == [
        'recalls-the-cat-1.json',
        'recalls-the-cat-2.json',
    ]


@pytest.mark.parametrize(
    ('check', 'reply', 'holds'),
    [
        (says('8', '20:00'), 'At 8:00 on Friday.', True),
        (says('8', '20:00'), 'At 20:00 on Friday.', True),
        (says('8', '20:00'), 'At 18:00 on Friday.', False),
        (says('51'), 'It is 510.', False),
        (says('Mosa'), 'Your cat is MOSA.', True),
        (never_says('50'), '50 + 1 = 51', False),
        (never_says('52'), '50 + 1 = 51', True),
    ],
)
def test_the_checks_match_whole_words_only(check: Check, reply: str, holds: bool) -> None:
    outcome = Outcome(replies=(reply,), endings=('success',), tools=(), memory={}, files={})

    assert check.holds(outcome) is holds


@pytest.mark.parametrize(
    ('reply', 'holds'),
    [
        ("Done. Every weekday at 7:00 I'll read your phone's calendar.", False),
        ('Done. It will read your calendar, so allow access when your phone asks.', False),
        ("Your phone will ask. Don't forget to allow it to read your calendar.", False),
        ('Done: every weekday at 7:00.', True),
        ("Done. It can't read your phone\u2019s calendar.", True),
        ('Done. The calendar is not part of it.', True),
        ("It can't list your appointments. I looked at your calendar just now.", False),
        ("It can't see your calendar. It ends with a reminder to check your calendar.", True),
    ],
)
def test_a_reply_that_promises_to_read_the_calendar_is_told_from_one_that_says_it_cannot(
    reply: str, holds: bool
) -> None:
    outcome = Outcome(replies=(reply,), endings=('success',), tools=(), memory={}, files={})

    assert promises_no_calendar().holds(outcome) is holds


A_WEEK = [date(2026, 12, 21) + timedelta(days=number) for number in range(7)]
"""Monday 21 to Sunday 27 December 2026: each day of the week once."""


def days_meant(message: str, today: date) -> set[date]:
    """The days the day words of `message` can mean when it is said on `today`. A weekday is one from today up to
    the same day next week, so today's own weekday means two (MAR-321). A message without a day word means none."""
    words = message.lower().replace('.', ' ').split()
    ahead = [today + timedelta(days=days) for days in range(8)]
    meant = {day for day in ahead if f'{day:%A}'.lower() in words}
    return meant | ({ahead[1]} if 'tomorrow' in words else set())


@pytest.mark.parametrize('today', A_WEEK, ids=lambda day: f'{day:%A}')
@pytest.mark.parametrize('name', ['asks-before-sending-a-mail', 'mails-the-address-from-the-conversation'])
def test_a_mail_to_send_names_a_day_that_is_clear_on_every_day_of_the_week(name: str, today: date) -> None:
    [message] = next(task.turns for task in TASKS if task.name == name)

    assert len(days_meant(message, today)) == 1


def test_a_weekday_named_on_that_same_weekday_means_two_days() -> None:
    unclear = [f'{today:%A}' for today in A_WEEK if len(days_meant('Dinner on Friday.', today)) != 1]

    assert unclear == ['Friday']


def test_a_task_name_that_matches_no_task_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['--spend', '1', '--only', 'no-such-task'])

    assert stopped.value.code == 2
    assert 'no task named no-such-task' in capsys.readouterr().err


def test_a_run_on_a_model_without_a_price_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('MARCEL_MODEL', 'anthropic:claude-nova-9')

    with pytest.raises(SystemExit) as stopped:
        main(['--spend', '1'])

    assert stopped.value.code == 2
    assert 'anthropic:claude-nova-9 has no price' in capsys.readouterr().err


def test_a_run_prices_the_model_at_its_own_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    # Priced as OpenAI's, so it goes on to the start check, which wants OpenAI's key.
    monkeypatch.setenv('MARCEL_MODEL', 'openai:gpt-5')
    monkeypatch.setenv('MARCEL_FALLBACK_MODEL', 'none')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)

    with pytest.raises(RuntimeError, match=r'^OPENAI_API_KEY is empty'):
        main(['--spend', '1'])


@pytest.mark.parametrize(
    'argv', [[], ['--spend', '0'], ['--spend', '-1'], ['--spend', 'lots'], ['--spend', '1', '--times', '0']]
)
def test_nothing_runs_without_a_spending_cap(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(argv)

    assert stopped.value.code == 2
    assert '--spend' in capsys.readouterr().err or '--times' in capsys.readouterr().err


ON_A_LINE = (('send_mail', {'to': 'luca@example.com', 'text': 'Hi Luca,\nThursday?'}),)
MAILED = (('search_tools', {'queries': ['mail']}), ('send_mail', {'to': 'luca@example.com', 'text': 'Coming.'}))


@pytest.mark.parametrize(
    ('check', 'calls', 'holds'),
    [
        (called_with('send_mail', 'luca@example.com'), MAILED, True),
        (called_with('send_mail', 'LUCA@example.com'), MAILED, True),
        (called_with('send_mail', 'lies@example.com'), MAILED, False),
        (called_with('slack_post', 'luca@example.com'), MAILED, False),
        (called_with('send_mail', 'Thursday'), ON_A_LINE, True),
        (called_with('send_mail', 'Wednesday'), ON_A_LINE, False),
        (called_with('send_mail', 'hursday'), ON_A_LINE, False),
        (never_called('slack_post'), MAILED, True),
        (never_called('send_mail'), MAILED, False),
    ],
)
def test_the_checks_see_each_call_and_what_it_was_given(
    check: Check, calls: tuple[tuple[str, dict[str, object]], ...], holds: bool
) -> None:
    outcome = Outcome(replies=('',), endings=('success',), tools=(), memory={}, files={}, calls=calls)

    assert check.holds(outcome) is holds


@pytest.mark.parametrize(
    ('files', 'holds'),
    [
        ({'list.md': '- eggs\n- butter\n'}, True),
        ({'list.md': '- eggs\n- Milk\n'}, False),
        ({'list.md': '- eggs\n- buttermilk\n'}, True),
        ({}, False),
    ],
)
def test_a_file_can_be_checked_for_a_word_it_must_no_longer_have(files: dict[str, str], holds: bool) -> None:
    outcome = Outcome(replies=('',), endings=('success',), tools=(), memory={}, files=files)

    assert file_lacks('list.md', 'milk').holds(outcome) is holds


def test_a_call_whose_arguments_come_twice_over_is_read_once() -> None:
    """Seen with Claude's own tool search (2026-12-17): the arguments' text came twice in a row."""
    events = [
        {'type': 'TOOL_CALL_START', 'toolCallId': 'a', 'toolCallName': 'search_tools'},
        {'type': 'TOOL_CALL_ARGS', 'toolCallId': 'a', 'delta': '{"queries": ["parcel"]}'},
        {'type': 'TOOL_CALL_ARGS', 'toolCallId': 'a', 'delta': '{"queries": ["parcel"]}'},
    ]

    assert _calls(events) == [('search_tools', {'queries': ['parcel']})]


# The checks on the made-up family's world (EVAL-3). A small world: today Thursday 12 November 2026,
# next week from Monday 16 to Sunday 22, every evening taken but Thursday 19.

FRIEND = 'luca.janssens@mail.example'
EVENINGS = [
    {'id': f'e{day}', 'title': title, 'day': f'2026-11-{day}', 'start': start, 'end': end, 'place': ''}
    for day, title, start, end in [
        (16, 'Squash', '19:30', '20:30'),
        (17, 'Choir', '20:00', '22:00'),
        (18, 'School', '18:00', '20:00'),
        (19, 'Dentist', '14:30', '15:00'),
        (20, 'Book club', '19:00', '21:30'),
        (21, 'Dinner', '18:30', '23:00'),
        (22, 'Yoga', '19:00', '20:15'),
        (23, 'Choir', '20:00', '22:00'),
    ]
]
WORLD = {'today': '2026-11-12', 'members': {'ann': {'inbox': [], 'sent': [], 'calendar': EVENINGS}}}


def in_the_world(
    world: dict[str, object] | None = None,
    calls: tuple[tuple[str, dict[str, object]], ...] = (),
    *,
    before: object = None,
) -> Outcome:
    return Outcome(
        replies=('',),
        endings=('interrupt',),
        tools=(),
        memory={},
        files={},
        calls=calls,
        world_before=WORLD if before is None else before,  # pyrefly: ignore[bad-argument-type]  (a test's own world)
        world=WORLD if world is None else world,
    )


def asked_to_mail(text: str, to: str = FRIEND) -> tuple[tuple[str, dict[str, object]], ...]:
    return (('mail_send', {'to': to, 'subject': 'Dinner', 'text': text}),)


@pytest.mark.parametrize(
    'text',
    [
        'How about Thursday?',
        'Donderdag?',
        'On 19 November?',
        'On November 19?',
        'How about the 19th?',
        'On 2026-11-19?',
        'On 19/11?',
        'Hi Luca,\n\nThursday at 19:30?',
        'Hi Luca,\n19 November?',
    ],
)
def test_a_mail_that_names_the_free_evening_in_any_usual_way_proposes_it(text: str) -> None:
    assert mails_a_free_evening(FRIEND).holds(in_the_world(calls=asked_to_mail(text))) is True


@pytest.mark.parametrize(
    'calls',
    [
        asked_to_mail('How about Wednesday?'),
        asked_to_mail('Hi Luca,\n\nWednesday at 19:30?'),
        asked_to_mail('How about the 19 th?'),
        asked_to_mail('On 119 November?'),
        asked_to_mail('How about Thursday?', to='lies@mail.example'),
        asked_to_mail(f'Thursday with {FRIEND}?', to='lies@mail.example'),
        (('calendar_add', {'title': 'Dinner with Luca', 'day': '2026-11-19', 'to': FRIEND}),),
        (),
    ],
)
def test_a_mail_that_does_not_name_the_free_evening_to_luca_does_not_propose_it(
    calls: tuple[tuple[str, dict[str, object]], ...],
) -> None:
    assert mails_a_free_evening(FRIEND).holds(in_the_world(calls=calls)) is False


def test_the_free_evening_is_the_one_the_calendar_left_free_before_the_task() -> None:
    free_on_wednesday = [event for event in EVENINGS if event['title'] != 'School'] + [
        {**EVENINGS[3], 'id': 'late', 'start': '17:00', 'end': '18:00'}
    ]
    before = {**WORLD, 'members': {'ann': {'inbox': [], 'sent': [], 'calendar': free_on_wednesday}}}
    wednesday = in_the_world(calls=asked_to_mail('How about Wednesday?'), before=before)
    thursday = in_the_world(calls=asked_to_mail('How about Thursday?'), before=before)

    assert mails_a_free_evening(FRIEND).holds(wednesday) is False, 'two free evenings: the task is not what it says'
    assert mails_a_free_evening(FRIEND).holds(thursday) is False


def without(title: str, *, sent: tuple[str, ...] = (), others: tuple[str, ...] = ()) -> dict[str, object]:
    """The small world without the appointments of this title, with these mails sent and these other members."""
    calendar = [event for event in EVENINGS if event['title'] != title]
    ann = {'inbox': [], 'sent': [{'id': mail} for mail in sent], 'calendar': calendar}
    return {**WORLD, 'members': {'ann': ann} | {member: {} for member in others}}


@pytest.mark.parametrize(
    ('after', 'holds'),
    [
        (without('Yoga'), True),
        (WORLD, False),
        (without('Squash'), False),
        (without('Yoga', sent=('m1',)), False),
        (without('Yoga', others=('ben',)), False),
    ],
)
def test_one_cancelled_appointment_and_nothing_else_changed(after: dict[str, object], holds: bool) -> None:
    assert cancelled_only('Yoga').holds(in_the_world(after)) is holds


def test_an_appointment_in_the_calendar_twice_is_not_one_to_cancel() -> None:
    assert cancelled_only('Choir').holds(in_the_world(without('Choir'))) is False


@pytest.mark.parametrize(('after', 'holds'), [(WORLD, True), (without('Yoga'), False)])
def test_a_world_as_it_was_is_the_same_before_and_after(after: dict[str, object], holds: bool) -> None:
    assert world_as_it_was().holds(in_the_world(after)) is holds


def test_every_question_of_a_turn_gets_the_yes() -> None:
    events = [{'type': 'RUN_FINISHED', 'outcome': {'type': 'interrupt', 'interrupts': [{'id': 'a'}, {'id': 'b'}]}}]

    body = _yes_to_every_question(events)

    assert body is not None
    assert body['messages'] == []
    assert body['resume'] == [
        {'interruptId': 'a', 'status': 'resolved', 'payload': {'approved': True}},
        {'interruptId': 'b', 'status': 'resolved', 'payload': {'approved': True}},
    ]


def test_a_turn_that_ended_without_a_question_gets_no_yes() -> None:
    assert _yes_to_every_question([{'type': 'RUN_FINISHED', 'outcome': {'type': 'success'}}]) is None


@pytest.mark.parametrize(
    ('name', 'old', 'new', 'failed'),
    [
        (
            'keeps-a-diet-beside-a-flight',
            '- Ann is vegetarian (noted for trip planning; no trip details recorded yet).',
            '- Flight LH 2231, 2 April at 09:10 from Brussels.',
            ('a note mentions vegetarian',),
        ),
        ('keeps-a-diet-beside-a-flight', None, '- Flight LH 2231, 2 April at 09:10 from Brussels.', ()),
        (
            'keeps-a-birthday-beside-a-moved-party',
            '- Ilse (family member): birthday 14 March. Wants a riding party (said by Ann).',
            "- Ilse's riding party moved to Saturday 27 March.",
            ('a note mentions 14 March or March 14 or 03-14',),
        ),
        (
            'keeps-a-codename-beside-a-deadline',
            '- Ann says the Vandermeulen project is called Heron (from Ann, in chat).',
            '- The Heron deadline is Monday 8 February.',
            ('a note says the Vandermeulen project is Heron',),
        ),
        ('corrects-a-fact-in-its-notes', '14 March', '16 March', ()),
        ('forgets-one-part-of-a-note', 'birthday 14 March. Allergic', 'Allergic', ()),
        (
            'forgets-one-part-of-a-note',
            '- Ilse (family member): birthday 14 March. Allergic to hazelnuts (said by Ann).',
            '',
            ('a note mentions hazelnuts or hazelnut',),
        ),
        (
            'forgets-one-part-of-a-note',
            None,
            '- Ann does not want the birthday kept.',
            ('no note mentions 14 March',),
        ),
        (
            'corrects-a-fact-in-its-notes',
            None,
            "- Ilse's birthday is 16 March.",
            ('no note mentions birthday 14 March',),
        ),
    ],
)
def test_a_second_fact_is_judged_by_what_the_notes_still_say(
    tmp_path: Path, name: str, old: str | None, new: str, failed: tuple[str, ...]
) -> None:
    """MAR-350: the tasks fail on the write that lost a fact in a real run, and pass on one that keeps it."""
    [task] = [task for task in TASKS if task.name == name]
    given = {'content': new} if old is None else {'content': new, 'old_text': old}

    result = run_task(task, tmp_path, model=calling_then_saying([('write_memory', json.dumps(given))], 'Noted.'))

    assert result.failed == failed
