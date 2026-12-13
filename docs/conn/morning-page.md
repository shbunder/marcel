# The morning page

What all of it is for. At 06:30 Harry starts a Claude Code session on the NUC and hands it
the morning page's brief. The session asks Harry what today could contain, decides what
matters, writes a short intro, and asks for the page. Harry fetches the chosen articles, draws
the paper and puts it on the tablet before anybody is up.

The brief is the body of [`.harry/jobs/morning-page/JOB.md`](../.harry/jobs/morning-page/JOB.md).
The session runs through the `claude-code` connector, on the `opus` model, with Harry's tools
and nothing else. How that job is declared, and what reaches Slack when it cannot run, is in
[jobs.md](jobs.md#a-job-harry-runs-through-a-runner). Setting up its token is in
[operating.md](operating.md#running-a-brief-through-claude-code).

**Two calls, and the judgement happens between them.**

```
digest_list_candidates()        → the weather, the agenda, forty headlines
        … Claude chooses …
digest_build(intro, picks, more) → a PDF on the tablet
```

That gap is the product. Harry hands over forty headlines and takes back six, and which six —
and what to say about them, and which of them are the same story, and what subject each
belongs to — is decided in the Claude session, never in Harry's own code. Harry starts the
session and does not read the brief. See
[ADR-260927-de674b](https://github.com/shbunder/harry/blob/main/project/decisions/ADR-260927-de674b-harry-may-start-a-claude-code-session-to-run-a-job-s-brief-a.md).

## What the paper looks like

**One front sheet.** A masthead with the name you chose and today's date. A weather panel: an
icon for the day, the high in display type, the low and the chance of rain, when the sun rises
and sets, and five hours — 08:00, 12:00, 16:00, 20:00 and 23:00 — each with a temperature and
an icon of its own. The last one is there for the late evening. Claude's intro, set across two columns. Then the day's
timetable beside the six stories.

**The timetable is a real calendar.** A block is as tall as the time it takes and drawn in its
calendar's colour, with a legend naming only the calendars that have something on today.
Overlapping events get columns, and **the columns are local** — three meetings colliding at
09:00 do not make a lone 20:00 event one third of a column wide.

**The timetable reaches the foot of the page.** An hour is between 18 and 34 points tall,
whatever fills the column. A quiet day shows later hours rather than stopping short: one
meeting at half past nine gives a timetable running into the afternoon. A day with nothing
timed shows 07:00 to 21:00. A day too long to fit at 18 points an hour keeps its hours
readable, and the answer's `crowded` says the day column did not fit on the front sheet.

**The front page fits itself.** Six stories with long headlines and companions under them can
run deeper than the room the intro leaves, and the day column cannot split — on 2026-09-20 all
of it went to page two, under a front page that was two thirds white. So Harry measures the
six against that room and, if they do not fit, **shrinks the intro first — it is one paragraph
about the day — and then the index's type**, down to a 9.8pt intro and an 8.8pt index, and a
last resort of 8.2pt. On an ordinary morning nothing moves: 11.5pt and 10pt, as before. The
answer's `fits.front` says which was used, and `fits.news` against `fits.column` says by how
much it fitted. A page that fits at no setting still prints, and `crowded` says the day column
did not fit on the front sheet.

**"Other news →"** sits in the head of the news column, beside "In this page", and takes you
to the second sheet. On a day with no second sheet it is not there.

**A second sheet.** Everything else worth knowing, in three columns with rules between them,
in the paper's order: at home, abroad, AI and technology, culture, basketball, nearby, and
the one worth knowing. There are no section headings — each story carries its topic's mark
beside its source, so a subject with one story in it costs one story's room. The story opening
each run gets its picture, a larger headline and the first sentence of its summary; the rest
are headline and source.

**The second sheet fits itself.** How often a story gets a picture, and how tall, is tried
nine ways, from a picture every second story at 86 points to one every eighth at 44. Harry
keeps the setting with the fewest pages, then the one that fills its last page best — so a
day that fits one page gets one, and a heavy day gets two. The answer's `fits.sheet` says
which it chose. If a day ever needs three, the page still renders and `crowded` says so.

**Then a page per article**, in the paper's order. Source and subject as a
kicker, the headline, the picture, Claude's note set apart, and the text in two columns. At
the foot: the other pieces on the same story as full rows, and the ways out.

**Everything is tappable.** The tablet has no address bar, so every headline, thumbnail,
companion and way out is a link in the PDF. The arrows only ever mean travel — `←` is the
story before this one and `→` the one after. The front page and the second sheet are jumps,
so they carry no arrow at all.

**509.34 × 679.13 points**, the Paper Pro's exact page; at any other size the tablet rescales
it and the type goes soft. The left margin carries 24 points more than the others, because the
tablet's own edit bar sits over that strip.

## Setting it up

```bash
cat > .harry/tools/digest_build/.env.local <<'ENV'
NAME=The Bundervoet Daily
COLOURS=Shaun=yellow|Jan=green|Kids=pink|KBC Agenda=blue
FOLDER=🗞️ Daily
ENV
```

| Setting | What it is | Default |
|---|---|---|
| `NAME` | What the journal calls itself, on the masthead | `The Morning Page` |
| `COLOURS` | Which ink each calendar is drawn in. One of yellow, green, pink, blue, red, purple, grey | empty, and every calendar is grey |
| `FOLDER` | Which folder on the tablet the page goes into. Empty leaves it to the tablet connector | empty |
| | **Name a folder of Harry's own.** A push replaces any document of the same name in it, so pointing this at a folder you keep by hand puts a document of yours called `2026-09-15` in the tablet's trash | |
| `OUT_DIR` | Where the PDF is written. It stays there whether or not the tablet took it | `/data/digest` |
| `TIMEZONE` | Which day "today" means, and the clock the timetable prints | `Europe/Brussels` |

**Those five are the whole of what a reader sets.** Everything else about the look is decided
in the feature. A setting is something true of every morning; anything true of *this* morning
is an argument on the call — the intro, the picks, the notes, the grouping, the subjects.

## Seeing it without a tablet

```bash
make digest-candidates > candidates.json     # what today could contain
# choose, and write picks.json
make digest-dry PICKS=picks.json             # build it to out/, push nothing
```

`digest-dry` passes `deliver=false`, so it does not push even on a machine that has a tablet
token — a command whose whole purpose is "does the page look right" should not put anything
on somebody's device.

Both go through `scripts/call_tool.py`, which calls one tool by name with JSON arguments and
knows about no capability at all. Naming a tool in a Makefile recipe is a developer
convenience; core never learns a capability's name.

## When something is missing

Every section fails on its own. **The page renders with any of them gone.**

| What is missing | What you get | What reaches Slack |
|---|---|---|
| No weather connector, or it raises | The panel is absent; everything else is untouched | Nothing — weather is the deliberate exception |
| The calendar raises, or its password lapsed | An empty timetable, 07:00 to 21:00; the six stories beside it | The calendar connector's own line |
| A story's text cannot be fetched | Its page, with the headline, your note and the feed's own summary as text, saying the full text was unavailable — or that the feed carried no summary either | The news connector's own line |
| A picture will not come | The story without it. Nothing is retried beyond the one browser User-Agent, and a failed address is not asked for again in the same build | Nothing — a feed with no pictures is a feed, not a fault |
| A calendar has no colour assigned | Its events in grey, and the legend says so | Nothing |
| No tablet, or `deliver=false` | The page on disk, and the answer says where | Nothing |
| **The Claude session could not start** — no token, an expired one, a hung session | Yesterday's paper | **`morning-page failed: RuntimeError: Claude Code could not run morning-page: …`** at 06:30, then the watchdog at 07:00 |
| **The session ended without finishing** | Yesterday's paper, and no error anywhere | **`morning-page has not run today`**, from the watchdog |

Those last two rows are the ones that matter. The CLI exits cleanly when a session ends
badly (measured 2026-09-27), so a clean exit does not prove the page was built. Only the
brief's last step, `harry_mark_done("morning-page")`, says that. The watchdog notices when it
never came, whatever the reason.

**Nothing else here reaches Slack.** Each source owns its own alert, because each one knows
what its own failure means — a lapsed De Tijd login is that connector's to report, a dead feed
is the news connector's. The page sees only "this section is unavailable" and cannot tell a
source that broke from one nobody has configured.

## An id that lost or gained a word

`digest_build` resolves an id when exactly one candidate's id begins it, or when it begins
exactly one candidate's id. The answer lists everything it resolved.

That is not politeness. The brief was run against a real morning's headlines on Haiku twice:
the first run **dropped the last word** of two ids, and the second, against a brief rewritten
to warn about exactly that, **rebuilt two from the headline** and made them longer. Prose did
not fix it and a third rewrite would not have either. A string begins another or it does not,
which makes it arithmetic and therefore Harry's to do.

An id matching nothing, or matching two, is an error naming what it could have meant. And
Harry says what it resolved, because a silent correction is how the wrong story gets printed
and nobody finds out.
