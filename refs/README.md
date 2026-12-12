# refs

Read-only links to other projects on the owner's machine. They are here to look things up, never to edit.
The links themselves are not in git; create them once:

```sh
ln -s ~/Developer/projects/archive/marcel      refs/marcel-v1    # first attempt (Telegram, pydantic-ai)
ln -s ~/Developer/projects/archive/marcel-src  refs/marcel-src   # second attempt (native iPhone app)
ln -s ~/Developer/projects/harry               refs/harry        # the connections gateway
```

What is worth reusing from each is listed in `project/design/architecture.md`.
