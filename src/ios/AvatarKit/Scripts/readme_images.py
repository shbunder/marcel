"""Makes the animated avatars in the top README from the giraffe's sprite sheets, as GIFs.

Run from the repository root, after the sheets change:  python3 src/ios/AvatarKit/Scripts/readme_images.py
Needs Pillow. Each GIF is drawn on GitHub's own page colour, light and dark, so the README can
show the one matching the reader's theme; the sprite's soft shadow would not survive GIF
transparency.
"""

import json
from pathlib import Path

from PIL import Image

SHEETS = Path('src/ios/AvatarKit/Sources/AvatarKit/Resources')
OUT = Path('docs/images')
PAGE = {'light': (255, 255, 255), 'dark': (13, 17, 23)}  # GitHub's page background
SHEET_FOR = {'light': 'marcel-giraffe.json', 'dark': 'marcel-giraffe-dark.json'}
# name in the file -> (loop in the sheet, how many screen pixels per sprite pixel)
PICTURES = {
    'hello': ('idle', 6),
    'thinking': ('thinking', 3),
    'working': ('working1', 3),
    'talking': ('talking', 3),
    'needs-you': ('needs_you', 3),
    'done': ('done', 3),
}


def frames(theme: str, loop: str, zoom: int) -> tuple[list[Image.Image], list[int]]:
    sheet = json.loads((SHEETS / SHEET_FOR[theme]).read_text())
    image = Image.open(SHEETS / sheet['image']).convert('RGBA')
    width, height, columns = sheet['frame']['width'], sheet['frame']['height'], sheet['columns']
    pictures, durations = [], []
    for index, milliseconds in sheet['loops'][loop]:
        left, top = (index % columns) * width, (index // columns) * height
        sprite = image.crop((left, top, left + width, top + height))
        page = Image.new('RGBA', sprite.size, PAGE[theme] + (255,))
        page.alpha_composite(sprite)
        pictures.append(page.convert('RGB').resize((width * zoom, height * zoom), Image.Resampling.NEAREST))
        durations.append(milliseconds)
    return pictures, durations


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for theme in PAGE:
        for name, (loop, zoom) in PICTURES.items():
            pictures, durations = frames(theme, loop, zoom)
            target = OUT / f'marcel-{name}-{theme}.gif'
            pictures[0].save(target, save_all=True, append_images=pictures[1:], duration=durations, loop=0, optimize=True)
            print(target, len(pictures), 'frames', target.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
