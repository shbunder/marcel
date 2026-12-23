"""The page a browser shows at the pairing link, for a member who taps it in Messages.

The link is `<address>/pair#<code>`. A browser keeps what follows the `#` to itself, so the code never
reaches the server. The page must keep it that way: no script, and nothing loaded from anywhere.
It is the same for everyone and says nothing about the code or the family.
"""

import html

# The system's own font and colours, so it reads well on a phone, in light and in dark.
_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marcel</title>
<style>
:root { color-scheme: light dark; font: 100%/1.5 system-ui, sans-serif; }
main { max-width: 30rem; margin: 20vh auto 0; padding: 0 1.5rem; }
h1 { font-size: 1.5rem; line-height: 1.3; }
</style>
</head>
<body>
<main>
<h1>Open the Marcel app and paste this link</h1>
<p>It is the link you tapped to get here.</p>
<!--GET_THE_APP-->
</main>
</body>
</html>
"""

_GET_THE_APP = '<p>{}</p>\n'


def page(get_the_app: str = '') -> str:
    """The page, with the owner's one line on how to get the app (MARCEL_GET_THE_APP), escaped. Empty: no line."""
    line = _GET_THE_APP.format(html.escape(get_the_app.strip())) if get_the_app.strip() else ''
    return _TEMPLATE.replace('<!--GET_THE_APP-->\n', line)


HEADERS = {
    'Cache-Control': 'no-store',
    'Referrer-Policy': 'no-referrer',
    # The browser refuses to run or load anything but the few lines of style in the page itself.
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'",
}
