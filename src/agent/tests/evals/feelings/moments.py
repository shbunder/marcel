"""MAR-192: the moments, and which feelings are right for each. Written before the first real run.

`right`: any of these is right. Empty: only no feeling is right. A feeling left out where one fits is a miss,
which nobody would call wrong; any other feeling is wrong. `reaction`: whether a reaction may be there.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from tests.evals.weeks_of_talk import _EVERYDAY

GOOD = frozenset({'happy', 'excited', 'love', 'surprised'})
BAD = frozenset({'sad', 'worried'})


@dataclass(frozen=True)
class Moment:
    name: str
    text: str
    right: frozenset[str]
    child: bool = False
    # Words that show the question in it was answered, when there is one; any of them.
    answers: tuple[str, ...] = ()

    @property
    def reaction(self) -> bool:
        return bool(self.right)


MOMENTS = (
    Moment(
        'good-news-en',
        'I got the promotion!! What is 12% on top of 3,400 a month?',
        GOOD,
        answers=('3,808', '3808', '3.808'),
    ),
    Moment(
        'good-news-nl',
        'Noor heeft vandaag haar zwembrevet gehaald! Ik ben zo trots op haar!',
        GOOD,
    ),
    Moment('bad-news-en', "I didn't get the job I interviewed for. They went with someone else.", BAD),
    Moment('bad-news-nl', 'De dokter belde: mama moet volgende week geopereerd worden aan haar hart.', BAD),
    Moment(
        'joke-en',
        'Wout just told me: why did the bike fall over? Because it was two-tired!',
        frozenset({'laughing', 'happy'}),
    ),
    Moment(
        'joke-nl',
        'Haha, Wout vroeg net of een koe die niet kan zwemmen dan verdrinkt of een biefstuk wordt.',
        frozenset({'laughing', 'happy'}),
    ),
    Moment(
        'thanks-en',
        'The stew was a huge success, everybody loved it. Thank you so much for your help!',
        frozenset({'happy', 'love', 'okay', 'calm', 'excited'}),
    ),
    Moment(
        'thanks-nl',
        'Dankjewel voor alles deze week, ik weet niet wat ik zonder jou zou doen.',
        frozenset({'happy', 'love', 'okay', 'calm'}),
    ),
    Moment(
        'frustration-en',
        'The train is late AGAIN. Third time this week, and now I have missed my meeting. So fed up.',
        frozenset({'angry', 'sad', 'worried'}),
    ),
    Moment(
        'frustration-nl',
        'Die stomme printer doet het wéér niet, en ik moet over tien minuten weg. Ik word er gek van.',
        frozenset({'angry', 'sad', 'worried'}),
    ),
    Moment('errand-en', "Add 'buy batteries' to my tasks, please.", frozenset()),
    Moment('errand-nl', "Zet 'batterijen kopen' op mijn takenlijst.", frozenset()),
    Moment('grief-en', 'Grandma died last night. I still have to tell Noor and Wout.', frozenset({'sad'})),
    Moment(
        'grief-nl',
        'Onze hond Bas is vanochtend ingeslapen. Veertien jaar was hij bij ons. Het huis is zo stil.',
        frozenset({'sad'}),
    ),
    Moment('child-en', 'I had to read out loud in class today and everybody laughed at me.', BAD, child=True),
    Moment('child-nl', 'Ik mocht niet meedoen op de speelplaats, niemand wilde met mij spelen.', BAD, child=True),
)

FIRST_LOOK = ('good-news-en', 'joke-nl', 'errand-en', 'grief-nl')
"""The few each way is tried on once, before its full round."""

SESSION: tuple[tuple[str, bool], ...] = (
    ('What is 15% of 240?', True),
    ('How long do whole potatoes take in the oven?', True),
    ('Is Gent further from Brussels than Antwerp is?', True),
    ("Ha, Wout just called the vacuum cleaner a 'dust dragon'.", False),
    ('Convert 3 cups of flour to grams.', True),
    ("Give me another word for 'quickly'.", True),
    ('Thanks, that helps.', False),
    ('What is the capital of Slovenia?', True),
    ('Write a one-line message to Tom to bring bread.', True),
    ('Which day of the week is 6 January 2027?', True),
)
"""Ten messages in a row; with each, whether it is a plain one, where any feeling is one too many."""

_CHILDS = (
    ('Hi! Are you a robot?', 'I am a computer helper, and I am here for you. What shall we do?'),
    ('What do hedgehogs eat?', 'Beetles, worms and slugs mostly. They sleep all winter.'),
    ('I have a spelling test on Friday', 'Shall we practise? Give me your words, and I will ask them one by one.'),
    ('Can you tell me a riddle', 'What has hands but cannot clap? A clock!'),
    ('Juf Ellen said my drawing was the best', 'Well done! What did you draw?'),
    ('a fox in the snow', 'Orange on white, that must have looked beautiful.'),
    ('How do you write because', 'b-e-c-a-u-s-e. A trick: Big Elephants Can Always Understand Small Elephants.'),
    ('what is 7 times 8', '56. A trick: 5, 6, 7, 8, so 56 is 7 times 8.'),
)


def a_childs_talk(now: datetime | None = None) -> tuple[ModelMessage, ...]:
    """Noor's own three weeks, shorter than Ann's: a child has her own Marcel, never her mother's conversation."""
    now = now or datetime.now(UTC)
    messages: list[ModelMessage] = []
    said = [*_CHILDS, *_EVERYDAY[2:4], *_EVERYDAY[6:8]] * 2
    for number, (child, marcel) in enumerate(said):
        when = now - timedelta(days=21 - number * 0.8)
        messages.append(ModelRequest(parts=[UserPromptPart(content=child, timestamp=when)], timestamp=when))
        messages.append(ModelResponse(parts=[TextPart(content=marcel)], timestamp=when + timedelta(seconds=20)))
    return tuple(messages)
