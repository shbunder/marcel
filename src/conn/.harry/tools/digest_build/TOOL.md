---
name: digest_build
namespace: digest
description: Build the morning page from the stories you chose, and put it on the tablet
optional: [news, weather, icloud, remarkable]
config:
  name:
    description: What the journal calls itself, on the masthead
    default: The Morning Page
  colours:
    description: Which ink each calendar is drawn in — Shaun=yellow|Kids=pink. One of yellow, green, pink, blue, red, purple, grey; a calendar nobody names gets grey
    default: ""
  folder:
    description: Which folder on the tablet the page goes into. Empty means wherever the tablet connector puts things
    default: ""
  out_dir:
    description: Where the PDF is written. It stays there whether or not a tablet took it
    default: /data/digest
  timezone:
    description: Which day "today" means, and the clock the timetable prints
    default: Europe/Brussels
always_load: true
annotations:
  readOnlyHint: false
  destructiveHint: true
  idempotentHint: true
  openWorldHint: true
enabled: true
---

Takes what you chose from `digest_list_candidates` and turns it into the morning page: a front
sheet, a second sheet of everything else, and a page for every article. Then it puts the PDF
on the tablet.

```json
{"intro": "A full Tuesday: the school run at seven, then meetings stacked three deep …",
 "picks": [{"id": "vrt-2026-09-15-44-gemeenten-vragen-uitstel-voor",
            "note": "Forty-four municipalities asking to be excused from the housing duty.",
            "topic": "belgium"},
           {"id": "vrt-2026-09-15-treinverkeer-in-nederland-zwaar-verstoord",
            "note": "Dutch rail is down and sabotage is suspected. Three papers, three angles.",
            "topic": "world",
            "also": ["bbc-2026-09-15-suspected-sabotage-causes-major-netherlands"]}],
 "more":  [{"id": "vrt-2026-09-15-robots-nemen-eentonig-werk-over", "topic": "tech"}]}
```

**`picks` is the front page** — six or so, each with a `note`, which is the line you write
about why it is worth their time. It goes on the page above the article, unedited. **`more`
is the second sheet** — up to twenty others, and no note: a story there is a glance, not an
argument. It is set in three columns with no section headings, each story marked with its
topic, and fitted to one page or two.

`topic` is one of `belgium`, `world`, `tech`, `culture`, `sport`, `regional`, `oddity`, and it
decides where a story sits. **The whole paper is laid out in that order** — home, abroad,
technology, culture, sport, what is nearby, and the one worth knowing — so the topic is not
decoration, it is the running order. The day's news is at the front and the reader's standing
interests are at the back.

`regional` is the reader's own towns, printed as "Nearby"; which towns those are is in the
brief. **A `regional` pick on the front page must carry an `also`** — a nearby story leads
only when another paper carries it too, and this refuses one that does not, naming it. On the
second sheet it needs nothing.

`also` lists the ids of other pieces on the **same event**. They appear under the lead on the
front page, in full at the foot of its article, and each gets a page of its own.

**Nothing here is chosen, rewritten or summarised.** Which stories, what to say about them,
which are the same event, what subject each belongs to — all of it is yours and arrives on
this call. Harry sorts, fetches, draws and delivers.

An id that lost or gained a word still finds its story: if exactly one candidate's id begins
yours, or yours begins exactly one, it resolves — and `resolved` in the answer says which, so
you can see it happened. An id matching none or several is an error naming what it could have
meant.

**Up to 12 on the front page and 20 on the second.** Past that it is not a morning page.

This blocks for a minute or two: it fetches every article and every picture. The answer says
how many pages, whether either sheet ran over, how both sheets were fitted, and what the
tablet said. **Both sheets fit themselves**: the front page sets the intro and the index small
enough that the six stories and the day fit one page, and the second sheet chooses how often a
story gets a picture. `fits.front` says the intro and index sizes it settled on, and
`fits.sheet` how often a story got a picture. Neither is anything to pass or to plan around —
a long intro costs the page nothing but its own type size.

**A second build for the same day replaces the first on the tablet** rather than sitting
beside it, so calling this twice leaves one document. The page is also on disk either way, at
the path in the answer.

The folder on the tablet is this tool's own setting, because where a document belongs is
something only the thing producing it knows — a weekly digest would want its own. Empty means
wherever the tablet connector puts things.

`deliver=false` writes the page and stops there. **There is one reason to pass it** — seeing
whether the page looks right, which is what `make digest-dry` does — and no reason at all in
the morning.
