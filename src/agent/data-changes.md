# Changes to how Marcel keeps its data

One line for each change after which an older version may no longer read the data folder: what changed, from
which ticket, and what going back takes. `make deploy-prod` and `make rollback` read this file. Such a change is
said before it goes live, and going back over it happens only when the owner says so.

Add a line in the same branch as the change. Never remove one. A file that is only new, or a field that an older
version passes over, needs no line. A change from
before this file names the commit it came with, as `(commit 1a2b3c4d)`.

- GATEWAY-END (commit c2b060fe): `family.json` is rewritten without `connections_token`, at the first pairing or change of a member. An older version then refuses to start. To go back, first put `family.json` from the copy back.
- MAR-295 (commit 6085206b): an avatar can be only an animal's name in `family.json`. An older version then refuses to start. To go back, first put `family.json` from the copy back.
- MAR-213: a job in `jobs.json` or `family-jobs.json` can have the repeat `weekdays`. An older version then cannot read that member's jobs, or the family's, and runs none of them. To go back, first cancel the jobs that run every weekday.
- MAR-306: `family.json` keeps each member's phones under `phones`, and `push.json` keeps each phone's address by the hash of its token. An older version reads only the member's first phone (`token_sha256`, still written) and lets their other phones in no longer, until they pair again; it sends notifications to no phone until the app starts again and gives its address. Nothing has to be put back first.
