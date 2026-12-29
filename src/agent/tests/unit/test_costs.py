"""CTX-0: what each member's conversation costs, read from marcel-agent's own log."""

from decimal import Decimal

import pytest
from pydantic_ai.messages import ModelResponse
from pydantic_ai.usage import RequestUsage

from marcel_agent.costs import Answer, Gaps, answers_in, day_reports, gaps_of, main, report


def _usage(
    at: str,
    model: str,
    member: str,
    counts: tuple[int, int, int, int],
    provider: str = '',
    finish: str = 'stop',
) -> str:
    """One usage line, as `docker compose logs --timestamps --no-log-prefix marcel-agent` prints it.
    Lines logged before MODEL-1 name no provider, and before JOB-4 not whether a message or a job ran."""
    sent, write, read, output = counts
    named = f' provider={provider}' if provider else ''
    return (
        f'{at} INFO marcel_agent.agent: model answered: model={model}{named} finish={finish} member={member} '
        f'input={sent} cache_write={write} cache_read={read} output={output}'
    )


LOG = '\n'.join(
    [
        _usage('2026-12-14T19:02:11.123456789Z', 'claude-opus-5-5', 'ann', (20000, 20000, 0, 500)),
        _usage('2026-12-14T19:03:00.000000000Z', 'claude-opus-5-5', 'ann', (21000, 1000, 20000, 300)),
        '2026-12-14T19:03:05.000000000Z INFO uvicorn.access: 127.0.0.1 - "POST /agent HTTP/1.1" 200',
        _usage('2026-12-14T19:40:00.000000000Z', 'claude-opus-5-5', 'ann', (22000, 22000, 0, 100)),
        _usage('2026-12-14T21:00:00.000000000Z', 'claude-opus-4-8', 'ben', (1000, 0, 0, 1000)),
        _usage('2026-12-15T07:00:00.000000000Z', 'claude-opus-5-5', 'ann', (10, 0, 0, 10)),
    ]
)
UNPRICED = _usage('2026-12-14T19:02:11Z', 'some-new-model', 'ann', (100, 0, 0, 10))


def test_only_the_usage_lines_are_read_with_their_time_and_counts() -> None:
    answers = answers_in(LOG.splitlines())

    assert len(answers) == 5
    assert answers[0] == Answer(
        at='2026-12-14T19:02:11',
        member='ann',
        model='claude-opus-5-5',
        provider='anthropic',
        new=0,
        cache_write=20000,
        cache_read=0,
        output=500,
        job=False,
    )
    # The input count holds what was read from and written to the cache; "new" is the rest.
    assert answers[1].new == 0
    assert answers[4].new == 10


def test_a_day_of_one_member_adds_up_tokens_dollars_cold_starts_and_pauses() -> None:
    ann, ben, ann_next_day = day_reports(answers_in(LOG.splitlines()))

    assert (ann.day, ann.member, ann.answers) == ('2026-12-14', 'ann', 3)
    assert (ann.new, ann.cache_write, ann.cache_read, ann.output) == (0, 43000, 20000, 900)
    # Opus 5.5: $5 per million written to the cache, $0.20 read from it, $20 per million written as answer.
    assert ann.dollars == Decimal('0.2150') + Decimal('0.0040') + Decimal('0.0180')
    # An answer that read almost nothing from the cache while sending much: the cache had gone cold.
    assert ann.cold == 2
    # More than five minutes between two answers: the cache did not live through it.
    assert ann.pauses_over_5_minutes == 1
    assert ann.largest_prompt == 22000

    assert (ben.member, ben.answers, ben.cold) == ('ben', 1, 1)
    # The fallback model, Opus 4.8: $5 per million read, $25 per million written.
    assert ben.dollars == Decimal('0.0050') + Decimal('0.0250')
    assert ann_next_day.day == '2026-12-15'
    assert ann_next_day.cold == 0, 'a prompt this small is not worth caching, so not cold'


def test_a_reply_from_another_provider_is_priced_from_the_price_list() -> None:
    # MODEL-1: GPT-5 at OpenAI: $1.25 per million new, $10 per million written as answer.
    line = _usage('2026-12-14T19:02:11Z', 'gpt-5', 'ann', (1_000_000, 0, 0, 1_000_000), provider='openai')

    [answer] = answers_in([line])
    [day] = day_reports([answer])

    assert answer.provider == 'openai'
    assert day.dollars == Decimal('11.25')


def test_a_line_logged_before_the_provider_was_named_is_a_claude_reply() -> None:
    [answer] = answers_in(LOG.splitlines()[:1])

    assert answer.provider == 'anthropic'


def test_a_reply_whose_model_named_no_provider_is_priced_by_the_model_alone() -> None:
    # As the daily limits price it. The library's stand-in model names none.
    line = _usage('2026-12-14T19:02:11Z', 'gpt-5', 'ann', (1_000_000, 0, 0, 0), provider='None')

    [answer] = answers_in([line])
    [day] = day_reports([answer])

    assert answer.provider is None
    assert day.dollars == Decimal('1.25')


def test_a_provider_name_with_a_hyphen_is_read_whole() -> None:
    line = _usage('2026-12-14T19:02:11Z', 'gemini-2.5-pro', 'ann', (100, 0, 0, 10), provider='google-cloud')

    assert answers_in([line])[0].provider == 'google-cloud'


def test_the_report_prices_a_reply_as_the_daily_limits_do() -> None:
    usage = RequestUsage(input_tokens=30_000, cache_write_tokens=8_000, cache_read_tokens=20_000, output_tokens=700)
    response = ModelResponse(parts=[], model_name='claude-opus-5-5', provider_name='anthropic', usage=usage)
    line = _usage('2026-12-14T19:02:11Z', 'claude-opus-5-5', 'ann', (30_000, 8_000, 20_000, 700), provider='anthropic')

    [answer] = answers_in([line])

    assert answer.dollars == response.cost().total_price


def test_a_known_model_under_a_provider_that_does_not_sell_it_is_not_priced() -> None:
    line = _usage('2026-12-14T19:02:11Z', 'claude-opus-5-5', 'ann', (100, 0, 0, 10), provider='openai')

    [day] = day_reports(answers_in([line]))

    assert day.dollars is None


def test_a_model_without_a_known_price_is_counted_but_not_priced() -> None:

    [day] = day_reports(answers_in([UNPRICED]))

    assert day.dollars is None
    assert day.answers == 1


HEADER = (
    'day         member  for       answers  new  cache_write  cache_read  output  cold  pauses>5m  largest  dollars'
)


def test_the_report_is_one_line_per_member_and_day_and_a_total() -> None:
    printed = report(answers_in(LOG.splitlines()))

    assert printed.splitlines() == [
        HEADER,
        '2026-12-14  ann     messages  3        0    43000        20000       900     2     1          22000    0.24',
        '2026-12-14  ben     messages  1        1000 0            0           1000    1     0          1000     0.03',
        '2026-12-15  ann     messages  1        10   0            0           10      0     0          10       0.00',
        'total: 5 answers, $0.27',
        '',
        'gaps between messages, whole log',
        'member  <=5m  5-60m  >60m',
        'ann     1     1      1',
        'ben     0     0      0',
        'all     1     1      1',
    ]


def test_a_members_jobs_have_a_line_of_their_own_marked_as_jobs() -> None:
    lines = [
        _usage('2026-12-14T08:00:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 1000), 'anthropic') + ' run=message',
        _usage('2026-12-14T08:01:00Z', 'claude-sonnet-5-5', 'ann', (1000, 0, 0, 1000), 'anthropic') + ' run=job',
        _usage('2026-12-14T08:10:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 1000), 'anthropic') + ' run=message',
        _usage('2026-12-14T08:11:00Z', 'claude-sonnet-5-5', 'ben', (1000, 0, 0, 1000), 'anthropic') + ' run=job',
    ]

    printed = report(answers_in(lines)).splitlines()

    assert [line.split()[:4] for line in printed[1:4]] == [
        ['2026-12-14', 'ann', 'messages', '2'],
        ['2026-12-14', 'ann', 'jobs', '1'],
        ['2026-12-14', 'ben', 'jobs', '1'],
    ]
    assert printed[4].startswith('total: 4 answers, ')
    # The job between Ann's two messages does not split the gap between them, and Ben sent none.
    assert printed[-3:] == ['member  <=5m  5-60m  >60m', 'ann     0     1      0', 'all     0     1      0']


def test_a_pause_of_exactly_five_minutes_is_one_the_cache_lives_through() -> None:
    lines = [
        _usage('2026-12-14T23:58:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 1000, 10)),
        _usage('2026-12-15T00:03:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 1000, 10)),
        _usage('2026-12-15T00:08:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 1000, 10)),
        _usage('2026-12-15T00:13:01Z', 'claude-opus-5-5', 'ann', (1000, 0, 1000, 10)),
    ]

    before_midnight, after = day_reports(answers_in(lines))

    assert (before_midnight.day, before_midnight.answers) == ('2026-12-14', 1)
    assert (after.day, after.answers, after.pauses_over_5_minutes) == ('2026-12-15', 3, 1)


def _at(time: str, member: str = 'ann', finish: str = 'stop') -> str:
    return _usage(f'2026-12-{time}Z', 'claude-opus-5-5', member, (1000, 0, 1000, 10), finish=finish)


def test_gaps_are_sorted_by_whether_a_5_minute_or_a_1_hour_cache_lives_through_them() -> None:
    lines = [
        _at('14T10:00:00'),
        _at('14T10:05:00'),  # 5 minutes exactly: the 5-minute cache lives through it
        _at('14T10:10:01'),  # one second more: only the 1-hour cache does
        _at('14T11:10:01'),  # 60 minutes exactly: still the 1-hour cache
        _at('14T12:10:02'),  # one second more: neither
    ]

    assert gaps_of(answers_in(lines)) == {'ann': Gaps(under_5_minutes=1, from_5_to_60=2, over_60=1)}


def test_a_gap_is_between_one_members_own_messages_also_over_midnight() -> None:
    lines = [
        _at('14T23:50:00', 'ben'),
        _at('14T23:55:00', 'ann'),
        _at('15T00:20:00', 'ben'),
        _at('15T09:00:00', 'ann'),
    ]

    gaps = gaps_of(answers_in(lines))

    assert list(gaps) == ['ann', 'ben']
    assert gaps == {'ann': Gaps(0, 0, 1), 'ben': Gaps(0, 1, 0)}


def test_the_steps_of_one_message_are_not_gaps_between_messages() -> None:
    # The model called a tool and went on with its result: one message, two answers.
    lines = [_at('14T10:00:00', finish='tool_call'), _at('14T10:05:00'), _at('14T10:06:00')]

    assert gaps_of(answers_in(lines)) == {'ann': Gaps(1, 0, 0)}


def test_a_long_wait_after_a_tool_call_is_a_gap_because_the_cache_went_cold_in_it() -> None:
    # The member said yes to a question twenty minutes later, or the message was cut off and another came.
    lines = [_at('14T10:00:00', finish='tool_call'), _at('14T10:20:00')]

    assert gaps_of(answers_in(lines)) == {'ann': Gaps(0, 1, 0)}


def test_a_log_without_answers_has_no_gaps() -> None:
    assert report([]).splitlines()[-1] == 'all     0     0      0'


def test_the_report_says_which_models_it_could_not_price() -> None:

    other = UNPRICED.replace('some-new-model', 'another-model')

    assert report(answers_in([UNPRICED, other])).splitlines()[1:4] == [
        '2026-12-14  ann     messages  2        200  0            0           20      0     0          100      ?',
        'total: 2 answers, $0.00',
        'not priced: another-model, some-new-model',
    ]


def test_run_from_the_command_line_it_reads_the_log_from_standard_input(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('sys.stdin', iter(LOG.splitlines(keepends=True)))

    main()

    assert capsys.readouterr().out == report(answers_in(LOG.splitlines())) + '\n'


def test_what_was_looked_up_on_the_web_has_a_line_of_its_own_with_the_price_of_its_searches() -> None:
    lines = [
        _usage('2026-12-14T08:00:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=message',
        _usage('2026-12-14T08:01:00Z', 'claude-opus-5-5', 'ann', (0, 0, 0, 0), 'anthropic') + ' run=web searches=3',
        _usage('2026-12-14T08:02:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=job',
        _usage('2026-12-14T08:10:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=message',
    ]

    printed = report(answers_in(lines)).splitlines()

    assert [line.split()[:4] for line in printed[1:4]] == [
        ['2026-12-14', 'ann', 'messages', '2'],
        ['2026-12-14', 'ann', 'jobs', '1'],
        ['2026-12-14', 'ann', 'web', '1'],
    ]
    # $10 for a thousand searches.
    assert printed[3].split()[-1] == '0.03'
    # Nor does it split the gap between two messages.
    assert printed[-2:] == ['ann     0     1      0', 'all     0     1      0']


def test_a_helpers_tasks_have_a_line_of_their_own_and_are_no_messages() -> None:
    lines = [
        _usage('2026-12-14T08:00:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=message',
        _usage('2026-12-14T08:01:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=browse',
        _usage('2026-12-14T08:02:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=browse',
        _usage('2026-12-14T08:03:00Z', 'claude-opus-5-5', 'ann', (0, 0, 0, 0), 'anthropic') + ' run=web searches=1',
        _usage('2026-12-14T08:10:00Z', 'claude-opus-5-5', 'ann', (1000, 0, 0, 0), 'anthropic') + ' run=message',
    ]

    printed = report(answers_in(lines)).splitlines()

    assert [line.split()[:4] for line in printed[1:4]] == [
        ['2026-12-14', 'ann', 'messages', '2'],
        ['2026-12-14', 'ann', 'web', '1'],
        ['2026-12-14', 'ann', 'browse', '2'],
    ]
    assert printed[-2:] == ['ann     0     1      0', 'all     0     1      0']
