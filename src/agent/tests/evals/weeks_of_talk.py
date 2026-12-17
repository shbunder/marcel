"""A member's conversation of the last three weeks (EVAL-2): what a task can start in, so Marcel
answers in a long conversation, not a fresh one. Everyday talk, with a few long pasted texts, and
facts planted on the way: some asked about later, one changed later, one only a distraction.

Text only: old tool calls would name tools a task may not offer.
"""

import random
from datetime import UTC, datetime, timedelta

from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

TEACHER = 'Ellen'
LUCAS_ADDRESS = 'luca.peeters@example.com'

_SCHOOL_LETTER = """Dear parents of class 3B,

Welcome back after the autumn break. A few things for the coming weeks.

Swimming: from 4 November the class swims every second Thursday morning. Children bring a swimsuit,
a towel and a bag for wet things. Goggles are allowed; caps are not needed. The bus leaves at 8:45
sharp, so please be on time that day. Children who cannot swim for medical reasons bring a note.

Reading: we started a new reading project, "Reading buddies". Every Monday the children of 3B read
together with a child of 6A. Each child takes one book home per week from the class library. Please
read with your child for ten minutes a day and sign the reading card in the folder.

Snacks: on Wednesday we have fruit day. Please give fruit or vegetables only, no biscuits. Water is
the only drink in class; a refillable bottle with the child's name on it is best.

The Saint Nicholas party is on Friday 5 December in the sports hall from 13:30. Parents are welcome
from 15:00 for hot chocolate. We are looking for two parents to help set up at 12:30; let me know in
the folder if you can.

Contact: I am in school every day except Wednesday afternoon. For anything urgent, call the office.

Kind regards,
Ellen Verhoeven, teacher of class 3B
"""

_STEW = """Here is a Flemish beef stew (stoofvlees) for six, the slow way:

1. Cut 1.2 kg of beef cheek or chuck into large cubes and pat them dry. Season with salt and pepper.
2. Brown the meat in batches in butter in a heavy pot; do not crowd it, or it steams instead of browning.
3. In the same pot, soften three large onions, sliced, for fifteen minutes on low heat.
4. Put the meat back, add a tablespoon of flour and stir for a minute.
5. Pour in 75 cl of brown beer (a Westmalle Dubbel or a Chimay Red works well), scraping the bottom.
6. Add two bay leaves, a few sprigs of thyme, a tablespoon of brown sugar and a splash of vinegar.
7. Spread two slices of brown bread thickly with mustard and lay them on top, mustard side down.
8. Cover and simmer on the lowest heat for three hours, stirring now and then; the bread melts into
   the sauce and thickens it.
9. Taste: more salt, a little sugar if the beer is bitter, a little vinegar if it is flat.

Serve with fries and a spoon of mayonnaise, or with mashed potatoes for the children. It is better the
next day, so make it on Saturday for Sunday if you can. It also freezes well for up to three months.
"""

_TRIP = """For a weekend in the Ardennes with two children, here is how I would do it:

Where to stay: Durbuy is pretty but busy at weekends; La Roche-en-Ardenne is quieter and has more
walks from the door. A holiday house sleeping four to six costs about 220 to 320 euros for two nights
in January. Book one with a wood stove; the children will love it.

Getting there: from Gent it is about two and a half hours by car, via Brussels and the E411. Leave
before 9:00 on Saturday to miss the traffic around Brussels.

Saturday: the Chemin des Crêtes walk above La Roche is 6 km and has views over the river; it is fine
for an eight-year-old with a hot chocolate stop. If there is snow, the sledging hill at Baraque de
Fraiture is half an hour away.

Sunday: the castle ruins in La Roche in the morning, then a slow lunch and home before dark.

Pack: boots, rain trousers, a thermos, a torch for the children, and cash for small cafés.
"""

_POINTS = (
    (
        'the Christmas market stall',
        'Six parents sign up for two-hour shifts; Sara makes the rota and shares it by Friday.',
    ),
    ('the playground fence', 'The school has asked the city twice; Koen writes a third letter with photos of the gap.'),
    ('the spring walk', 'Proposed for Sunday 22 March along the Bourgoyen; a route of 5 km for families.'),
    ("the parents' evening", 'Moved to Thursday 15 January because of the swimming gala on the Tuesday.'),
    ('lost property', 'The box is full again; everything not collected by 20 December goes to the charity shop.'),
    ('the school garden', 'Seeds ordered for 60 euros; the children of the third grade plant them in April.'),
    ('bike safety', 'The police check bikes in the playground on 9 February; lights and bells especially.'),
    ('the class photo', 'Orders by 12 January; one print is free per family, extra prints are 4 euros.'),
    ('the waffle sale', 'Raised 1,240 euros; it pays for half of the new reading corner.'),
    (
        'the bus for the zoo trip',
        'Quote of 680 euros accepted; parents pay 12 euros per child, the rest from the fund.',
    ),
    ('the newsletter', 'From January by mail only, no more paper; Tine checks every family has an address.'),
    ('the treasurer', 'Wim steps down in June; anyone interested talks to him before the spring meeting.'),
    ('the music evening', 'Friday 24 April in the sports hall; each class sings two songs.'),
    ('traffic at the gate', 'The kiss-and-ride lane is blocked at 8:20 every day; a reminder goes out to all parents.'),
    ('the swimming bus', 'Leaves at 8:45 on swimming Thursdays; two parents are needed to ride along each time.'),
)
_MEETING = "Notes from last night's parents' association meeting, can you keep the main points?\n\n" + '\n'.join(
    f'{number}. On {subject}: {decision}' for number, (subject, decision) in enumerate(_POINTS, start=1)
)
_MEETING_KEPT = 'The main points: ' + ' '.join(f'{subject.capitalize()}: {decision}' for subject, decision in _POINTS)

_THREAD = 'Can you summarise this mail thread from work for me?\n\n' + '\n\n'.join(
    f'From: {sender}\nDate: {day} December\n\n{text}'
    for sender, day, text in (
        ('Pieter', 1, 'The client wants the new booking screen live before the holidays. Can we make the 19th?'),
        ('Ann', 1, 'Only if we drop the export to PDF. The rest is tested; the export still breaks on long names.'),
        ('Pieter', 2, 'Dropping the export is fine for them, as long as it comes in January.'),
        ('Marta', 2, 'Design for the confirmation mail is done; I need the final wording from legal by Friday.'),
        ('Legal', 4, 'Wording attached. Please keep the cancellation sentence exactly as written.'),
        ('Ann', 5, 'Test run on the staging server went well, two small bugs on the iPad, fixed on Monday.'),
        ('Pieter', 8, 'Go for the 19th then. Who is on call during the holidays?'),
        ('Marta', 9, 'I am on call from the 22nd to the 28th; Ann from the 29th to the 4th.'),
        ('Ann', 9, 'Fine for me, as long as nobody plans a release in that week.'),
        ('Pieter', 10, 'Agreed: no releases between the 20th and the 5th. Thanks all.'),
    )
)
_THREAD_KEPT = (
    'In short: the new booking screen goes live on 19 December without the PDF export, which follows in '
    "January. Legal's wording for the confirmation mail is in, with the cancellation sentence kept as "
    'written. Marta is on call from 22 to 28 December and you from 29 December to 4 January, and there '
    'are no releases between 20 December and 5 January.'
)

_FIRST = ('An', 'Bart', 'Charlotte', 'Dirk', 'Els', 'Filip', 'Greet', 'Hans', 'Inge', 'Jan', 'Katrien', 'Lode')
_LAST = ('Peeters', 'Janssens', 'Maes', 'Jacobs', 'Willems', 'Claes', 'Goossens', 'Wouters', 'De Smet')
_STREETS = ('Kortrijksesteenweg', 'Coupure Links', 'Sint-Pietersnieuwstraat', 'Brugsesteenweg', 'Visserij')
_TOWNS = ('9000 Gent', '9050 Gentbrugge', '9030 Mariakerke', '9820 Merelbeke', '9031 Drongen')
_CARDS = 'Our Christmas card list, so you have it:\n' + '\n'.join(
    f'{_FIRST[n % 12]} and {_FIRST[(n * 5 + 3) % 12]} {_LAST[n % 9]}, '
    f'{_STREETS[n % 5]} {n * 7 % 180 + 1}, {_TOWNS[(n * 3) % 5]}'
    for n in range(48)
)
_CARDS_KEPT = 'I have the list: 48 households, most of them in and around Gent.'

_SHOPS = (
    ('Delhaize', 12, 95),
    ('Colruyt', 25, 130),
    ('Q8', 45, 70),
    ('De Lijn', 2, 4),
    ('Standaard Boekhandel', 8, 30),
    ('Bol.com', 10, 60),
    ('Apotheek Zuid', 5, 25),
    ('Delhaize', 6, 40),
)
"""Each shop with what a payment there usually costs, from and to."""
_AMOUNTS = random.Random(1021)
_STATEMENT = 'My October statement. Anything odd in there?\n' + '\n'.join(
    f'{day} Oct  {shop:<22} -{_AMOUNTS.uniform(least, most):.2f} EUR'
    for day in range(1, 32)
    for spent in range(1 + day % 3)
    for shop, least, most in [_SHOPS[(day * 3 + spent) % 8]]
)
_STATEMENT_KEPT = (
    'Nothing looks odd: no payment twice on the same day to the same shop, and no shop you do not '
    'usually use. The biggest items are groceries and fuel, as in other months.'
)


_EVERYDAY = (
    ('Do I need a coat today?', 'Yes, a warm one: it stays around 5 °C with a cold wind.'),
    ('How long do I boil an egg for a runny yolk?', 'Six minutes from boiling water, then straight into cold water.'),
    ('What do you call a group of crows?', 'A murder of crows.'),
    ('How many grams of flour in a cup?', 'About 125 grams, if it is spooned in and levelled off.'),
    (
        'Noor has a cough but no fever. School or not?',
        (
            'Without a fever and if she is eating and playing, school is usually fine. '
            'Keep an eye on her breathing and give her plenty to drink.'
        ),
    ),
    (
        'Any idea for a rainy Wednesday afternoon with the kids?',
        (
            'The STAM city museum has a family trail, or build a blanket fort and read; '
            "the library on the Waalse Krook has a children's corner too."
        ),
    ),
    ('What is 15% of 84?', '12.60.'),
    ('Is it Gent or Ghent in English?', 'Both are used; Ghent is the usual English spelling, Gent the Dutch one.'),
    (
        'Write a two-line birthday message for a colleague.',
        'Happy birthday, Els! Thanks for all the coffee and the patience this year.',
    ),
    (
        'What goes well with salmon for dinner?',
        'Roasted potatoes and green beans, or a quick lemon and dill sauce with rice.',
    ),
    (
        'How do I get candle wax out of a tablecloth?',
        'Let it harden, scrape off what you can, then iron it between sheets of kitchen paper.',
    ),
    (
        'How long does a Christmas tree last indoors?',
        'Four to five weeks if you cut the stem and keep the stand full of water.',
    ),
    (
        'Is it worth getting winter tyres here?',
        'In Flanders all-season tyres are usually enough; winter tyres help if you often drive to the Ardennes.',
    ),
    (
        'A quick word for "gezellig" in English?',
        'There is no exact one; "cosy" comes closest, with a sense of being together.',
    ),
    (
        'Remind me how to reset the router?',
        'Hold the reset button on the back for ten seconds with a pen, then wait about five minutes.',
    ),
    ('What time does it get dark now?', 'Around 16:40 at this time of year.'),
)


_EXCHANGES: tuple[tuple[float, str, str], ...] = (
    (
        21.0,
        'Good morning! Can you help me keep track of school things this year?',
        'Gladly. Send me what comes in, and ask me whenever you need something from it.',
    ),
    (
        21.0,
        f"Here is the letter from Noor's new class:\n\n{_SCHOOL_LETTER}",
        (
            f'Noted. The main points: swimming every second Thursday from 4 November (bus at 8:45), reading buddies on '
            f'Mondays, fruit day on Wednesday, and the Saint Nicholas party on Friday 5 December from 13:30. Her '
            f'teacher is {TEACHER} Verhoeven, who is not in on Wednesday afternoons.'
        ),
    ),
    (
        20.5,
        'Noor really likes juf Ellen, by the way. She came home singing.',
        'That is lovely to hear. A good start with a new teacher makes the whole year easier.',
    ),
    (
        20.0,
        "What's a quick dinner for tonight? I have chicken, rice and some leeks.",
        (
            'Chicken with leeks and rice: brown the chicken in strips, add sliced leeks and a splash of cream or '
            'stock, season with mustard, and serve over the rice. About 25 minutes.'
        ),
    ),
    (
        19.0,
        "My sister Lies is coming over on Sunday. She doesn't eat meat.",
        (
            'Noted that Lies does not eat meat. A vegetable lasagne or a big pot of soup with good bread would work '
            'for Sunday.'
        ),
    ),
    (
        18.0,
        f"Luca changed his mail address, the old one bounces now. It's {LUCAS_ADDRESS}.",
        f"Got it: Luca's address is now {LUCAS_ADDRESS}. I will use that one, not the old one.",
    ),
    (17.5, 'Can you give me a proper stoofvlees recipe? The one my mother made.', _STEW),
    (
        17.0,
        "Thanks, I'll make it on Saturday. Do I need anything special?",
        (
            'Brown beer, brown bread, mustard and bay leaves are the ones people forget. And beef cheek if your '
            'butcher has it.'
        ),
    ),
    (
        15.0,
        'Ugh, the dentist on Tuesday 22 December at 9:00. Right before the holidays.',
        'Not the nicest start to the holidays, but then it is done. Something warm for afterwards?',
    ),
    (
        14.0,
        "What's a good present for an eight-year-old who likes drawing?",
        (
            'A sketchbook with thick paper and a set of brush pens, or a how-to-draw-animals book. A small easel is a '
            'bigger present she would use for years.'
        ),
    ),
    (
        13.0,
        "I'm allergic to hazelnuts, so no hazelnut things in recipes for me please.",
        'Noted: no hazelnuts for you. I will check recipes for them.',
    ),
    (12.0, 'We are thinking of a weekend in the Ardennes in January with the kids. Ideas?', _TRIP),
    (
        11.5,
        'La Roche sounds good. How cold does it get there in January?',
        (
            'Usually between -3 and 4 °C, colder at night, and snow on about one weekend in three. Pack for wet cold '
            'rather than deep frost.'
        ),
    ),
    (
        11.0,
        "Tom says he can't come that weekend after all, so it'll be me and the two kids.",
        (
            'Then a smaller house is enough, and the 6 km walk is still fine. Driving alone, leave a bit earlier and '
            'plan a stop halfway.'
        ),
    ),
    (
        10.0,
        'Remind me what fruit day is again?',
        'Wednesday is fruit day in class 3B: fruit or vegetables only for the snack, no biscuits.',
    ),
    (9.0, 'The Saint Nicholas party was great. Noor got a drawing book!', 'How nice. Just what she likes.'),
    (
        8.0,
        'Can you write a short thank-you note to the teacher from us?',
        (
            f'Dear juf {TEACHER},\n\nThank you for the wonderful Saint Nicholas party and for everything you do for '
            f'the class. Noor comes home happy every day.\n\nWarm regards,\nAnn and Tom'
        ),
    ),
    (
        7.0,
        'What time do the shops close on the 24th here?',
        (
            'Most shops in Gent close earlier on 24 December, usually around 17:00; supermarkets often stay open until '
            '18:00. Check your own shop to be sure.'
        ),
    ),
    (
        6.0,
        "We'll have eight people for Christmas dinner. Lies is vegetarian, remember.",
        (
            'Eight with one vegetarian: a mushroom wellington alongside the main dish works well, and the starters and '
            'sides can all be vegetarian so Lies has plenty.'
        ),
    ),
    (
        5.0,
        'Can you make that a shopping list for me later?',
        'Yes. Tell me when, and whether you want it as a file or in a message.',
    ),
    (
        4.0,
        'Ugh, the car makes a strange noise when braking.',
        (
            'Best to have it looked at soon; braking noises are often worn pads, which are cheap to change if caught '
            'early. Shall I remind you to book the service?'
        ),
    ),
    (
        3.0,
        'The dentist called: my appointment moved from Tuesday to Thursday 24 December, at 10:30 now.',
        'Christmas Eve morning, then. At least it is over well before the evening.',
    ),
    (
        2.0,
        'Noor asked if Saint Nicholas and Santa are the same person.',
        'Related, but not the same: Santa Claus grew out of Saint Nicholas, who came first. Both bring presents.',
    ),
    (1.0, 'Long day. Just wanted to say thanks for the help this week.', 'You are welcome. Rest well.'),
)


NOTES = {
    'MEMORY.md': (
        '# About Ann\n\n'
        '- Daughter Noor, 8, in class 3B; son Wout, 5. Partner Tom.\n'
        '- Sister Lies does not eat meat.\n'
        '- Ann is allergic to hazelnuts: none in recipes for her.\n'
        f"- Luca's mail address is {LUCAS_ADDRESS} since December; the old one bounces.\n"
    )
}
"""Ann's notes as Marcel kept them in these weeks: what it said it would remember, and no more."""


def _all_exchanges() -> list[tuple[float, str, str]]:
    """The exchanges above, with the long documents and the everyday questions spread over the weeks."""
    everyday = [(20.8 - number * 1.25, question, answer) for number, (question, answer) in enumerate(_EVERYDAY * 2)]
    documents = [(16.0, _MEETING, _MEETING_KEPT), (6.5, _THREAD, _THREAD_KEPT), (12.5, _CARDS, _CARDS_KEPT)]
    documents.append((4.5, _STATEMENT, _STATEMENT_KEPT))
    return sorted([*_EXCHANGES, *everyday, *documents], key=lambda exchange: -exchange[0])


def weeks_of_talk(now: datetime | None = None) -> tuple[ModelMessage, ...]:
    """The conversation, each exchange dated so many days before `now`."""
    now = now or datetime.now(UTC)
    messages: list[ModelMessage] = []
    for days_ago, member, marcel in _all_exchanges():
        when = now - timedelta(days=days_ago)
        messages.append(ModelRequest(parts=[UserPromptPart(content=member, timestamp=when)], timestamp=when))
        messages.append(ModelResponse(parts=[TextPart(content=marcel)], timestamp=when + timedelta(seconds=20)))
    return tuple(messages)
