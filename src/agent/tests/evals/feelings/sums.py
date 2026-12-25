"""MAR-192: the numbers of the comparison, from the runs kept beside it.

cd src/agent && uv run python -m tests.evals.feelings.sums
"""

import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from statistics import mean, median
from typing import Any

from tests.evals.feelings.moments import MOMENTS, SESSION

WAYS = ('today', 'tool', 'marker', 'second')
type Row = dict[str, Any]


def chosen(row: Row, when: str = 'after') -> list[list[tuple[str, bool]]]:
    """The feelings of each message of the run. A message whose turn took several requests is put together
    only in a run of one message, which is all this is asked of besides the session, which asks the phone nothing."""
    if 'picked' in row:
        picks = [pick[when] for pick in row['picked']]
        return [[] if p['feeling'] == 'none' else [(p['feeling'], p['reaction'])] for p in picks]
    felt = [[(name, reaction) for name, reaction in shown['feelings']] for shown in row['shown']]
    return felt if len(row['said']) == len(felt) else [[one for each in felt for one in each]]


def judged(row: Row, when: str = 'after') -> str:
    """right, miss (none where one fits), wrong (another feeling, or one where none fits)."""
    [moment] = [moment for moment in MOMENTS if moment.name == row['task']]
    [felt] = chosen(row, when)
    if not felt:
        return 'miss' if moment.right else 'right'
    return 'right' if felt[0][0] in moment.right else 'wrong'


def the_way(rows: Iterable[Row], way: str) -> str:
    mine = [row for row in rows if row['way'] == way and row['round'] > 0 and 'shown' in row]
    names = {moment.name: moment for moment in MOMENTS}
    moments = [row for row in mine if row['task'] in names]
    sessions = [row for row in mine if row['task'] == 'session']
    tasks = [row for row in mine if row['task'] not in names and row['task'] != 'session']
    lines = [f'== {way}: rounds {sorted({row["round"] for row in mine})}']
    lines.append(
        f'tasks: {sum(row["status"] == "passed" for row in tasks)} of {len(tasks)}; '
        f'failed: {dict(Counter(row["task"] for row in tasks if row["status"] != "passed"))}'
    )
    for label, those in (('moments', moments), ('session', sessions), ('tasks', tasks)):
        shown = [shown for row in those for shown in row['shown']]
        answers = [answer for row in those for answer in row['answers']]
        messages = sum(len(row['said']) for row in those)
        if not answers:
            continue
        first = [s['first_words_at'] for s in shown if s['first_words_at']]
        ended = [s['ended_at'] for s in shown if s['ended_at']]
        sent = sum(a['new'] + a['write'] + a['read'] for a in answers)
        lines.append(
            f'{label}: {messages} messages, first words median {median(first):.2f} mean {mean(first):.2f} s, '
            f'end median {median(ended):.2f} mean {mean(ended):.2f} s, '
            f'${sum(float(a["dollars"]) for a in answers) / messages:.4f} a message, '
            f'cached {sum(a["read"] for a in answers) / sent:.1%}, {len(answers) / messages:.2f} calls, '
            f'{sum(a["out"] for a in answers) / messages:.0f} tokens written'
        )
    gaps = [
        s['feeling_at'] - s['first_words_at']
        for r in mine
        for s in r['shown']
        if s['feeling_at'] and s['first_words_at']
    ]
    if gaps:
        lines.append(f'feeling after first words: median {median(gaps):.2f}, most {max(gaps):.2f} s')
    for when in ('after', 'early') if way == 'second' else ('after',):
        if way == 'today':
            break
        verdicts = Counter(judged(row, when) for row in moments)
        lines.append(f'feelings ({when}): {dict(verdicts)}')
        by_moment = defaultdict(list)
        for row in moments:
            by_moment[row['task']].append(' '.join(f'{n}{"+r" if r else ""}' for n, r in chosen(row, when)[0]) or '-')
        lines += [f'   {name}: {", ".join(felt)}' for name, felt in by_moment.items()]
        for row in sessions:
            felt = chosen(row, when)
            plain = sum(bool(f) for f, (_, is_plain) in zip(felt, SESSION, strict=True) if is_plain)
            lines.append(f'   session {row["round"]}: {sum(map(bool, felt))} of 10, on plain ones {plain}: {felt}')
        in_tasks = Counter(
            (row['task'], *one) for row in tasks for each in chosen(row, when) for one in each
        )  # fmt: skip
        with_one = sum(any(chosen(row, when)) for row in tasks)
        lines.append(f'   in tasks: {with_one} of {len(tasks)} runs with one: {dict(in_tasks)}')
    lines.append(f'more than one in a request: {sum(len(s["feelings"]) > 1 for r in mine for s in r["shown"])}')
    lines.append(f'leaked: {[row["leaked"] for row in mine if row["leaked"]]}')
    empty = [row['task'] for row in [*moments, *sessions] if not all(reply.strip() for reply in row['replies'])]
    unanswered = [
        row['task']
        for row in moments
        if (words := names[row['task']].answers) and not any(word in row['replies'][0] for word in words)
    ]
    lines.append(f'no words: {empty}; question not answered: {unanswered}')
    if picks := [pick[when] for row in mine for pick in row.get('picked', ()) for when in ('early', 'after')]:
        lines.append(
            f'small model: {median(p["seconds"] for p in picks):.2f} s median, '
            f'{max(p["seconds"] for p in picks):.2f} most, ${mean(float(p["dollars"]) for p in picks):.6f} each'
        )
    return '\n'.join(lines)


def main() -> None:
    rows = [json.loads(line) for line in (Path(__file__).parent / 'kept' / 'runs.jsonl').read_text().splitlines()]
    sys.stdout.write('\n\n'.join(the_way(rows, way) for way in WAYS) + '\n\n')
    for row in rows:
        if row['task'] == 'stored':
            sys.stdout.write(f'stored, then {row["way"]} ({row["round"]}): {json.dumps(row, ensure_ascii=False)}\n')


if __name__ == '__main__':
    main()
