"""Our own 1280x720 thumbnail, drawn from the title only."""

from pathlib import Path

from PIL import Image, ImageDraw

from tools.definitions.slides_tool import THEMES, _font
from tools.definitions.text import plain

MAX_WORDS = 9  # the text shrinks to fit, so a whole phrase beats a cut one
CONNECTORS = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the",
              "to", "with"}


def headline(title: str) -> str:
    """The part before a colon or dash when it says enough, cut to a few words."""
    title = " ".join(plain(title).split())
    for mark in (":", " - ", " – ", " — "):
        first = title.split(mark)[0]
        if len(first.split()) >= 3:
            title = first
            break
    words = title.split()[:MAX_WORDS]
    while len(words) > 3 and words[-1].lower() in CONNECTORS:  # never end on "by", "of"...
        words.pop()
    return " ".join(words)


def _lines(draw, words: list[str], font, width: int) -> list[str]:
    lines = [""]
    for word in words:
        candidate = f"{lines[-1]} {word}".strip()
        if lines[-1] and draw.textlength(candidate, font=font) > width:
            lines.append(word)
        else:
            lines[-1] = candidate
    return lines


def make_thumbnail(path: Path, title: str, variant: int = 0) -> None:
    background, fill, accent = THEMES[variant % len(THEMES)]
    image = Image.new("RGB", (1280, 720), background)
    draw = ImageDraw.Draw(image)
    draw.ellipse((890, -170, 1450, 390), outline=fill, width=70)
    draw.ellipse((1010, 470, 1210, 670), fill=fill)
    draw.rectangle((0, 0, 28, 720), fill=accent)

    label = _font(44)
    draw.rounded_rectangle((80, 60, 110 + draw.textlength("HOW IT WORKS", font=label), 130),
                           radius=14, fill=accent)
    draw.text((95, 95), "HOW IT WORKS", font=label, fill=background, anchor="lm")

    words, size = headline(title).upper().split(), 150
    while True:
        font = _font(size)
        lines = _lines(draw, words, font, 1100)
        widest = max(draw.textlength(line, font=font) for line in lines)
        if (widest <= 1100 and len(lines) * size * 1.12 <= 500) or size <= 40:
            break
        size -= 6
    top = 170 + (500 - len(lines) * size * 1.12) / 2
    for number, line in enumerate(lines):
        draw.text((80, top + number * size * 1.12), line, font=font,
                  fill=accent if number == len(lines) - 1 else (255, 255, 255),
                  stroke_width=3, stroke_fill=(0, 0, 0))
    image.save(path, optimize=True)
