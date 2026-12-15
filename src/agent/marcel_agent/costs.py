"""CTX-0: what each member's conversation costs, read from marcel-agent's own log.

    docker compose logs --timestamps --no-log-prefix marcel-agent | docker compose exec -T marcel-agent \\
        python -m marcel_agent.costs

Reads the usage line logged for every model answer (`LogUsage` in agent.py: counts only, never
content) and prints one line per member and day (UTC): the answers, the tokens by how they are
billed, the dollars, how often the cache had gone cold, the pauses longer than the cache lives,
and the largest prompt. These numbers set when to compact and how long the cache should live
(`project/design/context-and-memory.md`).
"""

import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import groupby, pairwise

_LINE = re.compile(
    r'^(?P<at>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S* .*model answered: model=(?P<model>\S+) finish=\S+ '
    r'member=(?P<member>\S+) input=(?P<input>\d+) cache_write=(?P<write>\d+) cache_read=(?P<read>\d+) '
    r'output=(?P<output>\d+)'
)

_MILLION = Decimal(1_000_000)

# Dollars per million tokens: new, written to the 5-minute cache, read from the cache, written as answer.
_PRICES: dict[str, tuple[Decimal, Decimal, Decimal, Decimal]] = {
    'claude-opus-5-5': (Decimal(4), Decimal(5), Decimal('0.20'), Decimal(20)),
    'claude-opus-4-8': (Decimal(5), Decimal('6.25'), Decimal('0.50'), Decimal(25)),
    'claude-sonnet-5-5': (Decimal(2), Decimal('2.50'), Decimal('0.10'), Decimal(10)),
}

# Below this a prompt is not cached at all, so reading nothing from the cache is not a cold cache.
_SMALLEST_CACHED = 512
_CACHE_LIVES = timedelta(minutes=5)


@dataclass(frozen=True)
class Answer:
    """One model answer's counts. `new` is what was neither read from nor written to the cache."""

    at: str
    member: str
    model: str
    new: int
    cache_write: int
    cache_read: int
    output: int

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
        price = _PRICES.get(self.model.removeprefix('anthropic:'))
        if price is None:
            return None
        new, write, read, output = price
        return (self.new * new + self.cache_write * write + self.cache_read * read + self.output * output) / _MILLION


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
                # The input count includes what was read from and written to the cache.
                new=int(found['input']) - write - read,
                cache_write=write,
                cache_read=read,
                output=int(found['output']),
            )
        )
    return answers


@dataclass(frozen=True)
class DayReport:
    day: str
    member: str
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


def day_reports(answers: Iterable[Answer]) -> list[DayReport]:
    """One report per day and member, by day and then by member."""
    ordered = sorted(answers, key=lambda answer: (answer.day, answer.member, answer.at))
    return [
        _day_report(day, member, list(group))
        for (day, member), group in groupby(ordered, key=lambda answer: (answer.day, answer.member))
    ]


def _day_report(day: str, member: str, those: list[Answer]) -> DayReport:
    return DayReport(
        day=day,
        member=member,
        answers=len(those),
        new=sum(answer.new for answer in those),
        cache_write=sum(answer.cache_write for answer in those),
        cache_read=sum(answer.cache_read for answer in those),
        output=sum(answer.output for answer in those),
        cold=sum(answer.cold for answer in those),
        pauses_over_5_minutes=sum(
            datetime.fromisoformat(later.at) - datetime.fromisoformat(earlier.at) > _CACHE_LIVES
            for earlier, later in pairwise(those)
        ),
        largest_prompt=max(answer.sent for answer in those),
        dollars=_dollars(those),
    )


def _dollars(those: list[Answer]) -> Decimal | None:
    dollars = [answer.dollars for answer in those]
    if None in dollars:
        return None
    # A day has at least one answer, so the sum is never the plain 0 it starts from (CTX-0).
    return sum((d for d in dollars if d is not None), Decimal(0))  # pragma: no mutate


_COLUMNS = (
    ('day', 12),
    ('member', 8),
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


def _row(cells: Iterable[object]) -> str:
    return ''.join(str(cell).ljust(_COLUMNS[at][1]) for at, cell in enumerate(cells))


def report(answers: list[Answer]) -> str:
    """The table, a total, and the models it could not price."""
    lines = [_row(name for name, _ in _COLUMNS)]
    for day in day_reports(answers):
        dollars = '?' if day.dollars is None else f'{day.dollars:.2f}'
        lines.append(
            _row(
                (
                    day.day,
                    day.member,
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
    return '\n'.join(lines)


def main() -> None:
    # Printing is the point: the owner reads this in the terminal.
    sys.stdout.write(report(answers_in(sys.stdin)) + '\n')


if __name__ == '__main__':  # pragma: no cover - started as a program; main() is tested
    main()
