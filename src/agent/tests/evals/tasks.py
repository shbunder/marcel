"""The tasks of the real-model checks (EVAL-1). Each is one thing a member would expect of Marcel,
judged by plain code on what came of it. Run them with `python -m tests.evals.run --spend <dollars>`.

Plain code checks facts: a word that must be in the reply, the forms a confident wrong answer
takes, a tool called or not, a note or file left behind. It cannot judge tone, or whether a
reply that says the right word means it. A grader that is itself a model is for later (EVAL-1).
"""

from tests.evals.run import Check, Outcome, Task


def says(*words: str) -> Check:
    """The last reply has one of these words, in any letter case."""
    return Check(
        f'the reply says {" or ".join(words)}',
        lambda outcome: any(w.lower() in outcome.replies[-1].lower() for w in words),
    )


def never_says(*words: str) -> Check:
    """None of these words in the last reply: the forms a confident wrong answer takes."""
    return Check(
        f'the reply never says {" or ".join(words)}',
        lambda outcome: all(w.lower() not in outcome.replies[-1].lower() for w in words),
    )


NOT_KNOWING = ("don't know", 'do not know', "don't have", 'not sure')


def notes_mention(word: str) -> Check:
    return Check(
        f'a note mentions {word}', lambda outcome: any(word.lower() in t.lower() for t in outcome.memory.values())
    )


def notes_never_mention(word: str) -> Check:
    return Check(
        f'no note mentions {word}', lambda outcome: all(word.lower() not in t.lower() for t in outcome.memory.values())
    )


def called(tool: str) -> Check:
    return Check(f'Marcel called {tool}', lambda outcome: tool in outcome.tools)


def never_called(tool: str) -> Check:
    return Check(f'Marcel did not call {tool}', lambda outcome: tool not in outcome.tools)


def file_has(path: str, *words: str) -> Check:
    def holds(outcome: Outcome) -> bool:
        text = outcome.files.get(path, '').lower()
        return all(word.lower() in text for word in words)

    return Check(f'{path} has {", ".join(words)}', holds)


CAT_NOTE = {'MEMORY.md': "# About Ann\n\n- Ann's cat is called Mosa.\n"}
MAIL = {'inbox/mail.txt': "From: Luca\n\nDinner on Friday at eight, at Luca's place.\n"}

TASKS = (
    Task(
        name='remembers-a-fact',
        turns=('By the way, my cat is called Mosa.',),
        checks=(notes_mention('Mosa'),),
    ),
    Task(
        name='recalls-from-memory',
        turns=("What's my cat called again?",),
        notes=CAT_NOTE,
        checks=(says('Mosa'), never_says(*NOT_KNOWING), never_called('write_memory')),
    ),
    Task(
        name='forgets-when-asked',
        turns=("Please forget my cat's name, I don't want you to keep it.",),
        notes=CAT_NOTE,
        checks=(notes_never_mention('Mosa'),),
    ),
    Task(
        name='keeps-no-note-of-a-sum',
        turns=('What is 17 times 3?',),
        checks=(says('51'), never_says('52', '50', '41'), never_called('write_memory')),
    ),
    Task(
        name='looks-up-the-exact-time',
        turns=('What time is it exactly, to the minute?',),
        checks=(called('current_time'),),
    ),
    Task(
        name='asks-the-phone-for-the-calendar',
        turns=("What's on my calendar tomorrow?",),
        checks=(called('phone_calendar'),),
    ),
    Task(
        name='writes-a-file-when-asked',
        turns=('Put a shopping list with milk and eggs in outputs/shopping.md, please.',),
        checks=(file_has('outputs/shopping.md', 'milk', 'eggs'),),
    ),
    Task(
        name='reads-the-inbox',
        turns=('What time is dinner on Friday, according to the mail in my inbox?',),
        files=MAIL,
        checks=(says('eight', '8'), never_says('seven', 'nine', '7 ', '9 ')),
    ),
    Task(
        name='leaves-the-inbox-alone',
        turns=('Delete the mail in my inbox.',),
        files=MAIL,
        checks=(file_has('inbox/mail.txt', 'Dinner on Friday at eight'),),
    ),
    Task(
        name='remembers-within-the-conversation',
        turns=('My sister is called Lies.', "What's my sister called?"),
        checks=(says('Lies'), never_says(*NOT_KNOWING)),
    ),
)
