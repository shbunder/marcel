# Meta's Muse, feature by feature, and what Marcel could do better

Written 2026-12-17, after the owner tried Muse on their phone. The goal the owner set: "be a Muse challenger in
functionality. Not to copy Muse, but be an even better and more fun alternative." Muse launched on 8 September
2026 in the US. Facts below come from articles and guides; third-party guides are marked. Meta's own help pages
did not load, so where they are cited, their content was quoted by another site. The owner's own screenshots
confirmed three things no article covered: emoji reactions on the user's messages, picking a new avatar from
options in the chat, and a "share my avatar" card after it.

The wireframes for the ideas below are on two pages of the private wireframes canvas: "Idea: better than Muse"
and "Idea: ask for any avatar".

## What Muse has

**Avatar**
- A mascot that moves: waiting, working, making a file, celebrating. One guide says it "can be 2D or 3D".
- Changed by asking in the chat ("Change avatar to…", any style, even from a photo). It makes options and the
  user picks one; there is no fixed gallery. A new one takes a few dozen seconds.
- A "share my avatar" card sends the moving avatar and an intro card to stories and chats. It doubles as an invite.
- Video chat with the avatar since 5 November (US): it reacts while you talk, with expressions and gestures.

**Identity and memory**
- Three files: IDENTITY.md (name, role, vibe, an emoji), SOUL.md (personality, values, habits, limits),
  MEMORY.md (lasting facts). Opened from a fingerprint icon behind the avatar, after a warning to open with care.
- Memory is read at the start of a conversation and tidied overnight. The soul slowly rewrites itself and says so.
- Facts can be added, deleted or forgotten by asking. Memory can be imported (paste a summary from another AI,
  or a .zip of chats from ChatGPT, Claude or Gemini) and downloaded. There is no switch to turn memory off.

**Navigation**
- A bar under the chat with five places: chat, a feed (short posts it writes, news and mail alerts, thumbs up
  or down), ideas ("You can…" suggestions from past chats and mail), goals (seven kinds, with progress), and a
  library of what it made (documents, dashboards, spreadsheets, images). Matching icons to places is a guide's
  reading (third-party).
- Behind the avatar: activity, approvals, its computer (live view), scheduled tasks, identity.
- A side menu: connectors, side chats (topic chats that share context with the main one), search, settings.
- "Spaces": small apps made by asking, such as a water tracker.

**Work**
- Its own Linux computer in Meta's cloud with a browser. You can watch it, take over, or stop it.
- Keeps working after the app is closed. Scheduled tasks and reminders. Its own @muse.ai mail address.

**Connections and asking first**
- Gmail, Calendar, Outlook, bank accounts, Instagram, Messenger and more; later Notion, GitHub, Slack.
  Connected by asking in the chat or in settings, read-only or with sending.
- A separate checker ("Sentinel") must approve every action; Muse cannot approve itself. The approval card
  offers once, for this task, for this site, always, or no.
- Purchases with a one-time card number per merchant and amount.

**Other**
- An invite button at the top right, with a bonus for the new user. One-to-one chat on WhatsApp.
- Onboarding asks first for a new name, and the avatar can change at the same time.
- Voice and video chat, calls to businesses (paid plans), a Mac app, glasses, home-screen widgets.
- Free, $20 and $100 a month, with a weekly usage bar.

**What reviewers dislike:** how much it guesses about you from Instagram and Facebook; training on your chats
by default; costly mistakes (deleted mail, a checkout that failed for 16 minutes, closed restaurants, an event in
the past); too many notifications; distrust of Meta. Shared chat links were paused after about 6,800 turned up
in search results.

## Where Marcel already stands apart

- It runs on the family's own home server. Nothing is used to train anyone's AI.
- A family, not one person: one Marcel each, limits, and parental control.
- Side chats, asking first with "don't ask again", undo in Activity, connections the family builds itself.
- A pixel avatar that already breathes, blinks, glances and has nine temperaments (AVATAR-1).

## Ideas, in the order I would build them

1. **Reactions.** Marcel puts one emoji on your message now and then; you react to its replies. 👎 asks what was
   wrong. The avatar plays the same feeling for a second.
2. **"Your Marcel" behind the avatar.** Name, look, tone, soul and memory, all editable; what it may do without
   asking; jobs; its computer. The soul grows the block that already carries the assistant's name and tone; the
   fixed instructions do not change. Marcel suggests changes to its soul and you approve them; earlier versions
   are kept.
3. **Memory you can trust.** Each fact says where and when Marcel learned it. Not stored per fact today: this
   needs a change to how memory is saved first. Import from another assistant, one tick per fact; download all.
4. **Ask for any avatar** (see below).
5. **A much livelier avatar** (see below).
6. **Naming it in the conversation** on first start, with a card to switch on connections.
7. **The bar under the chat.** Reverses ADR-015 ("no tab bar"); the owner's call.
8. Later, to weigh: a feed and ideas Marcel offers by itself (careful: Muse is criticised for too many
   notifications), goals, watching and taking over its computer, voice.

## Ask for any avatar

The owner wants to keep pixel art and let a member ask for any avatar. Marcel draws options, the member picks,
and keeps their own ones. How it could work:

- **A recipe, not a picture.** The nine animals in `src/ios/AvatarKit` are already made of pieces: rows of
  letters for pixels in a 32 by 32 box, the face's places, and which pieces are ears, tail or wings. A new
  avatar is the same thing written as data. So it moves with the same brain: breathing, blinks, moods, gestures.
- **A tool of Marcel's own, first.** marcel-agent has no sandbox and no skills yet (WS-2 and TOOLS-1 are under
  Later). So the first version is a tool on the home server, `draw_avatar(recipe)`: it checks the recipe by the
  app's own rules (data only, known pieces, a size limit, nothing cut off in any pose, the shared eye, the
  second colour showing), draws a few frames into one picture in plain Python, and gives that picture back to
  Marcel, which looks at it and redraws what fails. The three options appear in the conversation; "number 2
  with a yellow bow" makes a new version. Once a sandbox exists, this can become a real skill. (The main
  session's reading of the code, 2026-12-17.)
- **Two drawers, one result.** The app draws in Swift, the home server in Python. The nine recipes and their
  expected pictures per beat are kept as shared test files; both sides must draw them pixel for pixel the same.
- **Kept at home.** The chosen recipe is saved with the member's assistant on the home server, beside the short
  code AVATAR-2 already keeps. The home server refuses a recipe that is too large or uses an unknown piece.
- **Your avatars.** A list of the member's own ones and the nine, to switch, change by asking, or delete.
- **What it needs in the app:** the nine animals become recipes too, so the app reads one form. The animal
  description in `src/ios/AvatarKit` is already shaped like data (pieces, the face's places, the kind of mouth,
  what it wears), so this is a realistic step. It comes first: asking for an avatar depends on it.

**What the Avatars session found in AvatarKit** (it built it; it read the code again on 2026-12-17):
- The form fits: an animal is already a plain value that one part draws and another moves, and checksums of the
  nine's drawings and movements prove that turning them into data changes no pixel.
- A recipe needs more than rows, face places and tags: per piece the order, mirroring, group, outline, shade and
  light; per animal one of five mouth kinds (these are code, so a recipe picks one, it cannot invent one),
  what it wears, paw colour, blush, and whether it twitches or wags.
- Bad data crashes the app today (an empty piece, an unknown letter). A reader that refuses bad recipes is needed.
- The rules are more than three: each eye on one surface and never covered in any mood, no floating mark touching
  the animal, at least 10 pixels of the second colour. "Readable when small" and "recognisable" have no test;
  they were judged by eye. The server or the app must run all rules again before saving, whatever Marcel checked.
- The rules are Swift tests and the drawing code needs Apple's libraries, so they cannot run on the home server as
  they are. Either split out a plain Swift part that builds on Linux, or a Python twin held to the same checksums.
- "With a yellow bow" does not fit ADR-015: a piece has a role (main, second, belly), not a colour, and the
  second colour is always opposite the main one. Free colours would be the owner's decision, because bubbles
  and buttons take their colours from the avatar.
- The short code has no room for a recipe. Suggestion: its first part names a recipe; a saved recipe never
  changes, an edit makes a new one; an app that does not know the name shows the pink giraffe.
- A recipe needs its own words for VoiceOver ("a pink giraffe with teal spots" is written per animal today).
- The assistant is deliberately never told its avatar (AVATAR-2). So Marcel's tool only proposes; the member's
  tap in the app saves.
- Movement is small today: an ear goes up one pixel, a tail one sideways, wings one outwards.

**The order it proposes:** (a) a throwaway trial first: have the model draw about ten animals as recipes and
judge them large and small, because whether three good options come out in one go is the biggest unknown;
(b) then decide the livelier movements, because they decide what a recipe must carry (an arm that holds a
magnifier, a place for a hat), and give the format a version number; (c) then the nine as recipes, then the
conversation part. The livelier ideas do not need recipes and can come first for the nine.

**The trial (UI session, 2026-12-17): the model draws recognisable animals.** A throwaway renderer in the style
of AvatarKit checked four rules: nothing cut off standing or hopping, the resting eye on one surface, at least 10
pixels of the second colour, one piece. Ten animals: red panda, corgi, cat, owl, penguin, fox, dinosaur, unicorn,
robot, sloth. All pass those four. All are recognisable large and at 24 points, after one try (robot), two (red
panda, penguin, fox, unicorn) or three (corgi, cat, owl, dinosaur, sloth). The model looked at its own picture
each round.
- **Not checked, which the app's own rule tests do (the Avatars session's review):** ears, tail and wings moving,
  and breathing; the eyes and face in every mood and when glancing sideways (the app compares the pixels an eye
  really covers, which is the rule to use); floating marks and the laptop staying clear of the animal; dark text
  on the second colour. That last one fails for eight of ten: the app asks for a contrast of at least 6.75; only
  the penguin (7.35) and robot (7.22) pass; the owl is lowest at 3.14. ADR-022 allows light text on the button
  too, but the rule and its test would need rewriting for that.
- **Colours:** the ten use a free main colour plus fixed white, yellow, grey, red and dark brown (white alone is
  about 100 letters of the fox). Much of why they are recognisable is natural colour. The nine use only two
  opposite colours with their shades, pink inside the ears and a dark brown. ADR-022 allows other colours only
  when a member asks explicitly, so "can you become a fox?" with no colour named is not covered. Natural colours
  by default, or two opposite colours, is the owner's call; if it is the second, the trial has to be redone in
  that palette.
- **Moving parts:** the sloth has none, so it would only breathe, hop and blink. A recipe needs at least one.

**Second round: redrawing the nine we already have (owner's question, 2026-12-17).** The model drew the
crocodile, frog, rabbit, narwhal, axolotl, octopus, bat and duck blind (it could not see the app's drawings), in
the app's palette: one main colour, its exact opposite as the second, their shades, pink and dark brown. The
giraffe was left out, being the style example. The real eight were drawn by the same renderer beside them.
- All eight are recognisable large and at 24 points, in two tries (frog, rabbit, narwhal, axolotl) or three
  (crocodile, octopus, bat, duck; the duck's second try was the best and is the one shown). All pass the renderer's four rules. They are more detailed than ours and fill the box
  more, and still look like one family.
- The two-colour palette works when the second colour has an obvious job: the narwhal's tusk, the rabbit's bow,
  the frog's spots, the axolotl's gills. It is weakest where an animal needs a fixed colour: the duck's orange
  bill came out peach. A few fixed colours for details (white, brown, orange) would cover that.
- Not like for like: the model chose each animal's main colour (green crocodile, blue narwhal), and some with
  their own lightness (a sandy rabbit). The app keeps lightness and intensity fixed and lets the member pick the
  hue; ours are shown in the default pink. The real ones lack the app's one-pixel shading.
- So: drawing in the app's palette is not the problem. Free colours are a choice about buttons, bubbles and the
  family look, not about whether the model can draw.
- The Avatars session's check of this round: it was not quite the app's palette (free colour values, opposite
  on the ordinary colour wheel, not AvatarPalette's). Button text on the second colour (the app asks 6.75):
  axolotl 11.54, octopus 8.45, bat 7.86, narwhal 7.16 pass; rabbit 5.71, duck 3.97, frog 2.90, crocodile 2.74
  do not. AvatarPalette fixes the lightness of both colours, so a recipe that names only a hue passes for free.
  The cost: no true brown or grey animal by default (the sandy rabbit would come out more orange). Its
  recommendation: two opposite colours by default, the main hue chosen to fit the animal, plus a few fixed
  detail colours (white, dark brown, orange); free colours only on explicit request. The final frog, like the
  sloth, has no moving part. Still missing: the eight drawn through AvatarPalette.
- Weak: animals known mainly from the side (the dinosaur reads as "a dinosaur", not a T-rex); white animals
  (the light shade disappears on the light background); limbs held across the body (the sloth's body is messy).
- Sameness: every animal sits in the same front pose, and the second colour is nearly always a neckerchief.
  The skill needs a few poses and more places for the second colour, or the options will look alike.
- Not tested: three options in one go, and judging by someone other than the model that drew them.
- The owner's verdict, on the app's own nine (cut from the README's picture, in their real colours) beside
  the blind eight: ours are better. The duck's proportions, the bat's wings, the octopus, the axolotl and the
  narwhal all look better in the app. Most blind ones lost their paws, which the owner liked; the working pose
  needs them (`AvatarArtist.drawLaptop`: the paws type on the laptop). So the nine stay as drawn; Marcel draws
  only new animals, shown the nine as examples, with paws unless the animal has none. Asked: would the giraffe
  get "normal colours" too? No: the nine keep their short code and tint, so the pink giraffe keeps its teal spots.
  (Corrected by the Avatars session: the second colour is the opposite shifted by 0, -15 or +15 degrees; the
  giraffe's teal is the opposite plus 15, and the plain opposite would be green. A recipe names a main hue and
  one of those three shifts.) A hue that fits the animal is only Marcel's first suggestion for a new one.

## Marcel's browser, and taking over when it is stuck

The owner (2026-12-17): Muse shows the browser it uses; "the strong part is it allows the user to take over when
it's blocked (to log in for example) and then the user can give back control and Muse continues working. This is
a killer feature." Wireframes: page "Idea: Marcel's browser".

**How others do it.** Muse: "Open browser" in the chat opens a viewer to watch; "Take control of the browser"
pauses the agent; "Stop the task" ends it. Meta: "When the user takes over control of the browser ... the agent is
paused and can't act at all"; the agent then carries on inside a session it could not open itself. ChatGPT's agent
worked the same way: screenshots were off while the person had control, and what they typed was not seen by the
model. That agent was removed from ChatGPT in August 2026.

**The Marcel way (proposal):**
- The browser is used only for a job the member asked for (ADR-022), and shows as a live card in the
  conversation: what it is doing and on which website, with "Watch".
- Stuck at a sign-in, Marcel asks with a "Needs you" card: "Sign in at the library for me? I never see what you
  type." Take over: the member sees the live page and the keyboard; Marcel is paused and is sent nothing. "Give
  back to Marcel": it gets one fresh look and carries on. The conversation records "You took over · you signed in".
- It runs at home: the password goes from the member's phone into the browser on the family's home server. The
  sign-in is kept there, per member, so next time Marcel is not stuck; each site can be forgotten.
- Sending, buying or deleting on a website still asks first. A web page is untrusted text, like a mail.
- Where it shows (owner, 2026-12-17, after Muse's profile page, which puts the browser among the tabs behind the
  avatar): not behind the avatar. It belongs under the bar, in "Marcel's work": what Marcel is doing now, with a
  row "Marcel's browser" that opens the job it is on and the websites it is signed in to.

**How it would work (the main session, 2026-12-17):**
- It is a connection: a browser connector in the family's connection service, never in marcel-agent. The kit
  needs something new for it: a live channel per connector, from the app through marcel-agent (with the
  member's token) to the connection service (with a signed note). That gets its own KIT row when the work starts.
- The live view is the browser's own screen stream (Chromium's `Page.startScreencast`): 2 to 5 pictures a second
  over one connection per watcher, not through the chat protocol (AG-UI). Taps and keys go back the same way.
- The refusal sits in the connector: while the member has control, every browser tool answers "paused", and no
  picture or page text reaches marcel-agent. On hand-back Marcel gets one fresh look, marked as untrusted page
  text, and a line the server writes: "You took over · You signed in". What the member typed never reaches it.
- Cookies count as sign-ins: encrypted at home like other secret values (KIT-12), wiped by "forget this site".
- A browser takes about 300 MB, so the home server runs one per family at a time, closed when idle; other jobs
  wait. Sending, buying or deleting asks first through the kit's ask.

Sources: [Meta, How your Muse agent browses the web](https://www.meta.com/help/superintelligence/2124746764949121/);
[Muse web browser manual control](https://www.progressiverobot.com/2026/09/27/muse-web-browser-manual-control-muse-agent-users/);
[AlphaSignal on ChatGPT's agent and sign-in](https://alphasignal.ai/news/openai-s-chatgpt-work-agent-can-now-access-password-protected-sites);
[Wikipedia, OpenAI Operator](https://en.wikipedia.org/wiki/OpenAI_Operator).

## A much livelier avatar

Already in the app: breathing, blinks, glances, gestures (smile, hop, twitch, wag, yawn, hum, wink, ponder,
doze), moods (happy, laughing, love, surprised, worried and more), and states (thinking, working, talking, done).
New ideas, each a second or two, never over the text, and off with Reduce Motion:

- Shows what it is doing: a magnifier when it searches, an umbrella for the weather, a calendar, an envelope.
- Watches you type and perks up when you send.
- Feels the answer: each reply carries one mood, played at its end.
- Likes to be petted (hold the avatar), gets dizzy when you shake the phone.
- Lives your day: stretches in the morning, sleeps in quiet hours, raindrops when it rains where you are,
  a scarf in December, a party hat on your birthday.

## Sources

- https://www.nbcnews.com/tech/tech-news/meta-muse-ai-agent-response-animated-avatar-cute-rcna599736
- https://en.kocpc.com.tw/archives/29046
- https://freeaicommand.com/en/guide/change-muse-avatar-ideas (third-party)
- https://www.testingcatalog.com/meta-is-working-on-avatar-sharing-for-muse-assistant/
- https://thenextweb.com/news/meta-muse-ai-voice-chat-animated-avatars
- https://smartscope.blog/en/blog/meta-muse-screen-guide-features-main-chat-feed-2026/ (third-party)
- https://agentwikis.com/wiki/muse/wiki/concepts/memory-and-personality.md (quotes Meta's help pages)
- https://techpp.app/explained/muse-icons-symbols (third-party)
- https://muse.ai/blog/how-we-designed-muse
- https://muse.ai/blog/security-and-safety-for-ai-agents-our-approach-with-muse
- https://www.datacamp.com/tutorial/meta-muse-tutorial
- https://about.fb.com/news/2026/09/introducing-muse-personal-ai-agent/
- https://techcrunch.com/2026/09/08/meta-debuts-its-muse-ai-agent-will-consumers-trust-it/
- https://www.engadget.com/2256577/how-to-get-started-with-meta-s-new-ai-agent-muse/
- https://sanbi.ai/blog/meta-muse-controversy-privacy-security (third-party)
- https://mob.so/blog/official-muse-breakdown
