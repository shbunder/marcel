"""CTX-0: what each member's conversation costs, read from marcel-agent's own log."""

from decimal import Decimal

import pytest

from marcel_agent.costs import Answer, answers_in, day_reports, main, report


def _usage(at: str, model: str, member: str, counts: tuple[int, int, int, int]) -> str:
    """One usage line, as `docker compose logs --timestamps --no-log-prefix marcel-agent` prints it."""
    sent, write, read, output = counts
    return (
        f'{at} INFO marcel_agent.agent: model answered: model={model} finish=stop member={member} '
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
        new=0,
        cache_write=20000,
        cache_read=0,
        output=500,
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


def test_a_model_without_a_known_price_is_counted_but_not_priced() -> None:

    [day] = day_reports(answers_in([UNPRICED]))

    assert day.dollars is None
    assert day.answers == 1


def test_the_report_is_one_line_per_member_and_day_and_a_total() -> None:
    printed = report(answers_in(LOG.splitlines()))

    assert printed.splitlines() == [
        'day         member  answers  new  cache_write  cache_read  output  cold  pauses>5m  largest  dollars',
        '2026-12-14  ann     3        0    43000        20000       900     2     1          22000    0.24',
        '2026-12-14  ben     1        1000 0            0           1000    1     0          1000     0.03',
        '2026-12-15  ann     1        10   0            0           10      0     0          10       0.00',
        'total: 5 answers, $0.27',
    ]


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


def test_the_report_says_which_models_it_could_not_price() -> None:

    other = UNPRICED.replace('some-new-model', 'another-model')

    assert report(answers_in([UNPRICED, other])).splitlines()[-3:] == [
        '2026-12-14  ann     2        200  0            0           20      0     0          100      ?',
        'total: 2 answers, $0.00',
        'not priced: another-model, some-new-model',
    ]


def test_run_from_the_command_line_it_reads_the_log_from_standard_input(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('sys.stdin', iter(LOG.splitlines(keepends=True)))

    main()

    assert capsys.readouterr().out.splitlines()[-1] == 'total: 5 answers, $0.27'
