"""Makes the animated avatars in the top README, as WebP pictures with a see-through background.

Run from the repository root. Needs Pillow.

- python3 src/ios/AvatarKit/Scripts/readme_images.py
  the giraffe's moods, from the app's sprite sheets; run it after the sheets change
- python3 src/ios/AvatarKit/Scripts/readme_images.py <engine.js>
  also the nine characters in the header. They are drawn by the avatar prototype's engine.js, which is kept
  outside this repository (in Kairos, the board: "Avatar generator"). Needs Node as well

Light and dark differ in the outline only, so the README can show the one matching the reader's theme. WebP and
not GIF: a GIF cannot hold the soft shadow under the feet, and the header would be about five times larger.
"""

import base64
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

SHEETS = Path('src/ios/AvatarKit/Sources/AvatarKit/Resources')
OUT = Path('docs/images')
SHEET_FOR = {'light': 'marcel-giraffe.json', 'dark': 'marcel-giraffe-dark.json'}
# name in the file -> the loop in the sheet
MOODS = {'thinking': 'thinking', 'working': 'working1', 'talking': 'talking', 'done': 'done'}
# Screen pixels per avatar pixel. The README shows every picture at half its size, so it is sharp on any screen.
MOOD_ZOOM = 6
CAST_ZOOM = 6
CAST_ROWS = (5, 4)
CAST_GAP = 5  # avatar pixels between two characters, and between the rows

Box = tuple[int, int, int, int]


def save(target: Path, pictures: list[Image.Image], durations: list[int], zoom: int) -> None:
    """Writes one looping picture, every avatar pixel a sharp square."""
    first, *rest = [p.resize((p.width * zoom, p.height * zoom), Image.Resampling.NEAREST) for p in pictures]
    first.save(target, save_all=True, append_images=rest, duration=durations, loop=0, lossless=True, quality=100)
    print(target, first.size, len(pictures), 'frames', target.stat().st_size, 'bytes')


def moods(theme: str) -> None:
    sheet = json.loads((SHEETS / SHEET_FOR[theme]).read_text())
    image = Image.open(SHEETS / sheet['image']).convert('RGBA')
    width, height, columns = sheet['frame']['width'], sheet['frame']['height'], sheet['columns']
    for name, loop in MOODS.items():
        pictures, durations = [], []
        for index, milliseconds in sheet['loops'][loop]:
            left, top = (index % columns) * width, (index // columns) * height
            pictures.append(image.crop((left, top, left + width, top + height)))
            durations.append(milliseconds)
        save(OUT / f'marcel-{name}-{theme}.webp', pictures, durations, MOOD_ZOOM)


def room(pictures: list[Image.Image]) -> Box:
    """The smallest box that holds the character in every picture."""
    boxes = [box for picture in pictures if (box := picture.getbbox())]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def characters(engine: str) -> None:
    script = Path(__file__).with_name('readme_characters.js')
    drawn = json.loads(subprocess.run(['node', script, engine], check=True, capture_output=True, text=True).stdout)
    size = (drawn['size'], drawn['size'])
    for theme in SHEET_FOR:
        cast = []
        for character in drawn['characters']:
            pictures = [Image.frombytes('RGBA', size, base64.b64decode(data)) for data in character['pictures'][theme]]
            cast.append((pictures, room(pictures)))
        rows, start = [], 0
        for count in CAST_ROWS:
            rows.append(cast[start : start + count])
            start += count
        widths = [sum(b[2] - b[0] for _, b in row) + CAST_GAP * (len(row) - 1) for row in rows]
        heights = [max(b[3] for _, b in row) - min(b[1] for _, b in row) for row in rows]
        page = (max(widths), sum(heights) + CAST_GAP * (len(rows) - 1))
        beats = len(cast[0][0])
        scenes = [Image.new('RGBA', page) for _ in range(beats)]
        top = 0
        for row, row_width, row_height in zip(rows, widths, heights, strict=True):
            left = (page[0] - row_width) // 2
            for pictures, box in row:
                for scene, picture in zip(scenes, pictures, strict=True):
                    scene.paste(picture.crop(box), (left, top + row_height - (box[3] - box[1])))  # feet on one line
                left += box[2] - box[0] + CAST_GAP
            top += row_height + CAST_GAP
        save(OUT / f'marcel-characters-{theme}.webp', scenes, [drawn['milliseconds']] * beats, CAST_ZOOM)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for theme in SHEET_FOR:
        moods(theme)
    if len(sys.argv) > 1:
        characters(sys.argv[1])


if __name__ == '__main__':
    main()
