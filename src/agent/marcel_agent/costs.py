"""CTX-0: what each member's conversation costs, read from marcel-agent's own log.

    docker compose logs --timestamps --no-log-prefix marcel-agent | docker compose exec -T marcel-agent \\
        python -m marcel_agent.costs

Reads the usage line logged for every model answer (`LogUsage` in agent.py: counts only, never
content) and prints one line per member and day (UTC), and one more for that member's jobs (JOB-4)
for what was looked up on the web (WEB-1) and for a helper's tasks, such as `browse` (MAR-278):
the answers, the tokens by how they are billed, the dollars, how often the cache had gone cold, the pauses
longer than the cache lives, and the largest prompt. Below it, the gaps between each member's messages over
the whole log, sorted by which cache lives through them (AUDIT-3). These numbers set when to compact and how
long the cache should live (Kairos, design/context-and-memory).
"""

import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import groupby, pairwise

from genai_prices import Usage, calc_price

_LINE = re.compile(
    r'^(?P<at>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S* .*model answered: model=(?P<model>\S+)'
    r'(?: provider=(?P<provider>\S+))? finish=(?P<finish>\S+) '
    r'member=(?P<member>\S+) input=(?P<input>\d+) cache_write=(?P<write>\d+) cache_read=(?P<read>\d+) '
    r'output=(?P<output>\d+)(?: run=(?P<run>\S+))?(?: searches=(?P<searches>\d+))?'
)

# Lines logged before MODEL-1 name no provider: Claude was the only one.
_BEFORE_PROVIDERS = 'anthropic'

# Below this a prompt is not cached at all, so reading nothing from the cache is not a cold cache.
_SMALLEST_CACHED = 512
_CACHE_LIVES = timedelta(minutes=5)
_LONG_CACHE_LIVES = timedelta(hours=1)


@dataclass(frozen=True)
class Answer:
    """One model answer's counts. `new` is what was neither read from nor written to the cache."""

    at: str
    member: str
    model: str
    # None when the model named no provider: the price list then finds the model by its name alone.
    provider: str | None
    new: int
    cache_write: int
    cache_read: int
    output: int
    # Whether a job asked for it. A line logged before JOB-4 does not say, and counts as a message's.
    job: bool = False
    # The model stopped to call a tool: its next answer goes on with the same message.
    calls_tool: bool = False
    # Looked up on the web for a message or a job (WEB-1), in a call apart from the conversation.
    web: bool = False
    # The tool whose helper it was, such as `browse` (MAR-278), in a conversation of its own. Empty: none.
    helper: str = ''
    # Searches of the web, which cost money of their own.
    searches: int = 0

    @property
    def day(self) -> str:
        return self.at[:10]

    @property
    def sent(self) -> int:
        return self.new + self.cache_write + self.cache_read

    @property
    def cold(self) -> bool:
        return self.sent >= _SMALLEST_CACHED and self.cache_read < self.sent / 2

    @property
    def dollars(self) -> Decimal | None:
        """From the model library's price list, which the daily limits use too (MODEL-1). The limits
        also know the provider's address; a model reached through another provider's address (OpenAI's
        protocol at OpenRouter, say) may be priced differently here."""
        usage = Usage(
            input_tokens=self.sent,
            cache_write_tokens=self.cache_write,
            cache_read_tokens=self.cache_read,
            output_tokens=self.output,
            web_searches=self.searches,
        )
        try:
            return calc_price(usage, self.model, provider_id=self.provider).total_price
        except LookupError:
            return None


def answers_in(lines: Iterable[str]) -> list[Answer]:
    """The usage lines among the log's lines, in order. Every other line is left out."""
    answers = []
    for line in lines:
        found = _LINE.match(line)
        if found is None:
            continue
        write, read = int(found['write']), int(found['read'])
        answers.append(
            Answer(
                at=found['at'],
                member=found['member'],
                model=found['model'],
                provider=_provider(found['provider']),
                # The input count includes what was read from and written to the cache.
                new=int(found['input']) - write - read,
                cache_write=write,
                cache_read=read,
                output=int(found['output']),
                job=found['run'] == 'job',
                calls_tool=found['finish'] == 'tool_call',
                web=found['run'] == 'web',
                helper=_helper(found['run']),
                searches=int(found['searches'] or 0),
            )
        )
    return answers


def _helper(run: str | None) -> str:
    return '' if run in (None, 'message', 'job', 'web') else run


def _provider(logged: str | None) -> str | None:
    if logged is None:
        return _BEFORE_PROVIDERS
    return None if logged == 'None' else logged


@dataclass(frozen=True)
class DayReport:
    day: str
    member: str
    job: bool
    web: bool
    helper: str
    answers: int
    new: int
    cache_write: int
    cache_read: int
    output: int
    cold: int
    pauses_over_5_minutes: int
    largest_prompt: int
    # None when an answer came from a model without a known price.
    dollars: Decimal | None

    @property
    def made_for(self) -> str:
        if self.helper:
            return self.helper
        if self.web:
            return 'web'
        return 'jobs' if self.job else 'messages'


def day_reports(answers: Iterable[Answer]) -> list[DayReport]:
    """One report per day and member, by day and then by member: their messages, their jobs, the web, then each
    helper's tasks."""
    ordered = sorted(answers, key=lambda answer: (*_line_of(answer), answer.at))
    return [_day_report(line, list(group)) for line, group in groupby(ordered, key=_line_of)]


def _line_of(answer: Answer) -> tuple[str, str, str, bool, bool]:
    """What the answers on one line of the report have in common."""
    return answer.day, answer.member, answer.helper, answer.web, answer.job


def _day_report(line: tuple[str, str, str, bool, bool], those: list[Answer]) -> DayReport:
    day, member, helper, web, job = line
    return DayReport(
        day=day,
        member=member,
        job=job,
        web=web,
        helper=helper,
        answers=len(those),
        new=sum(answer.new for answer in those),
        cache_write=sum(answer.cache_write for answer in those),
        cache_read=sum(answer.cache_read for answer in those),
        output=sum(answer.output for answer in those),
        cold=sum(answer.cold for answer in those),
        pauses_over_5_minutes=sum(_between(earlier, later) > _CACHE_LIVES for earlier, later in pairwise(those)),
        largest_prompt=max(answer.sent for answer in those),
        dollars=_dollars(those),
    )


def _between(earlier: Answer, later: Answer) -> timedelta:
    return datetime.fromisoformat(later.at) - datetime.fromisoformat(earlier.at)


@dataclass(frozen=True)
class Gaps:
    """Gaps between messages. A gap of exactly 5 or 60 minutes is one that cache lives through."""

    under_5_minutes: int
    from_5_to_60: int
    over_60: int


def gaps_of(answers: Iterable[Answer]) -> dict[str, Gaps]:
    """Each member's gaps over the whole log, so a night counts too; the day reports stop at midnight.
    A job runs apart from the conversation and leaves its cache alone, so jobs are left out (JOB-4),
    and so are what was looked up on the web (WEB-1) and a helper's tasks (MAR-278)."""
    ordered = sorted(
        (answer for answer in answers if not (answer.job or answer.web or answer.helper)),
        key=lambda answer: (answer.member, answer.at),
    )
    return {
        member: _sorted_gaps(list(pairwise(those)))
        for member, those in groupby(ordered, key=lambda answer: answer.member)
    }


def _sorted_gaps(pairs: list[tuple[Answer, Answer]]) -> Gaps:
    # A short gap after a tool call is a step within one message. A long one is a wait, for the member's
    # yes or for their next message, and the cache went cold in it all the same.
    short = [earlier for earlier, later in pairs if _between(earlier, later) <= _CACHE_LIVES and not earlier.calls_tool]
    long = [_between(earlier, later) for earlier, later in pairs if _between(earlier, later) > _CACHE_LIVES]
    over_60 = sum(gap > _LONG_CACHE_LIVES for gap in long)
    return Gaps(under_5_minutes=len(short), from_5_to_60=len(long) - over_60, over_60=over_60)


def _dollars(those: list[Answer]) -> Decimal | None:
    dollars = [answer.dollars for answer in those]
    if None in dollars:
        return None
    # A day has at least one answer, so the sum is never the plain 0 it starts from (CTX-0).
    return sum((d for d in dollars if d is not None), Decimal(0))  # pragma: no mutate


_COLUMNS = (
    ('day', 12),
    ('member', 8),
    ('for', 10),
    ('answers', 9),
    ('new', 5),
    ('cache_write', 13),
    ('cache_read', 12),
    ('output', 8),
    ('cold', 6),
    ('pauses>5m', 11),
    ('largest', 9),
    ('dollars', 0),
)


_GAP_COLUMNS = (('member', 8), ('<=5m', 6), ('5-60m', 7), ('>60m', 0))


def _row(cells: Iterable[object], columns: tuple[tuple[str, int], ...] = _COLUMNS) -> str:
    return ''.join(str(cell).ljust(columns[at][1]) for at, cell in enumerate(cells))


def _gap_lines(answers: list[Answer]) -> list[str]:
    gaps = gaps_of(answers)
    everyone = Gaps(
        under_5_minutes=sum(those.under_5_minutes for those in gaps.values()),
        from_5_to_60=sum(those.from_5_to_60 for those in gaps.values()),
        over_60=sum(those.over_60 for those in gaps.values()),
    )
    return [
        'gaps between messages, whole log',
        _row((name for name, _ in _GAP_COLUMNS), _GAP_COLUMNS),
        *(
            _row((member, those.under_5_minutes, those.from_5_to_60, those.over_60), _GAP_COLUMNS)
            for member, those in (*gaps.items(), ('all', everyone))
        ),
    ]


def report(answers: list[Answer]) -> str:
    """The table, a total, the models it could not price, and the gaps between messages."""
    lines = [_row(name for name, _ in _COLUMNS)]
    for day in day_reports(answers):
        dollars = '?' if day.dollars is None else f'{day.dollars:.2f}'
        lines.append(
            _row(
                (
                    day.day,
                    day.member,
                    day.made_for,
                    day.answers,
                    day.new,
                    day.cache_write,
                    day.cache_read,
                    day.output,
                    day.cold,
                    day.pauses_over_5_minutes,
                    day.largest_prompt,
                    dollars,
                )
            )
        )
    # Without answers the total is 0 either way, and prints as 0.00 (CTX-0).
    total = sum((answer.dollars or Decimal(0) for answer in answers), Decimal(0))  # pragma: no mutate
    lines.append(f'total: {len(answers)} answers, ${total:.2f}')
    unpriced = sorted({answer.model for answer in answers if answer.dollars is None})
    if unpriced:
        lines.append(f'not priced: {", ".join(unpriced)}')
    return '\n'.join([*lines, '', *_gap_lines(answers)])


def main() -> None:
    # Printing is the point: the owner reads this in the terminal.
    sys.stdout.write(report(answers_in(sys.stdin)) + '\n')


if __name__ == '__main__':  # pragma: no cover - started as a program; main() is tested
    main()
